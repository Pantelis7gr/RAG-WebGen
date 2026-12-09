import json
from dataclasses import dataclass, field
from typing import Any

from .llm_client import OllamaJsonClient
from .retriever import RetrievalResult

DEFAULT_ICONS = ["default"]
ACCENTS = ["indigo", "teal", "blue", "rose"]
PAGE_TYPES = ["landing", "dashboard"]


class PlanningError(RuntimeError):
    """The planner could not produce a usable section list."""


@dataclass
class CapabilityVerdict:
    can_build: bool
    page_type: str
    reasoning: str
    requirements: list[dict[str, Any]] = field(default_factory=list)
    elapsed_sec: float = 0.0
    output_tokens: int = 0


@dataclass
class PagePlan:
    theme: dict[str, Any]
    section_ids: list[str]
    rationale: str
    elapsed_sec: float = 0.0
    output_tokens: int = 0


class LayoutPlanner:
    """
    Step 1: Feasibility gate. The SLM lists the user's requirements, cites which
            retrieved candidate (if any) covers each, and then decides `can_build`.
    Step 2: Planner. The SLM picks theme + ordered sections from the retrieved candidates.

    Retrieval only supplies candidates; every selection below is the model's judgment.
    Code here is limited to schema enforcement and structural page-shell ordering.
    """

    def __init__(
        self,
        client: OllamaJsonClient,
        catalog_raw: list[dict[str, Any]],
        icon_keys: list[str] | None = None,
    ):
        self.client = client
        self.catalog_raw = catalog_raw
        self.catalog_map = {item["id"]: item for item in catalog_raw}
        self.icon_keys = icon_keys or DEFAULT_ICONS

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _capability_view(
        retrieval: RetrievalResult, items: list[dict[str, Any]] | None = None
    ) -> list[dict[str, Any]]:
        view = []
        for item in items if items is not None else retrieval.candidates:
            entry = {
                "id": item["id"],
                "role": item.get("role", "body"),
                "page_types": item.get("page_types", []),
                "interactive": "js" in item,
                "description": item["description"],
            }
            if item.get("not_supported"):
                entry["not_supported"] = item["not_supported"]
            view.append(entry)
        return view

    @staticmethod
    def _blueprint_view(retrieval: RetrievalResult) -> list[dict[str, Any]]:
        return [
            {
                "id": bp["id"],
                "page_type": bp["page_type"],
                "intent": bp["intent"],
                "components": bp["components"],
            }
            for bp in retrieval.blueprints
        ]

    # ------------------------------------------------------------------ step 1: gate
    def check_capability(
        self, user_prompt: str, retrieval: RetrievalResult
    ) -> CapabilityVerdict:
        candidate_ids = [item["id"] for item in retrieval.candidates]
        schema = {
            "type": "object",
            "properties": {
                "requirements": {
                    "type": "array",
                    "maxItems": 8,
                    "items": {
                        "type": "object",
                        "properties": {
                            "feature": {"type": "string", "maxLength": 80},
                            "core": {"type": "boolean"},
                            "covered_by": {"type": "string", "enum": candidate_ids + ["none"]},
                        },
                        "required": ["feature", "core", "covered_by"],
                    },
                },
                "reasoning": {"type": "string", "maxLength": 160},
                "can_build": {"type": "boolean"},
                "page_type": {"type": "string", "enum": PAGE_TYPES + ["unsupported"]},
            },
            "required": ["requirements", "reasoning", "can_build", "page_type"],
        }

        system_prompt = f"""You are the feasibility gatekeeper of a modular UI builder. It assembles frontend prototypes from a fixed library of components; it cannot write custom code.

RETRIEVED CANDIDATE COMPONENTS (semantic search results; the only things the builder can use):
{json.dumps(self._capability_view(retrieval), separators=(",", ":"))}

REFERENCE PATTERNS (optional examples of past page compositions; they may not fit this request):
{json.dumps(self._blueprint_view(retrieval), separators=(",", ":"))}

TASK:
1. Extract the user's distinct requested features, sections, and UI elements into "requirements". Ignore pure styling (colours, fonts, spacing), exact copy wording, accessibility attributes, and responsive breakpoints.
2. For each requirement, set "covered_by" to the id of the candidate whose description fulfils it, or "none" when no candidate does. A candidate fulfils a requirement only if its description supports that function and its "not_supported" note does not exclude it.
  - Plain text content (bios, "about me" info, creator claims, hobbies, or skills) does NOT need a custom widget: map personal/brand intros or creator claims to marketing_banners_1 and lists of hobbies, skills, or highlights to marketing_feature_grids_1.
3. Classify each requirement with "core": true or "core": false:
  - Set "core": true ONLY for substantive functional features, interactive widgets, or primary content sections (e.g. hero intro, feature/item cards, signup form, task board, FAQ, data table, navigation).
  - Set "core": false for decorative extras, standalone visual placeholder boxes or product icons/SVGs, specific HTML/DOM IDs or classes, and custom CSS layout or animation rules.
4. Set "can_build": true only if EVERY "core": true requirement has a valid "covered_by" candidate (not "none"). Otherwise set "can_build": false and "page_type": "unsupported". Client-side behaviours described by candidates (validation, counters, filtering, local storage) count as supported; games, simulations, media editors, charting, payments, and real back-ends are not.
5. If buildable, set "page_type": "landing" (marketing, portfolio, or content website framed by header and footer) or "dashboard" (application workspace framed by a sidebar and built-in top bar). Every covering component must support the chosen "page_type" (do not use "landing"-only components like marketing_headers_1 for a "dashboard" page; dashboard navigation and top bar are covered by application_side_menu_1).
6. "reasoning" is one short plain sentence."""

        verdict, dt, tokens = self.client.chat_json(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            schema=schema,
            max_tokens=700,
        )

        requirements = verdict.get("requirements", [])
        can_build = bool(verdict["can_build"])
        page_type = verdict["page_type"]
        reasoning = verdict.get("reasoning", "")

        # Reconcile page_type compatibility on covered requirements:
        # Dashboard pages have a built-in topbar + sidebar shell (application_side_menu_1),
        # so a landing header mapped to a dashboard topbar requirement is satisfied by the shell.
        if can_build and page_type in PAGE_TYPES:
            for req in requirements:
                cov = req.get("covered_by", "none")
                if cov == "none" or cov not in self.catalog_map:
                    continue
                comp = self.catalog_map[cov]
                if page_type not in comp.get("page_types", []):
                    if page_type == "dashboard" and comp.get("role") == "header":
                        sidebar_id = next(
                            (cid for cid in candidate_ids if self.catalog_map[cid].get("role") == "sidebar"),
                            None,
                        )
                        if sidebar_id:
                            req["covered_by"] = sidebar_id
                        else:
                            req["core"] = False
                    else:
                        req["covered_by"] = "none"

        # Consistency check on the model's own evidence: a verdict of "buildable"
        # contradicting a core requirement it marked as uncovered is rejected.
        uncovered = [r["feature"] for r in requirements if r["core"] and r["covered_by"] == "none"]
        if can_build and uncovered:
            can_build = False
            reasoning = f"Core requirement not covered: {uncovered[0]}"
        if not can_build or page_type == "unsupported":
            can_build, page_type = False, "unsupported"

        print(
            f"[Step 1 - Gate] ({dt:.2f}s) -> can_build={can_build}, "
            f"type={page_type} ({ascii(reasoning)})"
        )
        for req in requirements:
            print(
                f"    - {ascii(req['feature'])} "
                f"[{'core' if req['core'] else 'minor'}] -> {req['covered_by']}"
            )
        return CapabilityVerdict(can_build, page_type, reasoning, requirements, dt, tokens)

    # ------------------------------------------------------------------ step 2: plan
    @staticmethod
    def _eligible(retrieval: RetrievalResult, page_type: str) -> list[dict[str, Any]]:
        return [c for c in retrieval.candidates if page_type in c.get("page_types", [])]

    def _build_planner_schema(self, menu_ids: list[str]) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "rationale": {"type": "string", "maxLength": 200},
                "sections": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 8,
                    "items": {"type": "string", "enum": menu_ids},
                },
                "theme": {
                    "type": "object",
                    "properties": {
                        "dark_mode": {"type": "boolean"},
                        "accent": {"type": "string", "enum": ACCENTS},
                        "icon": {"type": "string", "enum": self.icon_keys},
                    },
                    "required": ["dark_mode", "accent", "icon"],
                },
            },
            "required": ["rationale", "sections", "theme"],
        }

    def _build_planner_prompt(
        self, menu: list[dict[str, Any]], retrieval: RetrievalResult, page_type: str
    ) -> str:
        return f"""You are the page planner of a modular UI builder. The request was judged buildable as a "{page_type}" page. Compose the page from the candidate components below.

CANDIDATE COMPONENTS (the only ids you may select):
{json.dumps(self._capability_view(retrieval, menu), separators=(",", ":"))}

REFERENCE PATTERNS (optional; similarity {', '.join(f"{b['id']}={b['similarity']}" for b in retrieval.blueprints)} is only a rough embedding hint):
{json.dumps(self._blueprint_view(retrieval), separators=(",", ":"))}

HOW TO PLAN:
- Read the whole request and cover every distinct feature or section the user asked for with the candidate whose description fits it best.
- A reference pattern is only inspiration. Adopt it if it matches the request, adapt it (add, drop, reorder), or ignore it.
- Do not select components for things the user did not ask for, and do not select two components that do the same job. When the user asks for a complete page or website, you may add the supporting sections such a page normally has, if they are compatible with the request.
- List sections in top-to-bottom reading order. Components with role "header", "footer" or "sidebar" form the page frame; the builder positions them correctly and adds a missing frame automatically.
- "rationale": one short sentence on why this composition fits.
- Theme: "dark_mode" true only when the user asks for a dark/night look; otherwise false. "accent" is the allowed colour closest to the colours or mood the user describes. "icon" is the brand icon that fits best (or "default")."""

    def _order_sections(self, section_ids: list[str], page_type: str) -> list[str]:
        """Pure structural ordering: dedupe, then frame the body with the page-type shell."""
        seen: set[str] = set()
        valid = []
        for cid in section_ids:
            if cid in self.catalog_map and cid not in seen:
                seen.add(cid)
                valid.append(cid)

        def by_role(role: str) -> list[str]:
            return [c for c in valid if self.catalog_map[c].get("role") == role]

        def default_shell(role: str) -> list[str]:
            for item in self.catalog_raw:
                if item.get("role") == role and page_type in item.get("page_types", []):
                    return [item["id"]]
            return []

        body = [c for c in valid if self.catalog_map[c].get("role", "body") == "body"]
        if page_type == "dashboard":
            sidebar = by_role("sidebar")[:1] or default_shell("sidebar")
            return sidebar + body
        header = by_role("header")[:1] or default_shell("header")
        footer = by_role("footer")[:1] or default_shell("footer")
        return header + body + footer

    def plan(
        self, user_prompt: str, retrieval: RetrievalResult, page_type: str
    ) -> PagePlan:
        menu = self._eligible(retrieval, page_type)
        if not menu:
            raise PlanningError(f"No retrieved component can be used on a {page_type} page")
        menu_ids = [item["id"] for item in menu]

        layout, dt, tokens = self.client.chat_json(
            system_prompt=self._build_planner_prompt(menu, retrieval, page_type),
            user_prompt=user_prompt,
            schema=self._build_planner_schema(menu_ids),
            max_tokens=500,
        )
        ordered_ids = self._order_sections(layout["sections"], page_type)
        if not any(self.catalog_map[c].get("role", "body") == "body" for c in ordered_ids):
            raise PlanningError("Planner selected no content sections")

        print(f"[Step 2 - Layout] ({dt:.2f}s) -> theme={layout['theme']}, sections={ordered_ids}")
        print(f"    rationale: {ascii(layout['rationale'])}")
        return PagePlan(layout["theme"], ordered_ids, layout["rationale"], dt, tokens)