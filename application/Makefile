# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

UV ?= uv

.DEFAULT_GOAL := help

.PHONY: help
help: ## Show the targets.
	@grep -hE '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "%-14s %s\n", $$1, $$2}'

.PHONY: install
install: ## Install the workspace and its development tools in .venv.
	$(UV) sync --locked --all-packages

.PHONY: run-api
run-api: ## Serve the api on http://127.0.0.1:8000, with reload.
	$(UV) run --all-packages uvicorn vps_api.main:app --reload --port 8000

.PHONY: test
test: ## Run the unit and functional tests.
	$(UV) run --all-packages pytest

.PHONY: format
format: ## Format the sources.
	$(UV) run --all-packages ruff format .

.PHONY: format-check
format-check: ## Check the format of the sources.
	$(UV) run --all-packages ruff format --check .

.PHONY: lint
lint: ## Analyse the sources.
	$(UV) run --all-packages ruff check .

.PHONY: typecheck
typecheck: ## Check the types of the sources and of the tests.
	@for folder in */src */tests; do \
		$(UV) run --all-packages mypy $$folder || exit 1; \
	done

HELM ?= helm

.PHONY: chart-lint
chart-lint: ## Check the charts and what they render.
	@for chart in */charts/*; do \
		$(HELM) lint --strict --quiet $$chart || exit 1; \
		$(HELM) lint --strict --quiet $$chart --set ciliumNetworkPolicy.enabled=true || exit 1; \
		$(HELM) template test $$chart --set ciliumNetworkPolicy.enabled=true > /dev/null || exit 1; \
	done
