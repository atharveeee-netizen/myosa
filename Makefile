PYTHON ?= python

.PHONY: build-core verify bench e2e loop

build-core:
	$(PYTHON) scripts/build_core.py

verify:
	$(PYTHON) scripts/build_core.py
	$(PYTHON) scripts/generate_golden.py
	$(PYTHON) -m pytest tests/python -q
	$(PYTHON) scripts/run_e2e_demo.py

bench:
	$(PYTHON) scripts/build_core.py
	$(PYTHON) scripts/run_bench.py --trials 500

e2e:
	$(PYTHON) scripts/build_core.py
	$(PYTHON) scripts/run_e2e_demo.py

loop:
	$(PYTHON) scripts/syzygy_loop.py
