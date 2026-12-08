"""
Headless-Chromium verification of generated pages.

Generic checks run on every page (console/page errors, unresolved placeholders, link
targets, horizontal overflow, Tailwind actually applied). Widget checks run only when
the widget's DOM is present, and drive it the way a visitor would.
"""
import re
from pathlib import Path
from typing import Callable

from playwright.sync_api import Page, sync_playwright

DESKTOP = {"width": 1280, "height": 800}
MOBILE = {"width": 390, "height": 844}


class Report:
    def __init__(self, name: str):
        self.name = name
        self.checks: list[tuple[str, bool, str]] = []

    def ok(self, label: str, condition: bool, detail: str = "") -> bool:
        self.checks.append((label, bool(condition), detail))
        return bool(condition)

    @property
    def failed(self) -> list[tuple[str, bool, str]]:
        return [c for c in self.checks if not c[1]]


def _count(page: Page, selector: str) -> int:
    return page.locator(selector).count()


# ---------------------------------------------------------------- widget checks
def check_task_manager(page: Page, r: Report) -> None:
    page.evaluate("localStorage.clear()")
    page.reload()
    page.wait_for_load_state("networkidle")
    base_total = int(page.inner_text("#total-count"))
    r.ok("task: seed tasks rendered", base_total >= 1 and page.locator("#task-list .task-card").count() == base_total, f"total={base_total}")
    r.ok("task: category filter populated", page.locator("#category-filter option").count() >= 3)

    # add through the modal; empty title is rejected first
    page.click("#add-task-btn")
    r.ok("task: modal opens", page.is_visible("#task-modal"))
    page.click("#save-task-btn")
    r.ok("task: empty title rejected", page.is_visible("#form-error") and page.is_visible("#task-modal"))
    page.fill("#task-title", "Quarterly <b>audit</b> prep")
    page.select_option("#task-priority", "High")
    page.fill("#task-due-date", "2030-01-15")
    cats = page.locator("#task-category option").all_inner_texts()
    page.select_option("#task-category", cats[-1])
    page.click("#save-task-btn")
    r.ok("task: modal closes after save", not page.is_visible("#task-modal"))
    r.ok("task: new task appended", int(page.inner_text("#total-count")) == base_total + 1)
    r.ok("task: title is escaped (no injected <b>)", page.locator("#task-list b").count() == 0)

    card = page.locator("#task-list .task-card", has_text="Quarterly")
    # complete it -> progress updates
    done_before = int(page.inner_text("#completed-count"))
    card.locator("[data-action=toggle]").click()
    r.ok("task: completing updates counter", int(page.inner_text("#completed-count")) == done_before + 1)
    pct = page.inner_text("#progress-percent")
    width = page.eval_on_selector("#progress-bar", "e => e.style.width")
    r.ok("task: progress bar matches percent", pct.strip() == width.strip(), f"{pct} vs {width}")

    # status filters
    page.click("#filter-completed")
    shown = page.locator("#task-list .task-card").count()
    r.ok("task: completed filter", shown == int(page.inner_text("#completed-count")), f"shown={shown}")
    page.click("#filter-active")
    active_cards = page.locator("#task-list .task-card").all()
    r.ok("task: active filter excludes completed",
         all(c.get_attribute("data-completed") == "false" for c in active_cards) and len(active_cards) > 0)
    page.click("#filter-all")

    # search
    page.fill("#search-input", "quarterly")
    r.ok("task: search narrows results", page.locator("#task-list .task-card").count() == 1)
    page.fill("#search-input", "zzzz-no-match")
    r.ok("task: empty state shown", page.is_visible("#empty-state"))
    page.fill("#search-input", "")

    # category filter
    page.select_option("#category-filter", cats[-1])
    r.ok("task: category filter", page.locator("#task-list .task-card", has_text="Quarterly").count() == 1)
    page.select_option("#category-filter", "all")

    # edit
    page.locator("#task-list .task-card", has_text="Quarterly").locator("[data-action=edit]").click()
    r.ok("task: edit prefills form", "Quarterly" in page.input_value("#task-title"))
    page.fill("#task-title", "Renamed task")
    page.click("#save-task-btn")
    r.ok("task: edit saved without duplicate", page.locator("#task-list .task-card", has_text="Renamed task").count() == 1
         and int(page.inner_text("#total-count")) == base_total + 1)

    # modal dismissal paths
    page.click("#add-task-btn")
    page.keyboard.press("Escape")
    r.ok("task: Escape closes modal", not page.is_visible("#task-modal"))

    # persistence
    page.reload()
    page.wait_for_load_state("networkidle")
    r.ok("task: persisted across reload", page.locator("#task-list .task-card", has_text="Renamed task").count() == 1)

    # delete everything -> empty board stays empty after reload (no re-seed)
    while page.locator("#task-list .task-card").count():
        page.locator("#task-list [data-action=delete]").first.click()
    r.ok("task: delete removes tasks", int(page.inner_text("#total-count")) == 0 and page.inner_text("#progress-percent") == "0%")
    page.reload()
    page.wait_for_load_state("networkidle")
    r.ok("task: deleted board not re-seeded", int(page.inner_text("#total-count")) == 0)


def check_login(page: Page, r: Report) -> None:
    page.click("#login-submit-btn")
    r.ok("login: empty submit shows error", "valid email" in page.inner_text("#login-msg").lower())
    page.fill("#login-email", "reader@")
    page.fill("#login-password", "secret123")
    page.click("#login-submit-btn")
    r.ok("login: malformed email rejected", "valid email" in page.inner_text("#login-msg").lower())
    page.fill("#login-email", "user@example.com")
    page.fill("#login-password", "123")
    page.click("#login-submit-btn")
    r.ok("login: short password rejected", "6" in page.inner_text("#login-msg"))
    page.fill("#login-password", "secret123")
    page.click("#login-submit-btn")
    r.ok("login: success message", "signed in" in page.inner_text("#login-msg").lower())
    r.ok("login: fields cleared", page.input_value("#login-email") == "")
    r.ok("login: page did not reload/navigate", "?" not in page.url)


def check_stock(page: Page, r: Report) -> None:
    start = int(page.inner_text("#stock-count"))
    page.click("#stock-order-btn")
    r.ok("stock: decrements by one", int(page.inner_text("#stock-count")) == start - 1)
    r.ok("stock: status message shown", page.inner_text("#stock-msg").strip() != "")
    for _ in range(start):
        if page.is_enabled("#stock-order-btn"):
            page.click("#stock-order-btn")
    r.ok("stock: reaches zero and disables button", page.inner_text("#stock-count") == "0" and page.is_disabled("#stock-order-btn"))


def check_newsletter(page: Page, r: Report) -> None:
    page.fill("#newsletter-email", "not-an-email")
    page.press("#newsletter-email", "Enter")
    r.ok("newsletter: invalid email rejected", "valid" in page.inner_text("#newsletter-msg").lower())
    page.fill("#newsletter-email", "reader@example.com")
    page.press("#newsletter-email", "Enter")
    r.ok("newsletter: success message", "reader@example.com" in page.inner_text("#newsletter-msg"))


def check_accordions(page: Page, r: Report) -> None:
    summary = page.locator('[id^="section-"] details > summary').first
    details = page.locator('[id^="section-"] details').first
    before = details.evaluate("e => e.open")
    summary.click()
    r.ok("accordion: toggles open", details.evaluate("e => e.open") != before)


WIDGETS: list[tuple[str, Callable[[Page, Report], None]]] = [
    ("#task-widget", check_task_manager),
    ("#login-form", check_login),
    ("#stock-order-btn", check_stock),
    ("#newsletter-form", check_newsletter),
]


# ---------------------------------------------------------------- generic checks
def check_generic(page: Page, r: Report, errors: list[str], dark_expected: bool | None) -> None:
    r.ok("no console/page errors", not errors, "; ".join(errors[:3]))

    html = page.content()
    leftovers = re.findall(r"\{\{[A-Za-z0-9_]+\}\}", html)
    r.ok("no unreplaced {{PLACEHOLDER}}", not leftovers, str(leftovers[:3]))
    r.ok("no leaked EMPTY marker", "\x00" not in html and "EMPTY" not in page.inner_text("body"))

    # Tailwind (CDN) must actually have processed the page
    pad = page.evaluate(
        "() => { const e = document.querySelector('[class~=\"rounded-lg\"]'); return e ? getComputedStyle(e).borderTopLeftRadius : 'none'; }"
    )
    r.ok("tailwind CDN applied (rounded-lg -> 8px)", pad == "8px", pad)
    if dark_expected is not None:
        is_dark = page.evaluate("document.documentElement.classList.contains('dark')")
        r.ok("dark class matches theme", is_dark == dark_expected)

    # every in-page link must point at an existing element
    broken = page.evaluate(
        """() => [...document.querySelectorAll('a[href^="#"]')]
            .map(a => a.getAttribute('href'))
            .filter(h => h.length > 1 && !document.getElementById(h.slice(1)))"""
    )
    r.ok("all #anchors resolve", not broken, str(sorted(set(broken))[:5]))

    empty_links = page.evaluate(
        "() => [...document.querySelectorAll('a')].filter(a => !a.textContent.trim() && !a.querySelector('svg,img')).length"
    )
    r.ok("no empty links", empty_links == 0, str(empty_links))

    visible_text = page.inner_text("body").strip()
    r.ok("page has visible content", len(visible_text) > 80, f"{len(visible_text)} chars")
    r.ok("no leaked identifiers in text",
         not re.search(r"\b[a-z]+_[a-z0-9_]+_\d\b|\b[A-Z]{3,}_[A-Z0-9_]+\b", visible_text),
         str(re.findall(r"\b[a-z]+_[a-z0-9_]+_\d\b|\b[A-Z]{3,}_[A-Z0-9_]+\b", visible_text)[:3]))


def overflow(page: Page) -> int:
    return page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")


def check_page(
    html_path: Path, expect_dark: bool | None = None, screenshot_dir: Path | None = None
) -> Report:
    r = Report(html_path.stem)
    url = html_path.resolve().as_uri()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        context = browser.new_context(viewport=DESKTOP)
        page = context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
        page.goto(url, wait_until="networkidle")
        page.wait_for_timeout(300)

        check_generic(page, r, errors, expect_dark)
        r.ok("desktop: no horizontal overflow", overflow(page) <= 1, f"{overflow(page)}px")
        if screenshot_dir:
            screenshot_dir.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(screenshot_dir / f"{html_path.stem}_desktop.png"), full_page=True)

        # accordions
        if _count(page, '[id^="section-"] details > summary'):
            check_accordions(page, r)

        # widgets (interactive)
        for selector, fn in WIDGETS:
            if _count(page, selector):
                fn(page, r)
        r.ok("no console/page errors after interaction", not errors, "; ".join(errors[:3]))

        # mobile layout and navigation toggles
        page.set_viewport_size(MOBILE)
        page.goto(url, wait_until="networkidle")
        page.wait_for_timeout(200)
        r.ok("mobile: no horizontal overflow", overflow(page) <= 1, f"{overflow(page)}px")
        if _count(page, "#mobile-menu-btn"):
            r.ok("mobile: hamburger visible", page.is_visible("#mobile-menu-btn"))
            r.ok("mobile: menu starts closed", not page.is_visible("#mobile-menu"))
            page.click("#mobile-menu-btn")
            r.ok("mobile: hamburger opens menu", page.is_visible("#mobile-menu"))
            page.click("#mobile-menu-btn")
            r.ok("mobile: hamburger closes menu", not page.is_visible("#mobile-menu"))
        if _count(page, "#mobile-side-nav"):
            r.ok("mobile: sidebar nav hidden initially", not page.is_visible("#mobile-side-nav"))
            page.click("button[aria-label='Toggle navigation']")
            r.ok("mobile: sidebar toggle opens nav", page.is_visible("#mobile-side-nav"))
        if screenshot_dir:
            page.screenshot(path=str(screenshot_dir / f"{html_path.stem}_mobile.png"), full_page=True)
        r.ok("no console/page errors on mobile", not errors, "; ".join(errors[:3]))

        browser.close()
    return r


if __name__ == "__main__":
    import sys

    paths = [Path(p) for p in sys.argv[1:]]
    exit_code = 0
    for path in paths:
        report = check_page(path)
        print(f"\n== {report.name}: {len(report.checks) - len(report.failed)}/{len(report.checks)} passed")
        for label, passed, detail in report.checks:
            if not passed:
                print(f"   FAIL {label} {detail}")
                exit_code = 1
    sys.exit(exit_code)
