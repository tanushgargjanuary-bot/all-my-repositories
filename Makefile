# Local gate parity with CI. `make check` runs exactly what the workflow runs, so a
# formatting or typing failure is caught before the push instead of after it.

PYTHON ?= python
COVERAGE ?= $(PYTHON) -m coverage
PYTHONPATH := src

.PHONY: help install format format-check lint typecheck test coverage gates check clean

help:
	@echo "make install      install the package with pinned dev tools"
	@echo "make format       apply ruff formatting and safe lint fixes"
	@echo "make format-check verify formatting without changing files"
	@echo "make lint         run ruff over src and tests"
	@echo "make typecheck    run strict mypy over src/odp_core"
	@echo "make test         run the unit and property test suite"
	@echo "make coverage     run the suite under coverage and enforce the floors"
	@echo "make check        everything CI runs, in the same order"
	@echo "make gates        coverage floors for the security-critical modules"

install:
	$(PYTHON) -m pip install -e ".[dev]"

format:
	ruff format src tests
	ruff check --fix src tests

format-check:
	ruff format --check src tests

lint:
	ruff check src tests

typecheck:
	PYTHONPATH=$(PYTHONPATH) mypy src/odp_core

test:
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) -m unittest discover -s tests -v

coverage:
	PYTHONPATH=$(PYTHONPATH) $(COVERAGE) run --source=src/odp_core -m unittest discover -s tests
	$(COVERAGE) report --fail-under=90
	$(MAKE) gates

# The aggregate floor can stay green while the authorisation modules rot, so they get
# their own floors. These are the modules where a missed branch is a security bug.
gates:
	$(COVERAGE) report --include='*/secure_authorizer.py' --fail-under=95
	$(COVERAGE) report --include='*/security_store.py'    --fail-under=95
	$(COVERAGE) report --include='*/policy.py'            --fail-under=90
	$(COVERAGE) report --include='*/orchestration.py'     --fail-under=88
	$(COVERAGE) report --include='*/redaction.py'         --fail-under=90

check: format-check lint typecheck coverage

clean:
	rm -rf .coverage htmlcov .ruff_cache .mypy_cache .hypothesis
	find . -name '__pycache__' -type d -prune -exec rm -rf {} +
