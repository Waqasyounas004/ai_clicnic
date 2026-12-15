"""One-shot check that the LLM answers with a tool call. Run: python scripts/test_llm.py
Not part of the app. Sends a single short request (free quotas are small)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.ai.llm import AIDown, PROVIDERS, call_llm  # noqa: E402

TOOLS = [{
    "type": "function",
    "function": {
        "name": "get_free_slots",
        "description": "List free appointment slots for a doctor on a day.",
        "parameters": {
            "type": "object",
            "properties": {
                "doctor": {"type": "string"},
                "day": {"type": "string", "description": "Weekday or YYYY-MM-DD"},
            },
            "required": ["doctor", "day"],
        },
    },
}]

print("configured:", [p["name"] for p in PROVIDERS if p["api_key"]] or "none")
try:
    r = call_llm([{"role": "user", "content": "Free slots with Dr. Nadia on Friday?"}], TOOLS)
except AIDown:
    sys.exit("AIDown: both providers failed (see warnings above)")

msg = r.choices[0].message
print("model:", r.model)
if msg.tool_calls:
    for tc in msg.tool_calls:
        print("TOOL CALL OK:", tc.function.name, tc.function.arguments)
else:
    print("NO tool call. Text:", msg.content)
