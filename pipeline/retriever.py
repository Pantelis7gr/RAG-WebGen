import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import chromadb
import ollama
from chromadb.api.types import Documents, EmbeddingFunction, Embeddings

# nomic-embed-text is trained with task prefixes: documents and queries must be
# embedded asymmetrically or retrieval quality drops noticeably.
DOCUMENT_PREFIX = "search_document: "
QUERY_PREFIX = "search_query: "

# nomic-embed-text has a 2048-token window; stay well inside it (chars, not tokens).
MAX_EMBED_CHARS = 1800


class OllamaNomicEmbeddingFunction(EmbeddingFunction[Documents]):
    """Chroma embedding function for nomic-embed-text served by Ollama."""

    def __init__(self, model: str = "nomic-embed-text"):
        self.model = model

    @staticmethod
    def name() -> str:
        return "ollama_nomic_embed_text"

    def get_config(self) -> dict[str, Any]:
        return {"model": self.model}

    @staticmethod
    def build_from_config(config: dict[str, Any]) -> "OllamaNomicEmbeddingFunction":
        return OllamaNomicEmbeddingFunction(model=config.get("model", "nomic-embed-text"))

    def default_space(self) -> str:  # type: ignore[override]
        return "cosine"

    def _embed(self, texts: list[str]) -> list[list[float]]:
        response = ollama.embed(model=self.model, input=texts)
        embeddings = (
            response.embeddings
            if hasattr(response, "embeddings")
            else response["embeddings"]
        )
        return [list(embedding) for embedding in embeddings]

    def __call__(self, input: Documents) -> Embeddings:  # noqa: A002 (chroma signature)
        return self._embed([f"{DOCUMENT_PREFIX}{text[:MAX_EMBED_CHARS]}" for text in input])

    def embed_query(self, input: Documents) -> Embeddings:  # noqa: A002 (chroma signature)
        return self._embed([f"{QUERY_PREFIX}{text[:MAX_EMBED_CHARS]}" for text in input])


@dataclass
class RetrievalResult:
    """Semantic candidate context handed to the planner. Nothing here is a decision."""

    candidates: list[dict[str, Any]]
    blueprints: list[dict[str, Any]]
    scores: dict[str, float]
    sources: dict[str, str]
    elapsed_sec: float
    query_count: int = 1
    notes: list[str] = field(default_factory=list)


class CatalogRetriever:
    """
    Chroma-backed semantic retrieval over the component catalog and blueprint library.

    It only supplies *candidates*: semantically similar components, their structural
    companions, and a few reference blueprints. Choosing among them is the planner's job.
    """

    def __init__(
        self,
        project_root: str | Path | None = None,
        embedding_model: str = "nomic-embed-text",
        persist_dir: str | Path | None = None,
    ):
        self.project_root = (
            Path(project_root) if project_root else Path(__file__).resolve().parent.parent
        )
        self.embedding_model = embedding_model
        self.catalog = json.loads(
            (self.project_root / "catalog" / "catalog.json").read_text(encoding="utf-8")
        )
        self.catalog_map = {component["id"]: component for component in self.catalog}
        self.blueprints = json.loads(
            (self.project_root / "catalog" / "blueprints.json").read_text(encoding="utf-8")
        )
        self.blueprint_map = {blueprint["id"]: blueprint for blueprint in self.blueprints}
        self.embedding_function = OllamaNomicEmbeddingFunction(model=embedding_model)

        self.client = chromadb.PersistentClient(
            path=str(persist_dir or self.project_root / ".chroma_ui_catalog")
        )
        self.component_collection = self._open_collection("ui_components")
        self.blueprint_collection = self._open_collection("ui_blueprints")
        self._index_catalog()

    # ------------------------------------------------------------------ indexing
    def _open_collection(self, name: str):
        return self.client.get_or_create_collection(
            name=name,
            embedding_function=self.embedding_function,
            configuration={"hnsw": {"space": "cosine"}},
        )

    @staticmethod
    def component_document(component: dict[str, Any]) -> str:
        parts = [
            component["description"],
            f"Category: {component['category']}",
            f"Used on: {', '.join(component.get('page_types', []))} pages",
            f"Tags: {', '.join(component.get('tags', []))}",
        ]
        return "\n".join(parts)

    @staticmethod
    def blueprint_document(blueprint: dict[str, Any]) -> str:
        return "\n".join(
            (
                blueprint["description"],
                f"Intent: {blueprint['intent']}",
                f"Page type: {blueprint['page_type']}",
            )
        )

    def _doc_hash(self, document: str) -> str:
        return hashlib.sha1(f"{self.embedding_model}\n{document}".encode("utf-8")).hexdigest()

    def _sync_collection(
        self,
        collection,
        ids: list[str],
        documents: list[str],
        metadatas: list[dict[str, Any]],
    ) -> None:
        """Upserts only new/changed documents and drops entries no longer in the catalog."""
        existing = collection.get(include=["metadatas"])
        stored_hashes = {
            item_id: (meta or {}).get("doc_hash")
            for item_id, meta in zip(existing["ids"], existing["metadatas"])
        }

        stale = [item_id for item_id in stored_hashes if item_id not in set(ids)]
        if stale:
            collection.delete(ids=stale)

        todo = [
            (item_id, doc, {**meta, "doc_hash": self._doc_hash(doc)})
            for item_id, doc, meta in zip(ids, documents, metadatas)
            if stored_hashes.get(item_id) != self._doc_hash(doc)
        ]
        if todo:
            collection.upsert(
                ids=[t[0] for t in todo],
                documents=[t[1] for t in todo],
                metadatas=[t[2] for t in todo],
            )

    def _index_catalog(self) -> None:
        self._sync_collection(
            self.component_collection,
            ids=[c["id"] for c in self.catalog],
            documents=[self.component_document(c) for c in self.catalog],
            metadatas=[
                {"category": c["category"], "role": c.get("role", "body")} for c in self.catalog
            ],
        )
        self._sync_collection(
            self.blueprint_collection,
            ids=[b["id"] for b in self.blueprints],
            documents=[self.blueprint_document(b) for b in self.blueprints],
            metadatas=[{"page_type": b["page_type"]} for b in self.blueprints],
        )

    # ------------------------------------------------------------------ querying
    @staticmethod
    def build_query_variants(user_query: str, max_variants: int = 6) -> list[str]:
        """
        Long prompts mix many intents; a single embedding blurs them together. Embed the
        whole request plus individual sentences so each distinct requirement can match
        its own components. Purely structural (no keywords involved).
        """
        if max_variants < 1:
            raise ValueError("max_variants must be at least 1")
        text = " ".join(user_query.split())
        variants = [text[:MAX_EMBED_CHARS]]
        sentences = [s.strip() for s in re.split(r"(?<=[.!?:;])\s+|\n+", user_query) if s.strip()]
        if len(variants) >= max_variants:
            return variants
        available = max_variants - 1
        if len(sentences) > available:
            group_count = available
            group_size, remainder = divmod(len(sentences), group_count)
            groups = []
            offset = 0
            for index in range(group_count):
                size = group_size + (1 if index < remainder else 0)
                groups.append(" ".join(sentences[offset : offset + size]))
                offset += size
        else:
            groups = sentences

        for sentence in groups:
            variant = " ".join(sentence.split())[:MAX_EMBED_CHARS]
            if variant not in variants:
                variants.append(variant)
                if len(variants) == max_variants:
                    break
        return variants

    @staticmethod
    def _best_similarity(query_result: dict[str, Any]) -> dict[str, float]:
        """Max cosine similarity per id across all query vectors."""
        best: dict[str, float] = {}
        for ids, distances in zip(query_result["ids"], query_result["distances"]):
            for item_id, distance in zip(ids, distances):
                similarity = 1.0 - float(distance)
                if similarity > best.get(item_id, float("-inf")):
                    best[item_id] = similarity
        return best

    @staticmethod
    def _balanced_semantic_ids(
        query_result: dict[str, Any], limit: int
    ) -> list[str]:
        """Spread the semantic shortlist across query variants before filling by score."""
        ranked_per_query = [
            [
                item_id
                for item_id, _ in sorted(
                    zip(ids, distances), key=lambda pair: pair[1]
                )
            ]
            for ids, distances in zip(query_result["ids"], query_result["distances"])
        ]
        selected: list[str] = []
        for ranking in ranked_per_query:
            if ranking and ranking[0] not in selected:
                selected.append(ranking[0])
                if len(selected) == limit:
                    return selected

        for rank in range(max((len(ranking) for ranking in ranked_per_query), default=0)):
            for ranking in ranked_per_query:
                if rank < len(ranking) and ranking[rank] not in selected:
                    selected.append(ranking[rank])
                    if len(selected) == limit:
                        return selected
        return selected

    def retrieve(
        self,
        user_query: str,
        top_k: int = 6,
        blueprint_k: int = 2,
    ) -> RetrievalResult:
        if top_k < 1:
            raise ValueError("top_k must be at least 1")
        if blueprint_k < 0:
            raise ValueError("blueprint_k must not be negative")
        if not user_query.strip():
            raise ValueError("user_query must not be empty")

        start = time.perf_counter()
        variants = self.build_query_variants(user_query)
        query_embeddings = self.embedding_function.embed_query(variants)

        body_count = sum(1 for c in self.catalog if c.get("role", "body") == "body")
        component_query: dict[str, Any] = {
            "query_embeddings": query_embeddings,
            "n_results": body_count if body_count else len(self.catalog),
            "include": ["distances"],
        }
        if body_count:
            component_query["where"] = {"role": "body"}

        component_result = self.component_collection.query(**component_query)
        blueprint_result = (
            self.blueprint_collection.query(
                query_embeddings=query_embeddings,
                n_results=min(blueprint_k, len(self.blueprints)),
                include=["distances"],
            )
            if blueprint_k
            else {"ids": [[] for _ in variants], "distances": [[] for _ in variants]}
        )
        elapsed = time.perf_counter() - start

        component_scores = self._best_similarity(component_result)
        blueprint_scores = self._best_similarity(blueprint_result)

        # 1) retain matches from distinct query variants, then fill by semantic rank
        selected = self._balanced_semantic_ids(component_result, top_k)
        sources = {cid: "semantic" for cid in selected}

        # 2) reference blueprints are context only; their components do not enter the menu
        ranked_blueprints = sorted(
            blueprint_scores.items(), key=lambda item: item[1], reverse=True
        )[:blueprint_k]
        blueprints = [
            {
                "id": bid,
                "page_type": self.blueprint_map[bid]["page_type"],
                "intent": self.blueprint_map[bid]["intent"],
                "description": self.blueprint_map[bid]["description"],
                "components": list(self.blueprint_map[bid]["components"]),
                "similarity": round(score, 3),
            }
            for bid, score in ranked_blueprints
        ]
        # 3) structural companions (shells such as header/footer/sidebar), one hop
        for cid in list(selected):
            for companion in self.catalog_map[cid].get("companions", []):
                if companion in self.catalog_map and companion not in sources:
                    selected.append(companion)
                    sources[companion] = "companion"

        candidates = [self.catalog_map[cid] for cid in selected]
        scores = {cid: round(component_scores.get(cid, 0.0), 3) for cid in selected}
        return RetrievalResult(
            candidates=candidates,
            blueprints=blueprints,
            scores=scores,
            sources=sources,
            elapsed_sec=elapsed,
            query_count=len(variants),
        )
