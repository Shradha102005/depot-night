DATA ?= ./data
OUT ?= ./out

ifeq ($(OS),Windows_NT)
	PYTHON ?= python
else
	PYTHON ?= python3
endif

.PHONY: run test

run:
	$(PYTHON) -m depot_night --data "$(DATA)" --out "$(OUT)"

test:
	$(PYTHON) -m unittest discover -s tests -v
