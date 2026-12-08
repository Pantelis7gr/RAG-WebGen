import json
from pathlib import Path
from typing import Any

from .assemble import PageAssembler
from .llm_client import OllamaJsonClient
from .planner import LayoutPlanner
from .slot_filler import SlotFiller


class QwenPageGenerator:
    """
    Four-step deterministic UI generator for 3B-4B SLMs:
      0. CapabilityGate -> Verify catalog can fulfill the request before planning
      1. LayoutPlanner  -> Pick theme (mode, accent, icon) and ordered section IDs
      2. SlotFiller     -> Fill text slots and repeater item arrays
      3. PageAssembler  -> Assemble HTML, resolve links/media, and attach JS runtimes
    """

    def __init__(
        self,
        model: str = "qwen3:4b",
        project_root: str | Path | None = None,
        temperature: float = 0.2,
    ):
        self.model = model
        self.project_root = (
            Path(project_root) if project_root else Path(__file__).resolve().parent.parent
        )
        self.catalog_dir = self.project_root / "catalog"
        self.catalog_path = self.catalog_dir / "catalog.json"

        self.catalog_raw = json.loads(self.catalog_path.read_text(encoding="utf-8"))

        self.client = OllamaJsonClient(model=model, temperature=temperature)
        self.assembler = PageAssembler(
            catalog_path=self.catalog_path,
            catalog_dir=self.catalog_dir,
        )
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
        can_build, page_type, reason, t0, tok0 = self.planner.check_capability(user_prompt)

        if not can_build:
            stats = {
                "model": self.model,
                "status": "unsupported",
                "reason": reason,
                "elapsed_sec": round(t0, 2),
                "output_tokens": tok0,
            }
            return None, stats

        theme, planned_ids, t1, tok1 = self.planner.plan(user_prompt, page_type=page_type)
        sections, t2, tok2 = self.slot_filler.fill_sections(planned_ids, user_prompt)

        plan = {"theme": theme, "sections": sections}
        stats = {
            "model": self.model,
            "status": "ok",
            "page_type": page_type,
            "elapsed_sec": round(t0 + t1 + t2, 2),
            "output_tokens": tok0 + tok1 + tok2,
        }
        return plan, stats

    def generate_page(
        self,
        user_prompt: str,
        title: str = "Generated Page",
        output_path: str | Path | None = None,
    ) -> tuple[str, dict[str, Any]]:
        plan, stats = self.plan_page(user_prompt)

        if plan is None:
            print(f"[Aborted] Skipping assembly: {stats.get('reason', 'Unsupported request')}")
            return "", stats

        html_output = self.assembler.build_page(plan, title=title)

        if output_path is not None:
            out_file = Path(output_path)
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_text(html_output, encoding="utf-8")

        return html_output, stats