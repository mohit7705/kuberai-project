"""Opt-in live provider check. Sends one public, non-personal question."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import load_settings
from app.llm import build_assistant
from app import obs


def main():
    settings = load_settings()
    assistant = build_assistant(settings)
    if not assistant.providers:
        print("Configure a provider key and model first.", file=sys.stderr)
        return 2
    obs.new_trace()
    reply = assistant.answer(
        "Is gold a good investment right now?", "GOLD_ADVICE", "en"
    )
    if not reply:
        print("No validated answer from the configured providers.", file=sys.stderr)
        return 1
    print("Validated a live provider reply.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
