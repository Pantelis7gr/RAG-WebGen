import json
from typing import Any

from .llm_client import OllamaJsonClient

DEFAULT_ICONS = ["default", "bolt", "chart", "cube", "fire", "shield", "sparkles"]


class LayoutPlanner:
    """
    Step 0: Feasibility gatekeeper (checks whether the catalog can fulfill the request).
    Step 1: Selects theme (mode, accent, brand icon) and an ordered list of section IDs.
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

    def _build_capability_summary(self) -> list[dict[str, Any]]:
        """Auto-summarizes catalog capabilities without exposing full component schemas."""
        return [
            {
                "category": item["category"],
                "tags": item["tags"],
                "interactive": "js" in item,
            }
            for item in self.catalog_raw
        ]

    def check_capability(self, user_prompt: str) -> tuple[bool, str, str, float, int]:
        """Step 0: Decides whether the catalog can fulfill the request before picking components."""
        schema = {
            "type": "object",
            "properties": {
                "can_build": {"type": "boolean"},
                "page_type": {
                    "type": "string",
                    "enum": ["landing", "dashboard", "unsupported"],
                },
                "reasoning": {"type": "string", "maxLength": 160},
            },
            "required": ["reasoning", "can_build", "page_type"],
        }

        system_prompt = f"""You are a feasibility gatekeeper for a modular UI builder.
Decide whether the user's CORE request can be built using ONLY the capabilities listed below.

AVAILABLE CAPABILITIES:
{json.dumps(self._build_capability_summary(), separators=(",", ":"))}

RULES:
- Set "can_build": false and "page_type": "unsupported" if the user's core goal requires unsupported functionality (e.g., 3D graphics/games, video/audio players, interactive maps, payment checkouts, rich text/code editors, real-time chat).
- Ignore minor decorative details (like social icons or subtle animations); judge whether the MAIN purpose of the page is supported.
- If buildable, set "can_build": true and classify "page_type" as "landing" for static webpages that dont require advanced interactions or "dashboard" (admin panel, KPI metrics, data table, task board).
- Write "reasoning" as ONE short sentence under 12 words (no numbered lists or parentheses).
"""

        verdict, dt, tokens = self.client.chat_json(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            schema=schema,
        )
        can_build = bool(verdict.get("can_build", False))
        page_type = verdict.get("page_type", "unsupported")
        reason = verdict.get("reasoning", "")

        if not can_build or page_type == "unsupported":
            can_build = False
            page_type = "unsupported"

        print(f"[Step 0 - Gate] ({dt:.2f}s) -> can_build={can_build}, type={page_type} ({reason})")
        return can_build, page_type, reason, dt, tokens

    def _filter_catalog_for_prompt(self, page_type: str) -> list[dict[str, Any]]:
        """Keeps Step 1 focused by separating dashboard blocks from landing-page blocks."""
        is_dashboard = page_type == "dashboard"

        dashboard_extras = {"widget_task_manager", "widget_login_form"}
        landing_extras = {
            "content_card_grid",
            "media_card_grid",
            "pricing_card_grid",
            "application_accordions_1",
            "widget_stock_order",
            "widget_login_form",
        }

        filtered = [
            item
            for item in self.catalog_raw
            if (is_dashboard and (item["id"].startswith("application_") or item["id"] in dashboard_extras))
            or (not is_dashboard and (item["id"].startswith("marketing_") or item["id"] in landing_extras))
        ]
        return filtered or self.catalog_raw

    def _build_planner_schema(self, menu_items: list[dict[str, Any]]) -> dict[str, Any]:
        valid_ids = [item["id"] for item in menu_items]
        return {
            "type": "object",
            "properties": {
                "theme": {
                    "type": "object",
                    "properties": {
                        "dark_mode": {"type": "boolean"},
                        "accent": {
                            "type": "string",
                            "enum": ["indigo", "teal", "blue", "rose"],
                        },
                        "icon": {
                            "type": "string",
                            "enum": self.icon_keys,
                        },
                    },
                    "required": ["dark_mode", "accent", "icon"],
                },
                "sections": {
                    "type": "array",
                    "minItems": 2,
                    "items": {"type": "string", "enum": valid_ids},
                },
            },
            "required": ["theme", "sections"],
        }

    def _build_planner_prompt(self, menu_items: list[dict[str, Any]]) -> str:
        compact_menu = [
            {"id": item["id"], "category": item["category"], "tags": item["tags"]}
            for item in menu_items
        ]
        return f"""You are a UI page planner. Select an ordered list of component IDs that fulfills every part of the user's request.

CATALOG:
{json.dumps(compact_menu, separators=(",", ":"))}

RULES:
1. LANDING PAGES:
- Start with "marketing_headers_1" and end with "marketing_footers_1".
- Use "marketing_banners_1" for the hero section.
- Use "content_card_grid" for menus, services, or multi-item lists; "media_card_grid" for image galleries/portfolios/teams; "pricing_card_grid" for pricing tiers; "application_accordions_1" for FAQs.
- Include "marketing_newsletter_signup_1" ONLY when newsletter/waitlist signup is requested.
- Include interactive blocks ("widget_stock_order", "widget_login_form") directly in the section list when requested.

2. DASHBOARDS:
- Start with "application_side_menu_1", followed by requested KPIs ("application_stats_1"), tables ("application_tables_1"), or interactive tools ("widget_task_manager").
- Do NOT include 'application_tables_1' when 'widget_task_manager' is selected, unless the user explicitly asks for a separate data table or spreadsheet view.

3. THEME:
- Pick "accent" ("indigo", "teal", "blue", "rose") and "dark_mode" matching the user's style.
- Pick a matching brand "icon" from the enum, or "default" if none clearly fits.
"""

    def _order_sections(self, section_ids: list[str], page_type: str) -> list[str]:
        """Pure structural ordering (keeps header/sidebar first and footer last)."""
        valid = [cid for cid in section_ids if cid in self.catalog_map]

        if page_type == "dashboard":
            rest = [cid for cid in valid if cid != "application_side_menu_1"]
            if "application_side_menu_1" in self.catalog_map:
                return ["application_side_menu_1"] + rest
            return rest

        headers = ["marketing_headers_1"] if "marketing_headers_1" in valid else []
        footers = ["marketing_footers_1"] if "marketing_footers_1" in valid else []
        body = [
            cid
            for cid in valid
            if cid not in ("marketing_headers_1", "marketing_footers_1")
        ]
        return headers + body + footers

    def plan(
        self, user_prompt: str, page_type: str = "landing"
    ) -> tuple[dict[str, Any], list[str], float, int]:
        menu_items = self._filter_catalog_for_prompt(page_type)
        layout, dt, tokens = self.client.chat_json(
            system_prompt=self._build_planner_prompt(menu_items),
            user_prompt=user_prompt,
            schema=self._build_planner_schema(menu_items),
        )
        ordered_ids = self._order_sections(layout["sections"], page_type)
        print(f"[Step 1 - Layout] ({dt:.2f}s) -> theme={layout['theme']}, sections={ordered_ids}")
        return layout["theme"], ordered_ids, dt, tokens