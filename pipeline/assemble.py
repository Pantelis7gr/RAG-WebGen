import html
import json
import re
from pathlib import Path
from typing import Any

DEFAULT_WAVE_SVG = (
    '<svg class="h-8" viewBox="0 0 28 24" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
    '<path d="M0.41 10.3847C1.14777 7.4194 2.85643 4.7861 5.2639 2.90424C7.6714 1.02234 10.6393 0 13.695 0C16.7507 0 19.7186 1.02234 22.1261 2.90424C24.5336 4.7861 26.2422 7.4194 26.98 10.3847H25.78C23.7557 10.3549 21.7729 10.9599 20.11 12.1147C20.014 12.1842 19.9138 12.2477 19.81 12.3047H19.67C19.5662 12.2477 19.466 12.1842 19.37 12.1147C17.6924 10.9866 15.7166 10.3841 13.695 10.3841C11.6734 10.3841 9.6976 10.9866 8.02 12.1147C7.924 12.1842 7.8238 12.2477 7.72 12.3047H7.58C7.4762 12.2477 7.376 12.1842 7.28 12.1147C5.6171 10.9599 3.6343 10.3549 1.61 10.3847H0.41ZM23.62 16.6547C24.236 16.175 24.9995 15.924 25.78 15.9447H27.39V12.7347H25.78C24.4052 12.7181 23.0619 13.146 21.95 13.9547C21.3243 14.416 20.5674 14.6649 19.79 14.6649C19.0126 14.6649 18.2557 14.416 17.63 13.9547C16.4899 13.1611 15.1341 12.7356 13.745 12.7356C12.3559 12.7356 11.0001 13.1611 9.86 13.9547C9.2343 14.416 8.4774 14.6649 7.7 14.6649C6.9226 14.6649 6.1657 14.416 5.54 13.9547C4.4144 13.1356 3.0518 12.7072 1.66 12.7347H0V15.9447H1.61C2.39051 15.924 3.154 16.175 3.77 16.6547C4.908 17.4489 6.2623 17.8747 7.65 17.8747C9.0377 17.8747 10.392 17.4489 11.53 16.6547C12.1468 16.1765 12.9097 15.9257 13.69 15.9447C14.4708 15.9223 15.2348 16.1735 15.85 16.6547C16.9901 17.4484 18.3459 17.8738 19.735 17.8738C21.1241 17.8738 22.4799 17.4484 23.62 16.6547ZM23.62 22.3947C24.236 21.915 24.9995 21.664 25.78 21.6847H27.39V18.4747H25.78C24.4052 18.4581 23.0619 18.886 21.95 19.6947C21.3243 20.156 20.5674 20.4049 19.79 20.4049C19.0126 20.4049 18.2557 20.156 17.63 19.6947C16.4899 18.9011 15.1341 18.4757 13.745 18.4757C12.3559 18.4757 11.0001 18.9011 9.86 19.6947C9.2343 20.156 8.4774 20.4049 7.7 20.4049C6.9226 20.4049 6.1657 20.156 5.54 19.6947C4.4144 18.8757 3.0518 18.4472 1.66 18.4747H0V21.6847H1.61C2.39051 21.664 3.154 21.915 3.77 22.3947C4.908 23.1889 6.2623 23.6147 7.65 23.6147C9.0377 23.6147 10.392 23.1889 11.53 22.3947C12.1468 21.9165 12.9097 21.6657 13.69 21.6847C14.4708 21.6623 15.2348 21.9135 15.85 22.3947C16.9901 23.1884 18.3459 23.6138 19.735 23.6138C21.1241 23.6138 22.4799 23.1884 23.62 22.3947Z" fill="currentColor"/></svg>'
)

TREND_UP_SVG = (
    '<svg aria-hidden="true" xmlns="http://www.w3.org/2000/svg" class="size-4" fill="none" '
    'viewBox="0 0 24 24" stroke="currentColor">'
    '<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13 7h8m0 0v8m0-8l-8 8-4-4-6 6"/></svg>'
)

TREND_DOWN_SVG = (
    '<svg aria-hidden="true" xmlns="http://www.w3.org/2000/svg" class="size-4" fill="none" '
    'viewBox="0 0 24 24" stroke="currentColor">'
    '<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13 17h8m0 0V9m0 8l-8-8-4 4-6-6"/></svg>'
)

EMPTY_SLOT_MARK = "\x00EMPTY\x00"

GRID_COL_CLASSES = {
    2: "md:grid-cols-2",
    3: "md:grid-cols-2 lg:grid-cols-3",
    4: "md:grid-cols-2 lg:grid-cols-4",
}

FALLBACK_CARD_IMAGE = "https://images.unsplash.com/photo-1557804506-669a67965ba0?auto=format&fit=crop&w=800&q=80"
FALLBACK_AVATAR_IMAGE = "https://images.unsplash.com/photo-1534528741775-53994a69daeb?auto=format&fit=crop&w=200&q=80"


class PageAssembler:
    def __init__(
        self,
        catalog_path: str | Path | None = None,
        catalog_dir: str | Path | None = None,
        layouts_dir: str | Path | None = None,
    ):
        project_root = Path(__file__).resolve().parent.parent
        self.catalog_dir = Path(catalog_dir) if catalog_dir else project_root / "catalog"
        self.components_dir = self.catalog_dir / "components"
        self.interactive_dir = self.catalog_dir / "interactive"
        self.repeaters_dir = self.catalog_dir / "repeaters"
        self.layouts_dir = (
            Path(layouts_dir) if layouts_dir else project_root / "templates" / "layouts"
        )

        # Load theme configuration
        themes_path = self.catalog_dir / "themes.json"
        if themes_path.exists():
            theme_cfg = json.loads(themes_path.read_text(encoding="utf-8"))
            self.accent_families: tuple[str, ...] = tuple(
                theme_cfg.get("accent_families", ["indigo", "teal", "blue", "rose"])
            )
            self.dark_mode_map: dict[str, str] = theme_cfg.get("dark_mode_map", {})
        else:
            self.accent_families = ("indigo", "teal", "blue", "rose")
            self.dark_mode_map = {}

        # Load optional icons.json and media.json
        icons_path = self.catalog_dir / "icons.json"
        self.icons: dict[str, str] = (
            json.loads(icons_path.read_text(encoding="utf-8")) if icons_path.exists() else {}
        )
        self.icons.setdefault("default", DEFAULT_WAVE_SVG)

        media_path = self.catalog_dir / "media.json"
        self.media: list[dict[str, Any]] = (
            json.loads(media_path.read_text(encoding="utf-8")) if media_path.exists() else []
        )

        # Load unified catalog.json
        resolved_catalog = Path(catalog_path) if catalog_path else self.catalog_dir / "catalog.json"
        catalog_list = json.loads(resolved_catalog.read_text(encoding="utf-8"))
        self.catalog: dict[str, dict[str, Any]] = {item["id"]: item for item in catalog_list}

    @staticmethod
    def _initials(name: str) -> str:
        words = re.findall(r"[^\W\d_]+", name)
        letters = "".join(word[0] for word in words[:2]).upper()
        return html.escape(letters or "U")

    def unify_accent(self, text: str, accent: str = "indigo") -> str:
        if accent not in self.accent_families:
            return text
        pattern = r"\b(bg|text|border|ring)-(" + "|".join(self.accent_families) + r")-(500|600|700)\b"
        return re.sub(pattern, rf"\1-{accent}-\3", text)

    def apply_dark_mode(self, html_str: str) -> str:
        if not self.dark_mode_map:
            return html_str
        sorted_tokens = sorted(self.dark_mode_map.keys(), key=len, reverse=True)
        pattern = r"(?<![\w-])(" + "|".join(re.escape(t) for t in sorted_tokens) + r")(?![\w-])"
        return re.sub(pattern, lambda m: self.dark_mode_map[m.group(1)], html_str)

    def _resolve_media_url(self, query_text: str, index: int = 0, is_avatar: bool = False) -> str:
        if is_avatar:
            avatars = [m["url"] for m in self.media if "avatar" in m.get("tags", [])]
            return avatars[index % len(avatars)] if avatars else FALLBACK_AVATAR_IMAGE

        words = set(re.findall(r"[a-z]+", query_text.lower()))
        best_matches = [
            m["url"]
            for m in self.media
            if "avatar" not in m.get("tags", []) and words.intersection(m.get("tags", []))
        ]
        if best_matches:
            return best_matches[index % len(best_matches)]
        general = [m["url"] for m in self.media if "avatar" not in m.get("tags", [])]
        return general[index % len(general)] if general else FALLBACK_CARD_IMAGE

    def _build_href_map(self, valid_sections: list[dict[str, Any]]) -> dict[str, str]:
        anchors = [s["anchor"] for s in valid_sections if s.get("anchor")]
        interactive_anchors = [
            s["anchor"]
            for s in valid_sections
            if s.get("anchor") and "js" in self.catalog[s["id"]]
        ]
        primary_target = f"#{interactive_anchors[0]}" if interactive_anchors else (f"#{anchors[0]}" if anchors else "#top")
        has_footer = any(self.catalog[s["id"]].get("role") == "footer" for s in valid_sections)
        # fallback for links with no matching section: the footer if the page has one, else the last section
        fallback = "#footer" if has_footer else (f"#{anchors[-1]}" if anchors else "#top")
        secondary_target = f"#{anchors[1]}" if len(anchors) > 1 else fallback

        hrefs: dict[str, str] = {
            "CTA_PRIMARY_HREF": primary_target,
            "CTA_SECONDARY_HREF": secondary_target,
            "CTA_HREF": primary_target,
        }
        for i in range(1, 7):
            target = f"#{anchors[i - 1]}" if i <= len(anchors) else fallback
            hrefs[f"NAV_{i}_HREF"] = target

        group_links = [
            "GROUP_1_ITEM_1_HREF",
            "GROUP_1_ITEM_2_HREF",
            "GROUP_2_ITEM_1_HREF",
            "GROUP_2_ITEM_2_HREF",
            "GROUP_2_ITEM_3_HREF",
        ]
        for idx, key in enumerate(group_links):
            hrefs[key] = f"#{anchors[idx % len(anchors)]}" if anchors else "#top"

        return hrefs

    def _render_repeater_items(
        self,
        meta: dict[str, Any],
        items: list[dict[str, Any]],
        href_map: dict[str, str],
    ) -> str:
        item_template_name = meta.get("item_template", "")
        item_path = self.repeaters_dir / item_template_name
        if not item_path.exists():
            raise FileNotFoundError(f"Missing repeater template: {item_path}")

        base_item_html = item_path.read_text(encoding="utf-8")
        rendered_items: list[str] = []

        for idx, item_data in enumerate(items):
            chunk = base_item_html
            for key, val in item_data.items():
                chunk = chunk.replace(f"{{{{{key}}}}}", html.escape(str(val), quote=True))

            if "TREND" in item_data:
                is_up = item_data["TREND"] == "up"
                chunk = chunk.replace("{{TREND_COLOR_CLASS}}", "text-green-600" if is_up else "text-red-600")
                chunk = chunk.replace("{{TREND_ICON}}", TREND_UP_SVG if is_up else TREND_DOWN_SVG)
                chunk = chunk.replace("{{TREND_SR_LABEL}}", "Increase: " if is_up else "Decrease: ")

            if "{{IMAGE_URL}}" in chunk:
                query = f"{item_data.get('CATEGORY', '')} {item_data.get('TITLE', '')}"
                chunk = chunk.replace("{{IMAGE_URL}}", self._resolve_media_url(query, index=idx))

            for href_key, href_val in href_map.items():
                chunk = chunk.replace(f"{{{{{href_key}}}}}", href_val)

            rendered_items.append(chunk)

        return "\n".join(rendered_items)

    def render_component(
        self,
        section: dict[str, Any],
        href_map: dict[str, str],
        brand_icon_svg: str,
        dark_mode: bool = False,
        accent: str = "indigo",
        in_dashboard: bool = False,
    ) -> str:
        component_id = section["id"]
        if component_id not in self.catalog:
            raise ValueError(f"Unknown component ID: '{component_id}'")

        meta = self.catalog[component_id]
        base_dir = self.interactive_dir if "js" in meta else self.components_dir
        template_path = base_dir / f"{component_id}.html"
        if not template_path.exists():
            raise FileNotFoundError(f"Missing template file: {template_path}")

        template_source = template_path.read_text(encoding="utf-8")
        rendered = template_source
        slot_values = section.get("slots", {})

        # 1. Repeater items & column class
        if meta.get("type") == "repeater":
            cols = section.get("columns", 3)
            col_class = GRID_COL_CLASSES.get(cols, GRID_COL_CLASSES[3])
            items_html = self._render_repeater_items(meta, section.get("items", []), href_map)
            rendered = rendered.replace("{{GRID_COLS_CLASS}}", col_class)
            rendered = rendered.replace("{{ITEMS_HTML}}", items_html)

        # 2. Text slots. Empty values are marked so that only elements emptied by an unused
        #    slot are pruned later (never elements that are empty by design, e.g. JS message nodes).
        for slot in meta.get("slots", []):
            raw_val = str(slot_values.get(slot, "")).replace("{{", "").replace("}}", "").strip()
            safe_val = html.escape(raw_val, quote=True) if raw_val else EMPTY_SLOT_MARK
            rendered = rendered.replace(f"{{{{{slot}}}}}", safe_val)

        if "{{USER_INITIALS}}" in rendered:
            rendered = rendered.replace(
                "{{USER_INITIALS}}", self._initials(str(slot_values.get("USER_NAME", "")))
            )

        # 3. Deterministic brand icon, media, and hrefs
        rendered = rendered.replace("{{BRAND_ICON}}", brand_icon_svg)
        if "{{IMAGE_URL}}" in rendered:
            rendered = rendered.replace(
                "{{IMAGE_URL}}",
                self._resolve_media_url("", is_avatar=(component_id == "application_side_menu_1")),
            )
        for href_key, href_val in href_map.items():
            rendered = rendered.replace(f"{{{{{href_key}}}}}", href_val)

        # Clean up any leftover placeholders
        rendered = re.sub(r"\{\{[A-Z0-9_]+\}\}", "", rendered)

        # Prune optional empty sidebar group 2
        if "{{GROUP_2_TITLE}}" in template_source and not str(slot_values.get("GROUP_2_TITLE", "")).strip():
            details_blocks = list(
                re.finditer(r"<li>\s*<details\b[^>]*>.*?</details>\s*</li>", rendered, flags=re.DOTALL)
            )
            if len(details_blocks) >= 2:
                last = details_blocks[-1]
                rendered = rendered[: last.start()] + rendered[last.end() :]

        # Prune inline text/link tags emptied by unused optional slots (e.g. NAV_4..NAV_6)
        mark = re.escape(EMPTY_SLOT_MARK)
        rendered = re.sub(rf"<(a|p|h[1-6]|span|strong)\b[^>]*>\s*{mark}\s*</\1>", "", rendered)
        rendered = re.sub(r"<li>\s*</li>", "", rendered)
        rendered = rendered.replace(EMPTY_SLOT_MARK, "")

        if in_dashboard:
            rendered = re.sub(
                r"\b(mx-auto|max-w-(?:lg|xl|2xl|3xl|4xl|5xl|6xl|7xl))\b",
                "",
                rendered,
            )

        rendered = self.unify_accent(rendered, accent=accent)
        if dark_mode:
            rendered = self.apply_dark_mode(rendered)

        return rendered

    def build_page(
        self,
        llm_plan: dict[str, Any],
        title: str = "Generated Page",
        dark_mode: bool = False,
        accent: str = "indigo",
    ) -> str:
        raw_theme = llm_plan.get("theme", {})
        use_dark = bool(raw_theme.get("dark_mode", dark_mode))
        raw_accent = raw_theme.get("accent", accent)
        use_accent = raw_accent if raw_accent in self.accent_families else accent
        icon_key = raw_theme.get("icon", "default")
        brand_icon_svg = self.icons.get(icon_key, self.icons["default"])

        valid_sections = [
            s
            for s in llm_plan.get("sections", [])
            if isinstance(s, dict) and s.get("id") in self.catalog
        ]
        is_dashboard = any(self.catalog[s["id"]].get("role") == "sidebar" for s in valid_sections)
        href_map = self._build_href_map(valid_sections)

        resolved_title = title.strip() or "Generated Page"
        sidebar_html = ""
        main_blocks: list[str] = []
        js_files: list[str] = []

        for section in valid_sections:
            comp_id = section["id"]
            meta = self.catalog[comp_id]

            if "js" in meta and meta["js"] not in js_files:
                js_files.append(meta["js"])

            block = self.render_component(
                section,
                href_map=href_map,
                brand_icon_svg=brand_icon_svg,
                dark_mode=use_dark,
                accent=use_accent,
                in_dashboard=is_dashboard,
            )

            anchor = html.escape(section.get("anchor", ""), quote=True)
            anchor_attr = f' id="{anchor}"' if anchor else ""
            if meta.get("role") == "sidebar":
                sidebar_html = block
            elif is_dashboard:
                main_blocks.append(f'<div{anchor_attr} class="scroll-mt-6 lg:col-span-12">\n{block}\n</div>')
            elif anchor:
                main_blocks.append(f'<div{anchor_attr}>\n{block}\n</div>')
            else:
                main_blocks.append(block)

        # Load deterministic JS runtimes from catalog/interactive/
        script_parts: list[str] = []
        for js_name in js_files:
            js_path = self.interactive_dir / js_name
            if js_path.exists():
                themed_js = self.unify_accent(js_path.read_text(encoding="utf-8"), accent=use_accent)
                script_parts.append(f"  <script>\n{themed_js}\n  </script>")
                print(f"[Step 3 - JS Runtime] Loaded '{js_name}'")
            else:
                print(f"[Warning] Missing JS runtime: {js_path}")

        scripts_block = "\n".join(script_parts)
        html_class = "dark scroll-smooth" if use_dark else "scroll-smooth"

        if is_dashboard and sidebar_html:
            shell = (self.layouts_dir / "base_dashboard.html").read_text(encoding="utf-8")
            replacements = {
                "{{HTML_CLASS}}": html_class,
                "{{PAGE_TITLE}}": html.escape(resolved_title),
                "{{CANVAS_BG}}": "bg-gray-950 text-white" if use_dark else "bg-gray-50 text-gray-900",
                "{{TOPBAR_BG}}": "border-gray-800 bg-gray-900" if use_dark else "border-gray-200 bg-white",
                "{{SUBTEXT_CLASS}}": "text-gray-400" if use_dark else "text-gray-500",
                "{{ACCENT}}": use_accent,
                "{{SIDEBAR_HTML}}": sidebar_html,
                "{{MAIN_CONTENT}}": "\n".join(main_blocks),
                "{{SCRIPTS_BLOCK}}": scripts_block,
            }
        else:
            shell = (self.layouts_dir / "base_landing.html").read_text(encoding="utf-8")
            replacements = {
                "{{HTML_CLASS}}": html_class,
                "{{PAGE_TITLE}}": html.escape(resolved_title),
                "{{BODY_BG}}": "bg-gray-950 text-white" if use_dark else "bg-white text-gray-900",
                "{{MAIN_CONTENT}}": "\n".join(main_blocks),
                "{{SCRIPTS_BLOCK}}": scripts_block,
            }

        for placeholder, value in replacements.items():
            shell = shell.replace(placeholder, value)

        return shell