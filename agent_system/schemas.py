import json

MANAGER_SCHEMA = {"type": "object", "additionalProperties": False,
 "required": ["summary", "tasks", "risks"], "properties": {
 "summary": {"type": "string"}, "tasks": {"type": "array", "items": {"type": "string"}, "maxItems": 8},
 "risks": {"type": "array", "items": {"type": "string"}, "maxItems": 8}}}

def parse_json_object(text: str) -> dict:
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Agent response was not valid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError("Agent response must be a JSON object.")
    return value
