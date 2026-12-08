import json
from pathlib import Path
from typing import Any

from .assemble import PageAssembler
from .llm_client import OllamaJsonClient
from .planner import LayoutPlanner, PlanningError
from .retriever import CatalogRetriever
from .slot_filler import SlotFiller


class QwenPageGenerator:
    """
    Retrieval-augmented UI generator:
      0. CatalogRetriever -> semantic candidate components, companions and reference blueprints
      1. Feasibility gate -> the SLM checks the candidates really cover the request
      2. LayoutPlanner    -> the SLM composes theme + ordered sections from the candidates
      3. SlotFiller       -> the SLM fills text slots and repeater item arrays
      4. PageAssembler    -> deterministic assembly of verified HTML/JS templates
    """

    def __init__(
        self,
        model: str = "qwen3:4b",
        project_root: str | Path | None = None,
        temperature: float = 0.2,
        top_k: int = 6,
    ):
        self.model = model
        self.top_k = top_k
        self.project_root = (
            Path(project_root) if project_root else Path(__file__).resolve().parent.parent
        )
        self.catalog_dir = self.project_root / "catalog"
        self.catalog_path = self.catalog_dir / "catalog.json"

        self.client = OllamaJsonClient(model=model, temperature=temperature)
        self.assembler = PageAssembler(
            catalog_path=self.catalog_path,
            catalog_dir=self.catalog_dir,
        )
        self.catalog_raw = list(self.assembler.catalog.values())
        self.retriever = CatalogRetriever(project_root=self.project_root)
        self.planner = LayoutPlanner(
            client=self.client,
            catalog_raw=self.catalog_raw,
            icon_keys=list(self.assembler.icons.keys()),
        )
        self.slot_filler = SlotFiller(
            client=self.client,
            catalog_map=self.assembler.catalog,
        )

    def plan_page(self, user_prompt: str) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        retrieval = self.retriever.retrieve(user_prompt, top_k=self.top_k)
        stats: dict[str, Any] = {
            "model": self.model,
            "retrieved_ids": [c["id"] for c in retrieval.candidates],
            "retrieval_scores": retrieval.scores,
            "reference_blueprints": [b["id"] for b in retrieval.blueprints],
            "retrieval_sec": round(retrieval.elapsed_sec, 4),
            "planned_ids": [],
        }
        print(
            f"[Step 0 - Retrieval] ({retrieval.elapsed_sec:.2f}s, {retrieval.query_count} query vectors) -> "
            f"{[(c['id'], retrieval.scores[c['id']]) for c in retrieval.candidates]} "
            f"blueprints={[(b['id'], b['similarity']) for b in retrieval.blueprints]}"
        )

        verdict = self.planner.check_capability(user_prompt, retrieval)
        elapsed = retrieval.elapsed_sec + verdict.elapsed_sec
        tokens = verdict.output_tokens
        stats["requirements"] = verdict.requirements

        if not verdict.can_build:
            stats.update(
                status="unsupported",
                reason=verdict.reasoning,
                elapsed_sec=round(elapsed, 2),
                output_tokens=tokens,
            )
            return None, stats

        try:
            page_plan = self.planner.plan(user_prompt, retrieval, verdict.page_type)
        except PlanningError as err:
            stats.update(
                status="error",
                reason=str(err),
                elapsed_sec=round(elapsed, 2),
                output_tokens=tokens,
            )
            return None, stats

        sections, t_fill, tok_fill = self.slot_filler.fill_sections(
            page_plan.section_ids, user_prompt
        )
        stats.update(
            status="ok",
            page_type=verdict.page_type,
            rationale=page_plan.rationale,
            planned_ids=page_plan.section_ids,
            elapsed_sec=round(elapsed + page_plan.elapsed_sec + t_fill, 2),
            output_tokens=tokens + page_plan.output_tokens + tok_fill,
        )
        return {"theme": page_plan.theme, "sections": sections}, stats

    def generate_page(
        self,
        user_prompt: str,
        title: str = "Generated Page",
        output_path: str | Path | None = None,
    ) -> tuple[str, dict[str, Any]]:
        plan, stats = self.plan_page(user_prompt)

        if plan is None:
            print(
                f"[Aborted] Skipping assembly: "
                f"{ascii(stats.get('reason', 'Unsupported request'))}"
            )
            return "", stats

        html_output = self.assembler.build_page(plan, title=title)

        if output_path is not None:
            out_file = Path(output_path)
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_text(html_output, encoding="utf-8")

        return html_output, stats
