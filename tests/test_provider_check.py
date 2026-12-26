import json

import httpx
import pytest

from app import llm
from scripts import check_model


@pytest.mark.parametrize("timeout", [False, True])
def test_provider_check_requires_live_answer(
    monkeypatch,
    tmp_path,
    capsys,
    timeout,
):
    key = "synthetic-check-credential"
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", key)
    monkeypatch.setenv("GEMINI_MODEL", "gemini-test")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "real.db"))
    monkeypatch.setenv("LOG_PATH", str(tmp_path / "real.jsonl"))

    def respond(self, system, user):
        if timeout:
            raise httpx.ReadTimeout("request timed out")
        return json.dumps(
            {
                "reply": (
                    "Gold prices can fall. Consider GST and the lack "
                    "of SEBI regulation."
                )
            }
        )

    monkeypatch.setattr(llm.GeminiTransport, "__call__", respond)

    assert check_model.main() == int(timeout)
    captured = capsys.readouterr()
    assert key not in captured.out + captured.err
    assert "gemini gemini-test " + (
        "FAIL" if timeout else "PASS"
    ) in captured.out
    assert not (tmp_path / "real.db").exists()
    assert not (tmp_path / "real.jsonl").exists()
