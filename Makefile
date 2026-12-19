.PHONY: data test test-js lint e2e run

PYTHON ?= python
NODE ?= node

data:
	$(PYTHON) scripts/build_db.py

test:
	$(PYTHON) -m pytest tests/ --ignore=tests/e2e -v

test-js:
	$(NODE) --test static/js/__tests__/*.test.mjs

lint:
	$(PYTHON) -m ruff check src/ tests/ scripts/
	$(PYTHON) -m ruff format --check src/ tests/ scripts/

e2e:
	$(PYTHON) -m pytest tests/e2e/ -v

run:
	$(PYTHON) -m uvicorn src.api.main:app --host 0.0.0.0 --port 8000
