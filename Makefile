.PHONY: demo run test verify test-local verify-local

PYTHON ?= python3

# One command without Docker: make the environment, install, serve the demo rate.
demo:
	$(PYTHON) -m venv .venv
	.venv/bin/pip install -q -r requirements.txt
	PRICE_SOURCE=static .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log

run:
	$(PYTHON) -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log

# test and verify need only Docker.
test:
	docker compose --profile test run --rm --build test

verify:
	docker compose run --rm --build --no-deps api bash scripts/verify.sh

# The same two checks in a local virtual environment.
test-local:
	$(PYTHON) -m pytest

verify-local:
	PYTHON=$(PYTHON) bash scripts/verify.sh

.PHONY: browser-check walkthrough reconcile
browser-check:
	$(PYTHON) scripts/walkthrough.py

walkthrough:
	$(PYTHON) scripts/walkthrough.py --record walkthrough.webm

reconcile:
	$(PYTHON) scripts/reconcile.py "$${LOG_PATH:-logs/app.jsonl}"

.PHONY: submission
submission:
	@test -z "$$(git status --porcelain)" || { echo "Review and commit pending changes first"; exit 1; }
	@git ls-files --error-unmatch app/education.py tests/test_audit_fixes.py scripts/anomalies.jsonl >/dev/null
	@! git ls-files | grep -E '(^|/)(data|logs|__pycache__|\.venv|venv|\.pytest_cache|\.mypy_cache|\.ruff_cache)/|(^|/)\.env$$|\.(db|sqlite3?|py[co]|webm|mp4|log)$$|^docs/DECISIONS_DRAFT\.md$$'
	@! git ls-files | grep -E '(^|/)\.env\.' | grep -vE '^\.env\.example$$'
	@mkdir -p submission
	git archive --format=zip --prefix=kuberai/ -o submission/kuberai.zip HEAD
