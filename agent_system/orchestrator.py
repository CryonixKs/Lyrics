import argparse
import json
from pathlib import Path
from .openai_client import OpenAIClient
from .schemas import parse_json_object

ROOT = Path(__file__).resolve().parents[1]
PROMPT = ROOT / ".github" / "agents" / "manager.md"

def main() -> None:
    parser = argparse.ArgumentParser(description="Create a bounded Lyrics work plan.")
    parser.add_argument("--request", required=True, help="Task description, not a secret.")
    args = parser.parse_args()
    client = OpenAIClient()
    output, usage = client.respond(instructions=PROMPT.read_text(encoding="utf-8"), prompt=args.request)
    print(json.dumps(parse_json_object(output), ensure_ascii=False, indent=2))
    print("API usage:", json.dumps(usage))
    print("Planning only: this agent has no GitHub write permissions.")

if __name__ == "__main__":
    main()
