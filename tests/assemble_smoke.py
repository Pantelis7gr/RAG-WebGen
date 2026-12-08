"""
LLM-free smoke test: assembles hand-written plans covering every catalog component and
verifies the resulting pages in headless Chromium. Isolates template/JS/assembler bugs
from model variance.   Run:  python tests/assemble_smoke.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from browser_checks import check_page  # noqa: E402
from pipeline.assemble import PageAssembler  # noqa: E402

OUT = ROOT / "output" / "smoke"


def header(brand="Acme"):
    return {"id": "marketing_headers_1", "anchor": "", "slots": {
        "BRAND_NAME": brand, "NAV_1": "Features", "NAV_2": "Pricing", "NAV_3": "Join", "NAV_4": "", "NAV_5": "", "NAV_6": "",
        "CTA_PRIMARY": "Get started", "CTA_SECONDARY": "Learn more"}}


def footer(brand="Acme"):
    return {"id": "marketing_footers_1", "anchor": "", "slots": {"BRAND_NAME": brand, "COPYRIGHT_TEXT": f"© 2026 {brand}. All rights reserved."}}


def sidebar():
    return {"id": "application_side_menu_1", "anchor": "", "slots": {
        "BRAND_NAME": "OpsHub", "NAV_1": "Overview", "GROUP_1_TITLE": "Reports", "GROUP_1_ITEM_1": "Weekly", "GROUP_1_ITEM_2": "Monthly",
        "NAV_2": "Tasks", "NAV_3": "", "GROUP_2_TITLE": "", "GROUP_2_ITEM_1": "", "GROUP_2_ITEM_2": "", "GROUP_2_ITEM_3": "",
        "USER_NAME": "Dana Whitfield", "USER_EMAIL": "dana@opshub.example"}}


PLANS = {
    "landing_full": ({"dark_mode": False, "accent": "teal", "icon": "default"}, [
        header(),
        {"id": "marketing_banners_1", "anchor": "section-1", "slots": {
            "HEADLINE_START": "Build faster with", "HEADLINE_HIGHLIGHT": "Acme", "HEADLINE_END": "today", "SUBHEADING": "A short value proposition.",
            "CTA_PRIMARY": "Start", "CTA_SECONDARY": "Docs"}},
        {"id": "marketing_feature_grids_1", "anchor": "section-2", "slots": {
            "SECTION_TITLE": "Why Acme", "SECTION_SUBTITLE": "Three reasons.", "FEATURE_1_TITLE": "Fast", "FEATURE_1_DESC": "Very fast.",
            "FEATURE_2_TITLE": "Safe", "FEATURE_2_DESC": "Very safe.", "FEATURE_3_TITLE": "Simple", "FEATURE_3_DESC": "Very simple."}},
        {"id": "widget_stock_order", "anchor": "section-3", "slots": {"COUNTER_LABEL": "Units in stock:", "INITIAL_COUNT": "4", "BTN_TEXT": "Order unit"}},
        {"id": "widget_login_form", "anchor": "section-4", "slots": {"FORM_TITLE": "Sign in", "BTN_TEXT": "Log in"}},
        {"id": "application_accordions_1", "anchor": "section-5", "slots": {
            "Q1": "Is it free?", "A1": "Yes.", "Q2": "Can I cancel?", "A2": "Anytime.", "Q3": "Where are you?", "A3": "Remote."}},
        {"id": "marketing_newsletter_signup_1", "anchor": "section-6", "slots": {
            "HEADING": "Join the waitlist", "SUBHEADING": "Be first.", "INPUT_PLACEHOLDER": "you@example.com", "CTA_TEXT": "Join"}},
        footer(),
    ]),
    "landing_full_dark_rose": ({"dark_mode": True, "accent": "rose", "icon": "default"}, None),  # same sections, dark
    "dashboard_tasks": ({"dark_mode": False, "accent": "indigo", "icon": "default"}, [
        sidebar(),
        {"id": "application_stats_1", "anchor": "section-1", "slots": {}, "columns": 4, "items": [
            {"LABEL": "Open tasks", "VALUE": "42", "CHANGE": "12.5%", "PERIOD": "vs last week", "TREND": "up"},
            {"LABEL": "Overdue", "VALUE": "3", "CHANGE": "1.2%", "PERIOD": "vs last week", "TREND": "down"},
            {"LABEL": "Done", "VALUE": "128", "CHANGE": "8%", "PERIOD": "vs last week", "TREND": "up"},
            {"LABEL": "Velocity", "VALUE": "31", "CHANGE": "4%", "PERIOD": "vs last week", "TREND": "up"}]},
        {"id": "widget_task_manager", "anchor": "section-2", "slots": {
            "BOARD_TITLE": "Team Tasks", "ADD_BTN_TEXT": "Add Task", "CATEGORY_LIST": "Design, Engineering, Ops",
            "SEED_TASK_1": "Draft sprint plan", "SEED_TASK_2": "Review pull requests", "SEED_TASK_3": "Ship release notes"}},
        {"id": "application_tables_1", "anchor": "section-3", "slots": {
            **{f"COL_{c}_HEADER": f"Col {c}" for c in range(1, 5)},
            **{f"ROW_{r}_COL_{c}": f"r{r}c{c}" for r in range(1, 6) for c in range(1, 5)}}},
    ]),
    "dashboard_tasks_dark": ({"dark_mode": True, "accent": "blue", "icon": "default"}, None),
}
PLANS["landing_full_dark_rose"] = (PLANS["landing_full_dark_rose"][0], PLANS["landing_full"][1])
PLANS["dashboard_tasks_dark"] = (PLANS["dashboard_tasks_dark"][0], PLANS["dashboard_tasks"][1])


def main() -> int:
    assembler = PageAssembler()
    OUT.mkdir(parents=True, exist_ok=True)
    exit_code = 0
    for name, (theme, sections) in PLANS.items():
        html = assembler.build_page({"theme": theme, "sections": sections}, title=name.replace("_", " ").title())
        path = OUT / f"{name}.html"
        path.write_text(html, encoding="utf-8")
        report = check_page(path, expect_dark=theme["dark_mode"], screenshot_dir=OUT / "shots")
        failed = report.failed
        print(f"{name}: {len(report.checks) - len(failed)}/{len(report.checks)} passed")
        for label, _, detail in failed:
            print(f"   FAIL {label} {detail}")
            exit_code = 1
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
