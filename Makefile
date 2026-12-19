.PHONY: data test run

PYTHON ?= python

data:
	$(PYTHON) scripts/build_db.py

test:
	$(PYTHON) -m pytest -v

run:
	$(PYTHON) -m uvicorn src.api.main:app --host 0.0.0.0 --port 8000
