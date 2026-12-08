from typing import Any

from .llm_client import OllamaJsonClient


class SlotFiller:
    """Step 2: Populates text slots (and repeatable item arrays) per planned section."""

    def __init__(
        self,
        client: OllamaJsonClient,
        catalog_map: dict[str, dict[str, Any]],
    ):
        self.client = client
        self.catalog_map = catalog_map

    @staticmethod
    def _build_standard_schema(slots: list[str]) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "slots": {
                    "type": "object",
                    "properties": {
                        slot: {"type": "string", "maxLength": 140} for slot in slots
                    },
                    "required": slots,
                }
            },
            "required": ["slots"],
        }

    @staticmethod
    def _build_repeater_schema(meta: dict[str, Any]) -> dict[str, Any]:
        container_slots = meta.get("slots", [])
        item_slots = meta.get("item_slots", [])
        min_items = meta.get("min_items", 2)
        max_items = meta.get("max_items", 9)

        item_props: dict[str, Any] = {}
        for slot in item_slots:
            if slot == "TREND":
                item_props[slot] = {"type": "string", "enum": ["up", "down"]}
            else:
                item_props[slot] = {"type": "string", "maxLength": 140}

        return {
            "type": "object",
            "properties": {
                "slots": {
                    "type": "object",
                    "properties": {
                        slot: {"type": "string", "maxLength": 140}
                        for slot in container_slots
                    },
                    "required": container_slots,
                },
                "columns": {"type": "integer", "enum": [2, 3, 4]},
                "items": {
                    "type": "array",
                    "minItems": min_items,
                    "maxItems": max_items,
                    "items": {
                        "type": "object",
                        "properties": item_props,
                        "required": item_slots,
                    },
                },
            },
            "required": ["slots", "columns", "items"],
        }

    def _clean_slot_dict(self, raw_slots: dict[str, Any]) -> dict[str, str]:
        cleaned: dict[str, str] = {}
        for k, v in raw_slots.items():
            val = self.client.clean_text(str(v))
            if k == "INITIAL_COUNT":
                digits = "".join(ch for ch in val if ch.isdigit())
                val = digits if digits else "10"
            cleaned[k] = val
        return cleaned

    def fill_sections(
        self, planned_ids: list[str], user_prompt: str
    ) -> tuple[list[dict[str, Any]], float, int]:
        total_elapsed = 0.0
        total_tokens = 0
        sections: list[dict[str, Any]] = []
        body_index = 0

        for cid in planned_ids:
            meta = self.catalog_map.get(cid)
            if not meta:
                print(f"[Warning] Unknown component '{cid}' skipped")
                continue

            is_chrome = cid in (
                "marketing_headers_1",
                "marketing_footers_1",
                "application_side_menu_1",
            )
            if not is_chrome:
                body_index += 1
            anchor = f"section-{body_index}" if not is_chrome else ""

            if meta.get("type") == "repeater":
                prompt = (
                    f"Populate content for repeatable grid component '{cid}' based on the user request.\n"
                    "Rules:\n"
                    "- Every field inside every item MUST be filled with realistic, domain-specific plain text (never leave fields blank, NO HTML or markdown).\n"
                    "- For KPI stats: LABEL is the metric name (e.g. 'Total Tasks'), VALUE is a number/metric (e.g. '42'), CHANGE is a percentage (e.g. '12.5%'), PERIOD is a timeframe (e.g. 'vs last week').\n"
                    "- Choose 'columns' (2, 3, or 4) and generate an appropriate number of 'items' (e.g., 3, 4, 6, or 9) to match the prompt."
                )
                data, dt, tokens = self.client.chat_json(
                    system_prompt=prompt,
                    user_prompt=user_prompt,
                    schema=self._build_repeater_schema(meta),
                )
                total_elapsed += dt
                total_tokens += tokens

                filled_slots = self._clean_slot_dict(data.get("slots", {}))
                cleaned_items = [self._clean_slot_dict(item) for item in data.get("items", [])]
                columns = data.get("columns", 3)

                print(f"[Step 2 - {cid}] ({dt:.2f}s) -> cols={columns}, items={len(cleaned_items)}")
                sections.append(
                    {
                        "id": cid,
                        "anchor": anchor,
                        "slots": filled_slots,
                        "columns": columns,
                        "items": cleaned_items,
                    }
                )
            else:
                slots = meta.get("slots", [])
                filled_slots = {}
                if slots:
                    prompt = (
                        f"Populate text slots for '{cid}' based on the user request.\n"
                        "Rules:\n"
                        "- Fill all content slots with realistic domain data (e.g., actual tasks, projects, dates, statuses)—NEVER copy UI spec words like 'Sidebar', 'Top Navigation', 'Modal', or 'Button' into content slots.\n"
                        "- Output concise, single-line plain text (NO HTML tags or markdown).\n"
                        "- For INITIAL_COUNT, output digits only (e.g. '12').\n"
                        "- Set unused optional nav/group slots (NAV_4..NAV_6, GROUP_2_TITLE) to empty string \"\"."
                    )
                    data, dt, tokens = self.client.chat_json(
                        system_prompt=prompt,
                        user_prompt=user_prompt,
                        schema=self._build_standard_schema(slots),
                    )
                    total_elapsed += dt
                    total_tokens += tokens
                    filled_slots = self._clean_slot_dict(data.get("slots", {}))
                    print(f"[Step 2 - {cid}] ({dt:.2f}s) -> {filled_slots}")

                sections.append(
                    {
                        "id": cid,
                        "anchor": anchor,
                        "slots": filled_slots,
                    }
                )

        return sections, total_elapsed, total_tokens