# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

UV ?= uv
# The group of pyproject.toml that these programs need, and nothing else of the project.
RUN := $(UV) run --only-group isms
PACKAGE ?= isms

.DEFAULT_GOAL := help

.PHONY: help
help: ## Show the targets.
	@grep -hE '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "%-8s %s\n", $$1, $$2}'

.PHONY: check
check: ## Check the registers, and the proofs of the statement of applicability.
	$(RUN) scripts/documents.py check
	$(RUN) scripts/soa.py

.PHONY: test
test: ## Run the tests: they build a sample, and approve it with a key of their own.
	$(RUN) pytest -q tests

.PHONY: build
build: ## Write the PDF files of a package, in build/<package>/.
	$(RUN) scripts/documents.py build $(PACKAGE)

.PHONY: indicators
indicators: ## Measure the indicators with gh, and record them.
	$(RUN) scripts/indicators.py --record
