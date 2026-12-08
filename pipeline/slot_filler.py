import datetime
import fnmatch
import re
from typing import Any

from .llm_client import OllamaJsonClient

SLOT_MAX_LEN = 160
# identifiers such as INITIAL_COUNT / application_accordions_1, template braces, filler notes
LEAK_PATTERN = re.compile(
    r"^[A-Z][A-Z0-9]*_[A-Z0-9_]+$|^[a-z]+(?:_[a-z0-9]+)+$|\{\{|\(truncated|lorem ipsum", re.IGNORECASE
)
NAV_ACTION_VERB_PATTERN = re.compile(
    r"^(?:add|edit|delete|remove|filter|search|create|update|submit)\b", re.IGNORECASE
)


class SlotFiller:
    """Step 3: Populates text slots per planned section."""

    def __init__(
        self,
        client: OllamaJsonClient,
        catalog_map: dict[str, dict[str, Any]],
    ):
        self.client = client
        self.catalog_map = catalog_map

    # ------------------------------------------------------------------ slot metadata
    @staticmethod
    def slot_hint(meta: dict[str, Any], slot: str) -> str:
        hints = meta.get("slot_hints", {})
        if slot in hints:
            return hints[slot]
        # wildcard hints such as "NAV_*" or "ROW_*_COL_1"; the most specific pattern wins
        matches = [p for p in hints if "*" in p and fnmatch.fnmatchcase(slot, p)]
        if matches:
            return hints[max(matches, key=lambda p: len(p.replace("*", "")))]
        return ""

    @classmethod
    def is_optional(cls, meta: dict[str, Any], slot: str) -> bool:
        hint = cls.slot_hint(meta, slot).lower()
        return "empty" in hint or "may be empty" in hint

    def _slot_guide(self, meta: dict[str, Any], slots: list[str]) -> str:
        lines = []
        for slot in slots:
            hint = self.slot_hint(meta, slot)
            lines.append(f"- {slot}: {hint}" if hint else f"- {slot}")
        return "\n".join(lines)

    @staticmethod
    def _looks_broken(value: str, meta: dict[str, Any], slot: str, optional: bool) -> bool:
        stripped = value.strip()
        if not stripped:
            return not optional
        if slot.startswith("NAV_") or (slot.startswith("GROUP_") and "_ITEM_" in slot):
            if NAV_ACTION_VERB_PATTERN.search(stripped):
                return True
        return bool(LEAK_PATTERN.search(stripped)) or stripped in meta.get("slots", []) or stripped == meta["id"]

    # ------------------------------------------------------------------ schemas
    @staticmethod
    def _build_standard_schema(slots: list[str]) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "slots": {
                    "type": "object",
                    "properties": {
                        slot: {"type": "string", "maxLength": SLOT_MAX_LEN} for slot in slots
                    },
                    "required": slots,
                }
            },
            "required": ["slots"],
        }

    def _clean_slot_dict(self, raw_slots: dict[str, Any]) -> dict[str, str]:
        cleaned: dict[str, str] = {}
        for key, value in raw_slots.items():
            val = self.client.clean_text(str(value))
            if key == "INITIAL_COUNT":
                digits = "".join(ch for ch in val if ch.isdigit())
                val = digits if digits else "10"
            cleaned[key] = val
        return cleaned

    # ------------------------------------------------------------------ prompts
    @staticmethod
    def _shared_rules(context: dict[str, str], outline: str) -> str:
        brand = context.get("brand")
        return (
            f"Page outline (top to bottom, with the anchor each section can be linked by):\n{outline}\n"
            + (
                f"Brand name already chosen for this page: \"{brand}\" - reuse it exactly.\n"
                if brand
                else "If the user gave a brand, company, or person name, use it; if none was given, use a short neutral functional title (e.g. 'Account Portal', 'Workspace') instead of inventing a fictional brand name.\n"
            )
            + f"Current year: {datetime.date.today().year}.\n"
            "General rules:\n"
            "- Write real copy for the user's own subject. Reuse names, titles, numbers and wording the user gave, spelled exactly.\n"
            "- Plain single-line text only: no HTML, markdown, quotes around values, or placeholders.\n"
            "- NEVER output slot names, component ids, UI terms such as 'Sidebar' or 'Button', or notes like '(truncated)'.\n"
            "- Navigation and sidebar links (NAV_*, GROUP_*_ITEM_*) must be short section or topic nouns, never action verbs like 'Add', 'Edit', 'Delete', or 'Filter'.\n"
            "- Fill every slot unless its guide allows an empty string."
        )

    def _standard_prompt(self, meta: dict[str, Any], slots: list[str], context, outline) -> str:
        return (
            f"You write the text content for one UI component of a generated web page.\n"
            f"Component: {meta['description']}\n\n"
            f"Slots to fill (JSON keys) and what each one needs:\n{self._slot_guide(meta, slots)}\n\n"
            f"{self._shared_rules(context, outline)}\n"
            + (
                "- INITIAL_COUNT is digits only, using the number the user gave if any.\n"
                if "INITIAL_COUNT" in slots
                else ""
            )
        )

    # ------------------------------------------------------------------ main entry
    def _call(self, prompt: str, user_prompt: str, schema: dict[str, Any], max_tokens: int):
        return self.client.chat_json(
            system_prompt=prompt, user_prompt=user_prompt, schema=schema, max_tokens=max_tokens
        )

    def _fill_standard(
        self, meta: dict[str, Any], user_prompt: str, context: dict[str, str], outline: str
    ) -> tuple[dict[str, str], float, int]:
        slots = meta.get("slots", [])
        schema = self._build_standard_schema(slots)
        prompt = self._standard_prompt(meta, slots, context, outline)
        budget = 120 + 55 * len(slots)

        data, dt, tokens = self._call(prompt, user_prompt, schema, budget)
        filled = self._clean_slot_dict(data["slots"])

        broken = [
            s for s in slots
            if self._looks_broken(filled.get(s, ""), meta, s, self.is_optional(meta, s))
        ]
        if broken:
            repair = (
                prompt
                + f"\nYour previous answer had unusable values for: {', '.join(broken)}. "
                "Give each of those a real, specific text value (and use section or topic nouns—never action verbs like Add, Edit, or Delete—for navigation links); all other slots must stay sensible."
            )
            data, dt2, tokens2 = self._call(repair, user_prompt, schema, budget)
            dt, tokens = dt + dt2, tokens + tokens2
            retry = self._clean_slot_dict(data["slots"])
            for s in broken:
                if not self._looks_broken(retry.get(s, ""), meta, s, self.is_optional(meta, s)):
                    filled[s] = retry[s]
                elif self.is_optional(meta, s):
                    filled[s] = ""
                else:
                    raise RuntimeError(
                        f"Model returned unusable text for required slot {meta['id']}.{s}"
                    )
        return filled, dt, tokens

    def fill_sections(
        self, planned_ids: list[str], user_prompt: str
    ) -> tuple[list[dict[str, Any]], float, int]:
        total_elapsed = 0.0
        total_tokens = 0
        sections: list[dict[str, Any]] = []
        context: dict[str, str] = {}

        # anchors are assigned to body sections in order; the outline lets nav slots match them
        anchors: dict[str, str] = {}
        outline_lines = []
        body_index = 0
        for cid in planned_ids:
            meta = self.catalog_map.get(cid)
            if meta and meta.get("role", "body") == "body":
                body_index += 1
                anchors[cid] = f"section-{body_index}"
                outline_lines.append(f"  #{anchors[cid]}: {meta['description'].split('. ')[0].rstrip('.')}")
        outline = "\n".join(outline_lines) or "  (single section)"

        for cid in planned_ids:
            meta = self.catalog_map.get(cid)
            if not meta:
                print(f"[Warning] Unknown component '{cid}' skipped")
                continue
            anchor = anchors.get(cid, "")

            filled_slots: dict[str, str] = {}
            if meta.get("slots"):
                filled_slots, dt, tokens = self._fill_standard(meta, user_prompt, context, outline)
                total_elapsed += dt
                total_tokens += tokens
                print(f"[Step 3 - {cid}] ({dt:.2f}s) -> {ascii(filled_slots)}")
                if "BRAND_NAME" in filled_slots and filled_slots["BRAND_NAME"] and "brand" not in context:
                    context["brand"] = filled_slots["BRAND_NAME"]

            sections.append({"id": cid, "anchor": anchor, "slots": filled_slots})

        return sections, total_elapsed, total_tokens