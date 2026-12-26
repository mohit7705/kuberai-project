.PHONY: run test verify

PYTHON ?= python3

run:
	$(PYTHON) -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-access-log

test:
	$(PYTHON) -m pytest

verify:
	PYTHON=$(PYTHON) bash scripts/verify.sh
