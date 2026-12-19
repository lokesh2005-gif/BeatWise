.PHONY: data test

PYTHON ?= python

data:
	$(PYTHON) scripts/build_db.py

test:
	$(PYTHON) -m pytest -v
