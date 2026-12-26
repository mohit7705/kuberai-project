.PHONY: run test verify test-local verify-local

PYTHON ?= python3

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
