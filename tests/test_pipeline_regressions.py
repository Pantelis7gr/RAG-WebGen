import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from pipeline.llm_client import OllamaJsonClient
from pipeline.retriever import CatalogRetriever, OllamaNomicEmbeddingFunction
from pipeline.slot_filler import SlotFiller


class LlmClientTests(unittest.TestCase):
    def test_qwen_think_flag_is_model_specific(self):
        response = SimpleNamespace(
            message=SimpleNamespace(content='{"answer":true}'),
            eval_count=1,
        )
        schema = {
            "type": "object",
            "properties": {"answer": {"type": "boolean"}},
            "required": ["answer"],
        }

        for model, expects_think in (("qwen3:4b", True), ("ministral-3:3b", False)):
            with self.subTest(model=model), patch(
                "pipeline.llm_client.ollama.chat", return_value=response
            ) as chat:
                OllamaJsonClient(model=model).chat_json(
                    "system", "user", schema, attempts=1
                )
                self.assertEqual("think" in chat.call_args.kwargs, expects_think)
                if expects_think:
                    self.assertIs(chat.call_args.kwargs["think"], False)


class RetrievalTests(unittest.TestCase):
    def test_short_requests_are_split_into_sentence_queries(self):
        prompt = (
            "Build a clinic portal. Show appointment metrics. Add a table of upcoming visits."
        )

        self.assertEqual(
            CatalogRetriever.build_query_variants(prompt),
            [
                prompt,
                "Build a clinic portal.",
                "Show appointment metrics.",
                "Add a table of upcoming visits.",
            ],
        )

    def test_nomic_uses_asymmetric_document_and_query_prefixes(self):
        embedder = OllamaNomicEmbeddingFunction()
        with patch(
            "pipeline.retriever.ollama.embed",
            return_value=SimpleNamespace(embeddings=[[1.0]]),
        ) as embed:
            embedder(["component description"])
            self.assertEqual(
                embed.call_args.kwargs["input"], ["search_document: component description"]
            )
            embedder.embed_query(["user request"])
            self.assertEqual(
                embed.call_args.kwargs["input"], ["search_query: user request"]
            )

    def test_shortlist_preserves_distinct_query_variant_matches(self):
        result = {
            "ids": [["a", "b", "c"], ["c", "b", "a"], ["b", "c", "a"]],
            "distances": [[0.1, 0.2, 0.3], [0.1, 0.2, 0.3], [0.1, 0.2, 0.3]],
        }

        self.assertEqual(
            CatalogRetriever._balanced_semantic_ids(result, limit=3),
            ["a", "c", "b"],
        )

    def test_reference_blueprints_are_capped_and_do_not_expand_candidate_menu(self):
        body = {
            "id": "body",
            "category": "content",
            "role": "body",
            "page_types": ["landing"],
            "description": "A content section.",
            "companions": ["header", "footer"],
        }
        header = {
            "id": "header",
            "category": "header",
            "role": "header",
            "page_types": ["landing"],
            "description": "A site header.",
            "companions": [],
        }
        footer = {
            "id": "footer",
            "category": "footer",
            "role": "footer",
            "page_types": ["landing"],
            "description": "A site footer.",
            "companions": [],
        }
        unselected = {
            **body,
            "id": "unselected",
            "companions": [],
        }
        blueprints = [
            {
                "id": f"bp{suffix}",
                "page_type": "landing",
                "intent": f"Pattern {suffix}",
                "description": f"Reference {suffix}",
                "components": ["unselected"],
            }
            for suffix in ("a", "b", "c")
        ]
        retriever = CatalogRetriever.__new__(CatalogRetriever)
        retriever.catalog = [body, header, footer, unselected]
        retriever.catalog_map = {item["id"]: item for item in retriever.catalog}
        retriever.blueprints = blueprints
        retriever.blueprint_map = {item["id"]: item for item in blueprints}
        retriever.embedding_function = SimpleNamespace(embed_query=Mock(return_value=[[0.0]] * 4))
        retriever.component_collection = SimpleNamespace(
            query=Mock(
                return_value={
                    "ids": [["body", "unselected"]] * 4,
                    "distances": [[0.1, 0.2]] * 4,
                }
            )
        )
        retriever.blueprint_collection = SimpleNamespace(
            query=Mock(
                return_value={
                    "ids": [["bpa"], ["bpb"], ["bpc"], ["bpa"]],
                    "distances": [[0.1], [0.2], [0.05], [0.3]],
                }
            )
        )

        result = retriever.retrieve("one. two. three.", top_k=1, blueprint_k=1)

        self.assertEqual(len(result.blueprints), 1)
        self.assertEqual(result.blueprints[0]["id"], "bpc")
        self.assertEqual(
            [candidate["id"] for candidate in result.candidates],
            ["body", "header", "footer"],
        )


class SlotFillerTests(unittest.TestCase):
    def test_repeater_fails_instead_of_returning_placeholder_items(self):
        client = OllamaJsonClient()
        filler = SlotFiller(client, {})
        meta = {
            "id": "sample_repeater",
            "description": "A repeated card list.",
            "slots": [],
            "item_slots": ["TITLE"],
            "min_items": 2,
            "max_items": 2,
        }
        invalid = {
            "slots": {},
            "columns": 2,
            "items": [{"TITLE": "{{TITLE}}"}, {"TITLE": "{{TITLE}}"}],
        }

        with patch.object(
            client,
            "chat_json",
            side_effect=[(invalid, 0.0, 0), (invalid, 0.0, 0)],
        ):
            with self.assertRaisesRegex(RuntimeError, "fewer than 2 valid items"):
                filler._fill_repeater(meta, "Build a page.", {}, "  #section-1: Cards")


if __name__ == "__main__":
    unittest.main()
