import json
import sys
import traceback
from pathlib import Path

from pipeline import QwenPageGenerator


def build_user_prompt(entry: dict) -> str:
    parts = [entry.get("html", ""), entry.get("style", ""), entry.get("js", "")]
    return "\n\n".join(part.strip() for part in parts if part and part.strip())


def main(prompt_file: str = "prompt.json", model: str = "qwen3:4b") -> int:
    prompts = json.loads(Path(prompt_file).read_text(encoding="utf-8"))
    generator = QwenPageGenerator(model=model, temperature=0.2)
    failures = 0

    for entry in prompts:
        web_name = entry["website_name"]
        user_prompt = build_user_prompt(entry)
        print(f"\n[User Prompt] {web_name} -> {user_prompt[:200]!r}...")

        try:
            _, stats = generator.generate_page(
                user_prompt=user_prompt,
                title=web_name,
                website_name=web_name,
                open_browser=True,
            )
        except Exception:  # one bad prompt must not abort the batch
            failures += 1
            traceback.print_exc()
            continue

        if stats["status"] == "ok":
            print(
                f"Built {stats['output_dir']} in {stats['elapsed_sec']}s "
                f"({stats['output_tokens']} tokens)"
            )
        else:
            print(f"Not built ({stats['status']}): {stats.get('reason')}")

    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))