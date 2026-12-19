PYTHON ?= python

.PHONY: build-core cpp-test lint test cov bench e2e loop docs-sync trace confirmations release flash bringup-capture verify ui-test m3-bringup

build-core:
	$(PYTHON) scripts/build_core.py

cpp-test: build-core

lint:
	$(PYTHON) -m mypy python/qcrt --ignore-missing-imports
	-$(PYTHON) -m ruff check python tests scripts

test:
	$(PYTHON) scripts/generate_golden.py
	$(PYTHON) -m pytest tests/python -q

cov:
	$(PYTHON) -m pytest tests/python --cov=qcrt --cov-report=term-missing

bench:
	$(PYTHON) scripts/build_core.py
	$(PYTHON) scripts/run_bench.py --trials 500 --seeds 3

e2e:
	$(PYTHON) scripts/build_core.py
	$(PYTHON) scripts/run_e2e_demo.py

docs-sync:
	$(PYTHON) scripts/sync_docs.py --check
	$(PYTHON) scripts/check_confirmations.py

confirmations:
	$(PYTHON) scripts/check_confirmations.py --summary

release:
	pio run -d firmware -e esp32_myosa
	$(PYTHON) scripts/make_release.py

flash:
	$(PYTHON) scripts/flash.py

bringup-capture:
	$(PYTHON) scripts/bringup_capture.py

trace:
	$(PYTHON) scripts/generate_trace.py

loop:
	$(PYTHON) scripts/syzygy_loop.py

verify: docs-sync lint cpp-test test bench e2e

ui-test:
	$(PYTHON) -m pytest tests/python/test_browser_smoke.py -v --tb=short

m3-bringup:
	$(PYTHON) scripts/m3_bringup.py --run-bench --strict
