import csv
import datetime
from itertools import count
import json
import re
import time
from pathlib import Path
from typing import Any
import webbrowser

from .assemble import PageAssembler
from .llm_client import OllamaJsonClient
from .planner import LayoutPlanner, PlanningError
from .retriever import CatalogRetriever
from .slot_filler import SlotFiller

CSV_FIELDS = [
    "timestamp",
    "model",
    "website_name",
    "status",
    "page_type",
    "prompt",
    "retrieved_count",
    "planned_count",
    "planned_components",
    "retrieval_sec",
    "gate_sec",
    "layout_sec",
    "slot_fill_sec",
    "assemble_sec",
    "total_sec",
    "output_tokens",
    "output_dir",
    "reason",
]


class QwenPageGenerator:
    """
    Retrieval-augmented UI generator:
      0. CatalogRetriever -> semantic candidate components, companions and reference blueprints
      1. Feasibility gate -> the SLM checks the candidates really cover the request
      2. LayoutPlanner    -> the SLM composes theme + ordered sections from the candidates
      3. SlotFiller       -> the SLM fills text slots
      4. PageAssembler    -> deterministic assembly of verified HTML/JS templates
    """

    def __init__(
        self,
        model: str = "qwen3:4b",
        project_root: str | Path | None = None,
        temperature: float = 0.2,
        top_k: int = 6,
        stats_csv_path: str | Path | None = None,
    ):
        self.model = model
        self.top_k = top_k
        self.project_root = (
            Path(project_root) if project_root else Path(__file__).resolve().parent.parent
        )
        self.stats_csv_path = (
            Path(stats_csv_path)
            if stats_csv_path
            else self.project_root / "output" / "Benchmark.csv"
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

    @staticmethod
    def _safe_slug(name: str, fallback: str = "site") -> str:
        cleaned = re.sub(r"[^\w-]+", "_", name.strip()).strip("_")
        return cleaned or fallback

    def _save_run_folder(
        self,
        website_name: str,
        user_prompt: str,
        html_output: str,
        stats: dict[str, Any],
        open_browser: bool = False,
    ) -> Path:
        model_dir = self.project_root / "output" / self._safe_slug(self.model.replace(":", "_"))
        site_slug = self._safe_slug(website_name)

        for i in count(1):
            output_dir = model_dir / f"{site_slug}_{i}"
            if not output_dir.exists():
                output_dir.mkdir(parents=True, exist_ok=True)
                index_path = output_dir / "index.html"
                index_path.write_text(html_output, encoding="utf-8")
                (output_dir / "prompt.json").write_text(
                    json.dumps({"website_name": website_name, "prompt": user_prompt}, indent=2),
                    encoding="utf-8",
                )
                if open_browser:
                    webbrowser.open(index_path.resolve().as_uri())
                return output_dir

        raise RuntimeError("Failed to allocate output directory")

    def _append_stats_csv(self, user_prompt: str, stats: dict[str, Any]) -> None:
        self.stats_csv_path.parent.mkdir(parents=True, exist_ok=True)
        write_header = (
            not self.stats_csv_path.exists() or self.stats_csv_path.stat().st_size == 0
        )

        row = {
            "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
            "model": stats.get("model", self.model),
            "website_name": stats.get("website_name", ""),
            "status": stats.get("status", ""),
            "page_type": stats.get("page_type", ""),
            "prompt": " ".join(user_prompt.split()),
            "retrieved_count": len(stats.get("retrieved_ids", [])),
            "planned_count": len(stats.get("planned_ids", [])),
            "planned_components": "|".join(stats.get("planned_ids", [])),
            "retrieval_sec": stats.get("retrieval_sec", 0.0),
            "gate_sec": stats.get("gate_sec", 0.0),
            "layout_sec": stats.get("layout_sec", 0.0),
            "slot_fill_sec": stats.get("slot_fill_sec", 0.0),
            "assemble_sec": stats.get("assemble_sec", 0.0),
            "total_sec": stats.get("elapsed_sec", 0.0),
            "output_tokens": stats.get("output_tokens", 0),
            "output_dir": stats.get("output_dir", ""),
            "reason": stats.get("reason", ""),
        }

        with self.stats_csv_path.open("a", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
            if write_header:
                writer.writeheader()
            writer.writerow(row)

    def plan_page(self, user_prompt: str) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        retrieval = self.retriever.retrieve(user_prompt, top_k=self.top_k)
        stats: dict[str, Any] = {
            "model": self.model,
            "retrieved_ids": [c["id"] for c in retrieval.candidates],
            "retrieval_scores": retrieval.scores,
            "reference_blueprints": [b["id"] for b in retrieval.blueprints],
            "retrieval_sec": round(retrieval.elapsed_sec, 4),
            "gate_sec": 0.0,
            "layout_sec": 0.0,
            "slot_fill_sec": 0.0,
            "assemble_sec": 0.0,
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
        stats["gate_sec"] = round(verdict.elapsed_sec, 4)
        stats["requirements"] = verdict.requirements

        if not verdict.can_build:
            stats.update(
                status="unsupported",
                reason=verdict.reasoning,
                elapsed_sec=round(elapsed, 4),
                output_tokens=tokens,
            )
            return None, stats

        try:
            page_plan = self.planner.plan(user_prompt, retrieval, verdict.page_type)
        except PlanningError as err:
            stats.update(
                status="error",
                reason=str(err),
                elapsed_sec=round(elapsed, 4),
                output_tokens=tokens,
            )
            return None, stats

        stats["layout_sec"] = round(page_plan.elapsed_sec, 4)

        sections, t_fill, tok_fill = self.slot_filler.fill_sections(
            page_plan.section_ids, user_prompt
        )
        stats.update(
            status="ok",
            page_type=verdict.page_type,
            rationale=page_plan.rationale,
            planned_ids=page_plan.section_ids,
            slot_fill_sec=round(t_fill, 4),
            elapsed_sec=round(elapsed + page_plan.elapsed_sec + t_fill, 4),
            output_tokens=tokens + page_plan.output_tokens + tok_fill,
        )
        return {"theme": page_plan.theme, "sections": sections}, stats

    def generate_page(
        self,
        user_prompt: str,
        title: str = "Generated Page",
        website_name: str | None = None,
        output_path: str | Path | None = None,
        open_browser: bool = False,
    ) -> tuple[str, dict[str, Any]]:
        plan, stats = self.plan_page(user_prompt)
        if website_name:
            stats["website_name"] = website_name

        if plan is None:
            print(
                f"[Aborted] Skipping assembly: "
                f"{ascii(stats.get('reason', 'Unsupported request'))}"
            )
            self._append_stats_csv(user_prompt, stats)
            return "", stats

        t0 = time.perf_counter()
        html_output = self.assembler.build_page(plan, title=title)
        assemble_dt = time.perf_counter() - t0

        stats["assemble_sec"] = round(assemble_dt, 4)
        stats["elapsed_sec"] = round(stats["elapsed_sec"] + assemble_dt, 4)

        if website_name:
            saved_dir = self._save_run_folder(
                website_name=website_name,
                user_prompt=user_prompt,
                html_output=html_output,
                stats=stats,
                open_browser=open_browser,
            )
            stats["output_dir"] = str(saved_dir.relative_to(self.project_root))
        elif output_path is not None:
            out_file = Path(output_path)
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_text(html_output, encoding="utf-8")
            if open_browser:
                webbrowser.open(out_file.resolve().as_uri())

        self._append_stats_csv(user_prompt, stats)
        return html_output, stats