"""
End-to-end: prompts -> retrieval -> SLM gate/plan/slots -> assembled HTML -> headless Chromium checks.

  python tests/run_e2e.py                      # tests/e2e_prompts.json
  python tests/run_e2e.py --repo-prompts       # also prompt.json entries (no expectation of outcome)
  python tests/run_e2e.py --verify-only        # re-check previously generated output/e2e/*.html
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from browser_checks import check_page  # noqa: E402

OUT = ROOT / "output" / "e2e"


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def load_cases(repo_prompts: bool) -> list[dict]:
    cases = json.loads((ROOT / "tests" / "e2e_prompts.json").read_text(encoding="utf-8"))
    if repo_prompts:
        for entry in json.loads((ROOT / "prompt.json").read_text(encoding="utf-8")):
            text = "\n\n".join(p.strip() for p in (entry["html"], entry["style"], entry["js"]) if p.strip())
            cases.append({"name": "repo-" + slug(entry["website_name"]), "expect": "any", "must_include": [], "prompt": text})
    return cases


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo-prompts", action="store_true")
    ap.add_argument("--verify-only", action="store_true")
    ap.add_argument("--model", default="qwen3:4b")
    ap.add_argument("--only", nargs="*")
    args = ap.parse_args()

    cases = [c for c in load_cases(args.repo_prompts) if not args.only or c["name"] in args.only]
    OUT.mkdir(parents=True, exist_ok=True)
    generator = None
    if not args.verify_only:
        from pipeline import QwenPageGenerator
        generator = QwenPageGenerator(model=args.model, temperature=0.2)

    summary = []
    for case in cases:
        path = OUT / f"{case['name']}.html"
        stats_path = OUT / f"{case['name']}.json"
        print(f"\n######## {case['name']} (expect={case['expect']})")
        problems: list[str] = []
        if generator:
            t0 = time.time()
            try:
                _, stats = generator.generate_page(case["prompt"], title=case["name"].replace("-", " ").title(), output_path=path)
            except Exception as err:  # keep the batch going
                stats = {"status": "exception", "reason": repr(err), "planned_ids": []}
                print("EXCEPTION", ascii(repr(err)))
            stats["wall_sec"] = round(time.time() - t0, 1)
            stats_path.write_text(json.dumps(stats, indent=2), encoding="utf-8")
            if not path.exists() or stats["status"] != "ok":
                path.unlink(missing_ok=True) if stats["status"] != "ok" else None
        else:
            stats = json.loads(stats_path.read_text(encoding="utf-8")) if stats_path.exists() else {"status": "ok" if path.exists() else "unknown", "planned_ids": []}

        status = stats["status"]
        if case["expect"] == "build" and status != "ok":
            problems.append(f"expected build, got {status}: {stats.get('reason')}")
        if case["expect"] == "reject" and status == "ok":
            problems.append("expected rejection but a page was built")
        missing = [c for c in case["must_include"] if c not in stats.get("planned_ids", [])]
        if status == "ok" and missing:
            problems.append(f"planner omitted requested components: {missing}")

        checks = (0, 0)
        if status == "ok" and path.exists():
            rep = check_page(path, screenshot_dir=OUT / "shots")
            checks = (len(rep.checks) - len(rep.failed), len(rep.checks))
            problems += [f"browser: {label} {detail}" for label, _, detail in rep.failed]
        summary.append((case["name"], status, stats.get("planned_ids"), checks, problems, stats.get("wall_sec")))

    print("\n================ SUMMARY ================")
    failures = 0
    for name, status, planned, checks, problems, wall in summary:
        mark = "PASS" if not problems else "FAIL"
        failures += bool(problems)
        print(f"{mark} {name:28s} status={status:11s} browser={checks[0]}/{checks[1]} wall={wall}s planned={planned}")
        for p in problems:
            print(f"       - {ascii(p)}")
    print(f"\n{len(summary) - failures}/{len(summary)} cases passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
