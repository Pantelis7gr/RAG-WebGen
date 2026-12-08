import json
import time
from typing import Any

import ollama


class OllamaJsonClient:
    """Handles schema-constrained JSON calls to Ollama and sanitizes outputs."""

    def __init__(self, model: str = "qwen3:4b", temperature: float = 0.2):
        self.model = model
        self.temperature = temperature

    @staticmethod
    def strip_code_fences(raw_text: str) -> str:
        lines = raw_text.strip().splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        return "\n".join(lines).strip()

    @staticmethod
    def clean_text(text: str) -> str:
        """Removes accidental HTML tags and Markdown bold/italic asterisks."""
        while "<" in text and ">" in text:
            start = text.find("<")
            end = text.find(">", start)
            if end == -1:
                break
            text = text[:start] + text[end + 1 :]
        return text.replace("**", "").strip("* \n\r\t")

    def chat_json(
        self, system_prompt: str, user_prompt: str, schema: dict[str, Any]
    ) -> tuple[dict[str, Any], float, int]:
        total_elapsed = 0.0
        total_tokens = 0
        last_error: Exception | None = None

        for attempt in range(2):
            start_time = time.time()
            response = ollama.chat(
                model=self.model,
                format=schema,
                think=False,
                options={
                    "temperature": self.temperature if attempt == 0 else 0.0,
                    "num_ctx": 4096,
                    "num_predict": 800,
                    "repeat_penalty": 1.15,
                },
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
            total_elapsed += time.time() - start_time
            total_tokens += response.get("eval_count", 0)
            cleaned = self.strip_code_fences(response["message"]["content"])

            try:
                return json.loads(cleaned, strict=False), total_elapsed, total_tokens
            except json.JSONDecodeError as err:
                last_error = err
                print(f"[Warning] JSON parse failed on attempt {attempt + 1}, retrying...")

        raise last_error  # type: ignore[misc]