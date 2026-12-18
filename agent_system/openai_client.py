import json
import os
import urllib.error
import urllib.request
from .budget import Budget

API_URL = "https://api.openai.com/v1/responses"

class OpenAIClient:
    def __init__(self, budget: Budget | None = None):
        self.api_key = os.environ.get("OPENAI_API_KEY")
        if not self.api_key:
            raise RuntimeError("Missing OPENAI_API_KEY GitHub Actions secret.")
        self.model = os.environ.get("OPENAI_MODEL", "gpt-6-luna")
        self.budget = budget or Budget()
        self.calls = 0

    def respond(self, *, instructions: str, prompt: str) -> tuple[str, dict]:
        self.budget.validate(calls=self.calls, input_chars=len(instructions) + len(prompt))
        payload = {"model": self.model, "instructions": instructions, "input": prompt,
                   "max_output_tokens": self.budget.max_output_tokens}
        request = urllib.request.Request(API_URL, data=json.dumps(payload).encode("utf-8"),
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}, method="POST")
        self.calls += 1
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:1500]
            raise RuntimeError(f"OpenAI API returned HTTP {exc.code}: {detail}") from None
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Could not reach OpenAI API: {exc.reason}") from None
        chunks = [c.get("text", "") for item in data.get("output", [])
                  for c in item.get("content", []) if c.get("type") == "output_text"]
        return "\\n".join(chunks).strip(), data.get("usage", {})
