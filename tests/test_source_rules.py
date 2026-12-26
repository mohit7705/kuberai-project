"""Rules about the source code and project files themselves."""

import io
import re
import tokenize
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULES = sorted((ROOT / "app").glob("*.py"))


def tokens(path):
    return tokenize.generate_tokens(io.StringIO(path.read_text("utf-8")).readline)


def test_no_binary_floating_point_in_app_code():
    for path in MODULES:
        for token in tokens(path):
            if token.type == tokenize.NAME:
                assert token.string != "float", path.name
            if token.type == tokenize.NUMBER:
                text = token.string.lower()
                if not text.startswith("0x"):
                    assert not any(mark in text for mark in ".ej"), path.name


def test_only_clock_reads_the_system_clock():
    forbidden = re.compile(
        r"datetime\.(now|today|utcnow)\(|date\.today\(|time\.time\(|CURRENT_(TIME|DATE)"
    )
    for path in [*MODULES, ROOT / "app" / "schema.sql"]:
        if path.name != "clock.py":
            assert not forbidden.search(path.read_text("utf-8")), path.name


def test_project_files():
    for line in (ROOT / "requirements.txt").read_text().split():
        assert re.fullmatch(r"[a-z0-9-]+==[0-9.]+", line), line
    for target in ("run:", "test:", "verify:"):
        assert target in (ROOT / "Makefile").read_text()
    assert ".env" in (ROOT / ".gitignore").read_text().split()
    example = (ROOT / ".env.example").read_text()
    assert "GOLD_RATE_INR=15000.00" in example
    assert "GEMINI_API_KEY=\n" in example
