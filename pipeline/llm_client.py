import json
import re
import time
from typing import Any

import jsonschema
import ollama

TAG_PATTERN = re.compile(r"</?[A-Za-z][^<>]*>")


class OllamaJsonClient:
    """Handles schema-constrained JSON calls to Ollama and sanitizes outputs."""

    def __init__(
        self,
        model: str = "qwen3:4b",
        temperature: float = 0.2,
        num_ctx: int = 8192,
    ):
        self.model = model
        self.temperature = temperature
        self.num_ctx = num_ctx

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
        """Removes accidental HTML tags and Markdown emphasis; keeps '<' used as math/text."""
        text = TAG_PATTERN.sub("", text)
        text = text.replace("**", "").replace("__", "")
        return " ".join(text.split()).strip("* ")

    def chat_json(
        self,
        system_prompt: str,
        user_prompt: str,
        schema: dict[str, Any],
        max_tokens: int = 700,
        attempts: int = 3,
    ) -> tuple[dict[str, Any], float, int]:
        """
        Calls the model with a JSON schema. The output must both parse and validate
        against the schema; otherwise it is retried (deterministically after the first try).
        """
        total_elapsed = 0.0
        total_tokens = 0
        last_error: Exception | None = None

        for attempt in range(attempts):
            start_time = time.time()
            request: dict[str, Any] = {
                "model": self.model,
                "format": schema,
                "options": {
                    "temperature": self.temperature if attempt == 0 else 0.0,
                    "num_ctx": self.num_ctx,
                    "num_predict": max_tokens,
                    # Heavier penalties corrupt names/numbers that must be copied verbatim.
                    "repeat_penalty": 1.05,
                },
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            }
            if self.model.startswith("qwen") or self.model.startswith("gemma"):
                request["think"] = False

            response = ollama.chat(**request)
            total_elapsed += time.time() - start_time
            if isinstance(response, dict):
                message = response["message"]
                content = message["content"] if isinstance(message, dict) else message.content
                eval_count = response.get("eval_count", 0)
            else:
                message = response.message
                content = message.content
                eval_count = response.eval_count
            total_tokens += eval_count or 0
            cleaned = self.strip_code_fences(content)

            try:
                data = json.loads(cleaned, strict=False)
                jsonschema.validate(data, schema)
                return data, total_elapsed, total_tokens
            except (json.JSONDecodeError, jsonschema.ValidationError) as err:
                last_error = err
                print(
                    f"[Warning] Model output rejected on attempt {attempt + 1}/{attempts}: "
                    f"{ascii(str(err).splitlines()[0][:120])}"
                )

        raise RuntimeError(f"Model failed to produce schema-valid JSON: {last_error}")
