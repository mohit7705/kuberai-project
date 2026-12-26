"""Send a public question through /chat and verify which provider answered."""

import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import obs
from app.main import app


def main():
    with tempfile.TemporaryDirectory() as folder:
        log = Path(folder) / "check.jsonl"
        settings = {
            "DATABASE_PATH": str(Path(folder) / "check.db"),
            "LOG_PATH": str(log),
            "SIP_POLL_SECONDS": "0",
            "LLM_FALLBACKS": "",
            "PRICE_SOURCE": "static",
        }
        with patch.dict(os.environ, settings), TestClient(app) as client:
            if not app.state.assistant.providers:
                print("Configure a provider key and model first.", file=sys.stderr)
                return 2
            provider = app.state.assistant.providers[0]
            response = client.post(
                "/chat",
                json={
                    "user_id": "provider_check",
                    "message": "Is gold a good investment right now?",
                },
            )
            response.raise_for_status()
            body = response.json()
            config = app.state.settings
            keys = (
                config.gemini_api_key,
                config.openrouter_api_key,
                config.meta_api_key,
            )
            if not log.exists() or any(key and key in log.read_text() for key in keys):
                print("Missing or unsafe provider log.", file=sys.stderr)
                return 1
            events = [
                event
                for event in obs.read_events(str(log))
                if event["trace_id"] == body["trace_id"]
            ]
            passed = (
                body["action"] == "none"
                and any(
                    event["event"] == "llm_reply"
                    and event.get("step") == "answer"
                    and event.get("provider") == provider.name
                    and event.get("status") == "ok"
                    for event in events
                )
                and any(
                    event["event"] == "assistant_response"
                    and event.get("answer_source") == "model"
                    and event.get("answer_provider") == provider.name
                    and event["response"]["reply"] == body["reply"]
                    for event in events
                )
            )
            print(
                events[-1]["ts"] if events else "No trace",
                provider.name,
                obs.redact(provider.model),
                "PASS" if passed else "FAIL",
            )
            return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
