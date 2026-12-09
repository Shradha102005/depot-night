DATA ?= ./data
OUT ?= ./out

ifeq ($(OS),Windows_NT)
	PYTHON ?= python
else
	PYTHON ?= python3
endif

.PHONY: run test bench

run:
	$(PYTHON) -m depot_night --data "$(DATA)" --out "$(OUT)"

test:
	$(PYTHON) -m unittest discover -s tests -v

bench:
	$(PYTHON) -m benchmarks.benchmark_scale --sizes 500 2500 5000 --reps 5
