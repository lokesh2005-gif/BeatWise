.PHONY: data test test-js run

PYTHON ?= python
NODE ?= node

data:
	$(PYTHON) scripts/build_db.py

test:
	$(PYTHON) -m pytest -v

test-js:
	$(NODE) --test static/js/__tests__/*.test.mjs

run:
	$(PYTHON) -m uvicorn src.api.main:app --host 0.0.0.0 --port 8000
