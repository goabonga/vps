# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

UV ?= uv
NPM ?= npm

# The services that the targets are about, or only some: make lint typecheck test PARTS="api web".
ALL_PYTHON := $(patsubst %/pyproject.toml,%,$(wildcard */pyproject.toml))
ALL_NODE := $(patsubst %/package.json,%,$(wildcard */package.json))
PARTS ?= $(ALL_PYTHON) $(ALL_NODE)
UNKNOWN := $(filter-out $(ALL_PYTHON) $(ALL_NODE),$(PARTS))
$(if $(UNKNOWN),$(error no such service: $(UNKNOWN)))
PYTHON := $(filter $(ALL_PYTHON),$(PARTS))
NODE := $(filter $(ALL_NODE),$(PARTS))

# Runs a script of each package.json.
define npm-run
	@for folder in $(NODE); do \
		$(NPM) --prefix $$folder run --silent $(1) || exit 1; \
	done
endef

# What the Python services share is checked with each of them.
SHARED := conftest.py emails.py migration_checks.py tests/integration tests/migrations
PYTHON_FOLDERS := $(if $(PYTHON),$(SHARED) $(wildcard $(addsuffix /src,$(PYTHON)) $(addsuffix /tests,$(PYTHON))))
PYTHON_FILES := $(if $(PYTHON),$(wildcard *.py) tests $(PYTHON))
# The checks of the migrations are tested with bdd.
PYTHON_TESTS := $(PYTHON) $(if $(filter bdd,$(PYTHON)),tests/migrations)

DOCKER ?= docker
# The services that have an image, or only some: make images SERVICES=api.
SERVICES ?= $(patsubst %/Dockerfile,%,$(wildcard */Dockerfile))

.DEFAULT_GOAL := help

.PHONY: help
help: ## Show the targets.
	@grep -hE '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "%-14s %s\n", $$1, $$2}'

.PHONY: install
install: ## Install the workspace in .venv, and the web app in web/node_modules.
	$(if $(PYTHON),$(UV) sync --locked --all-packages)
	@for folder in $(NODE); do \
		$(NPM) --prefix $$folder ci --no-audit --no-fund || exit 1; \
	done

.PHONY: run-api
run-api: ## Serve the api on http://127.0.0.1:8000, with reload.
	$(UV) run --all-packages uvicorn vps_api.main:app --reload --port 8000

.PHONY: run-ssr
run-ssr: build-web ## Serve the page on http://127.0.0.1:8001; API_URL is its api.
	WEB_DIST=web/dist $(UV) run --all-packages uvicorn vps_ssr.main:app --reload --port 8001

.PHONY: run-web
run-web: ## Serve the web app on http://127.0.0.1:5173, with the api of run-api.
	$(NPM) --prefix web run dev

.PHONY: build-web
build-web: ## Build the web app in web/dist.
	$(NPM) --prefix web run build

.PHONY: run-redis
run-redis: ## Run the Redis of compose.yaml on 127.0.0.1:6379.
	$(DOCKER) compose up redis

.PHONY: run-postgresql
run-postgresql: ## Run the PostgreSQL of compose.yaml on 127.0.0.1:5432.
	$(DOCKER) compose up postgresql

ALEMBIC := $(UV) run --all-packages alembic --config bdd/alembic.ini

.PHONY: migrate
migrate: ## Run the migrations on the PostgreSQL of 127.0.0.1:5432.
	$(ALEMBIC) upgrade head

.PHONY: migration
migration: ## Write the migration for what changed in the models: m="add the links".
	@test -n "$(m)" || { echo 'usage: make migration m="add the links"'; exit 1; }
	$(ALEMBIC) revision --autogenerate --message "$(m)"

.PHONY: run-run
run-run: ## Run the worker, on the Redis of 127.0.0.1:6379.
	$(UV) run --all-packages celery --app vps_run.app worker --loglevel INFO

# How many processes run the tests, each with a PostgreSQL of its own.
TEST_PROCESSES ?= 4

.PHONY: test
test: ## Run the unit and functional tests.
	$(if $(PYTHON),$(UV) run --all-packages pytest --numprocesses $(TEST_PROCESSES) --dist loadfile $(PYTHON_TESTS))
	$(call npm-run,test)

.PHONY: format
format: ## Format the sources.
	$(if $(PYTHON),$(UV) run --all-packages ruff format $(PYTHON_FILES))
	$(call npm-run,format)

.PHONY: format-check
format-check: ## Check the format of the sources.
	$(if $(PYTHON),$(UV) run --all-packages ruff format --check $(PYTHON_FILES))
	$(call npm-run,format-check)

.PHONY: lint
lint: ## Analyse the sources.
	$(if $(PYTHON),$(UV) run --all-packages ruff check $(PYTHON_FILES))
	$(call npm-run,lint)

.PHONY: typecheck
typecheck: ## Check the types of the sources and of the tests.
	@for folder in $(PYTHON_FOLDERS); do \
		$(UV) run --all-packages mypy $$folder || exit 1; \
	done
	$(call npm-run,typecheck)

.PHONY: emails
emails: ## Compile the HTML of the emails from their MJML sources.
	$(UV) run --all-packages python emails.py

HELM ?= helm
# A service that the gateway calls. Without one of these values, a chart must refuse to render.
GATEWAY := --set mtls.enabled=true --set mtls.secretName=test --set mtls.forGateway=true \
	--set ciliumNetworkPolicy.enabled=true
# Everything that such a chart has, with callers that it names.
NAMED := --set internal.enabled=true --set "internal.allowedDnsNames={client.test.svc}" \
	--set "internal.ingress[0].fromEndpoints[0].matchLabels.app=client" \
	--set console.enabled=true --set console.address=https://console.test
# The api with the accounts, and with a port for the other services.
ACCOUNTS := --set accounts.enabled=true --set accounts.url=https://accounts.test.svc:8001 \
	--set accounts.secretName=test --set accounts.mtls.secretName=test --set internal.enabled=true \
	--set "internal.allowedDnsNames={client.test.svc}" \
	--set "internal.ingress[0].fromEndpoints[0].matchLabels.app=client"
# The ssr with the sign-in, and with a port for the accounts.
SIGN_IN := --set signIn.enabled=true --set signIn.issuer=https://auth.test \
	--set signIn.address=https://site.test --set signIn.issuerAddress=192.0.2.1 \
	--set signIn.apiUrl=https://api.test.svc:8001 --set signIn.redisUrl=rediss://redis.test.svc:6379/0 \
	--set signIn.secretName=test --set signIn.mtls.secretName=test --set internal.enabled=true \
	--set "internal.allowedDnsNames={client.test.svc}" \
	--set "internal.ingress[0].fromEndpoints[0].matchLabels.app=client"
# What a chart that is closed by default must refuse, and accept once it is asked for.
OPEN := mtls.enabled=false ciliumNetworkPolicy.enabled=false database.mtls.enabled=false \
	service.type=NodePort service.type=LoadBalancer \
	ciliumNetworkPolicy.ingress[0].fromEntities[0]=all \
	ciliumNetworkPolicy.ingress[0].fromEntities[0]=world \
	ciliumNetworkPolicy.ingress[0].fromCIDR[0]=0.0.0.0/0 \
	ciliumNetworkPolicy.ingress[0].toPorts[0].ports[0].port=1 \
	internal.ingress[0].fromEntities[0]=cluster \
	internal.ingress[0].fromEndpoints[0].matchLabels=null \
	internal.ingress[0].fromEndpoints[0].matchExpressions[0].key=a \
	console.enabled=true console.ingress[0].fromEntities[0]=world

.PHONY: chart-lint
chart-lint: ## Check the charts and what they render.
	@for chart in $(wildcard $(addsuffix /charts/*,$(PARTS))); do \
		$(HELM) lint --strict --quiet $$chart || exit 1; \
		$(HELM) lint --strict --quiet $$chart --set ciliumNetworkPolicy.enabled=true || exit 1; \
		$(HELM) template test $$chart --set ciliumNetworkPolicy.enabled=true > /dev/null || exit 1; \
		$(HELM) lint --strict --quiet $$chart --set ciliumNetworkPolicy.enabled=true \
			--set mtls.enabled=true --set mtls.secretName=test --set mtls.forGateway=false \
			--set "mtls.allowedDnsNames={client.test.svc}" \
			--set database.enabled=true --set database.mtls.enabled=true --set database.mtls.secretName=test || exit 1; \
		if grep -q '^  forGateway:' $$chart/values.yaml; then \
			$(HELM) lint --strict --quiet $$chart $(GATEWAY) || exit 1; \
			for refused in "mtls.forGateway=false" "ciliumNetworkPolicy.enabled=false" \
				"mtls.enabled=false" "mtls.allowedDnsNames={client.test.svc}"; do \
				if $(HELM) template test $$chart $(GATEWAY) --set "$$refused" > /dev/null 2>&1; then \
					echo "$$chart: $$refused must be refused"; exit 1; \
				fi; \
			done; \
		fi; \
		if grep -q '^accounts:' $$chart/values.yaml; then \
			$(HELM) lint --strict --quiet $$chart $(GATEWAY) $(ACCOUNTS) || exit 1; \
			for refused in internal.allowedDnsNames=null accounts.url= accounts.secretName= \
				accounts.mtls.secretName=; do \
				if $(HELM) template test $$chart $(GATEWAY) $(ACCOUNTS) --set "$$refused" > /dev/null 2>&1; then \
					echo "$$chart: $$refused must be refused"; exit 1; \
				fi; \
			done; \
			if $(HELM) template test $$chart $(ACCOUNTS) > /dev/null 2>&1; then \
				echo "$$chart: internal.enabled without mtls.enabled must be refused"; exit 1; \
			fi; \
		fi; \
		if grep -q '^signIn:' $$chart/values.yaml; then \
			$(HELM) lint --strict --quiet $$chart $(GATEWAY) $(SIGN_IN) || exit 1; \
			for refused in internal.allowedDnsNames=null signIn.enabled=false signIn.issuer= \
				signIn.address= signIn.apiUrl= signIn.redisUrl= signIn.secretName= signIn.mtls.secretName=; do \
				if $(HELM) template test $$chart $(GATEWAY) $(SIGN_IN) --set "$$refused" > /dev/null 2>&1; then \
					echo "$$chart: $$refused must be refused"; exit 1; \
				fi; \
			done; \
			if $(HELM) template test $$chart $(SIGN_IN) > /dev/null 2>&1; then \
				echo "$$chart: internal.enabled without mtls.enabled must be refused"; exit 1; \
			fi; \
		fi; \
		if grep -q '^allowInsecure:' $$chart/values.yaml; then \
			if $(HELM) template test $$chart $(NAMED) | grep -E '0\.0\.0\.0:(8000|8001|8002)|http://0\.0\.0\.0'; then \
				echo "$$chart: something answers in clear"; exit 1; \
			fi; \
			$(HELM) lint --strict --quiet $$chart $(NAMED) || exit 1; \
			for refused in $(OPEN); do \
				if $(HELM) template test $$chart --set "$$refused" > /dev/null 2>&1; then \
					echo "$$chart: $$refused must be refused"; exit 1; \
				fi; \
			done; \
			$(HELM) lint --strict --quiet $$chart --set allowInsecure=true --set mtls.enabled=false \
				--set mtls.forGateway=false --set ciliumNetworkPolicy.enabled=false \
				--set database.mtls.enabled=false || exit 1; \
		fi; \
	done

# A directory that holds web/dist, for the image of the ssr to take this build of the web app, and
# not to make its own: it stands for the stage "web" of ssr/Dockerfile.
WEB ?=

.PHONY: images
images: ## Build the image of each service, vps-<service>:test.
	@for service in $(SERVICES); do \
		$(DOCKER) build --file $$service/Dockerfile --tag vps-$$service:test \
			$(if $(WEB),--build-context web=$(WEB)) . || exit 1; \
	done

# Run as in the cluster: without any right, and unable to write in the image. A service that
# exposes a port is called on <SERVICE>_BASE_URL. The tests of the others, and the ones that
# need a database, run the image themselves, <SERVICE>_IMAGE. Only the tests marked "image": the
# others never touch it, and "make test" runs them.
.PHONY: test-images
test-images: ## Run the functional tests of each service against its image.
	@for service in $(SERVICES); do \
		if ! grep -q '^EXPOSE' $$service/Dockerfile; then \
			env "$$(echo $$service | tr a-z A-Z)_IMAGE=vps-$$service:test" \
				$(UV) run --all-packages pytest -m image $$service/tests/functional || exit 1; \
			continue; \
		fi; \
		id=$$($(DOCKER) run --detach --read-only --cap-drop ALL --publish 127.0.0.1::8000 vps-$$service:test) || exit 1; \
		url=http://$$($(DOCKER) port $$id 8000/tcp); \
		curl --silent --output /dev/null --retry 20 --retry-delay 1 --retry-all-errors $$url && \
			env "$$(echo $$service | tr a-z A-Z)_BASE_URL=$$url" \
			"$$(echo $$service | tr a-z A-Z)_IMAGE=vps-$$service:test" \
			$(UV) run --all-packages pytest -m image $$service/tests/functional; \
		status=$$?; \
		if [ $$status -ne 0 ]; then $(DOCKER) logs $$id; fi; \
		$(DOCKER) rm --force $$id > /dev/null; \
		if [ $$status -ne 0 ]; then exit $$status; fi; \
	done

TRIVY ?= trivy

# Only what has a fix: a new image is the answer. The others wait for one.
.PHONY: scan-images
scan-images: ## Look for known vulnerabilities and secrets in the image of each service.
	@for service in $(SERVICES); do \
		$(TRIVY) image --quiet --scanners vuln,secret --severity HIGH,CRITICAL --ignore-unfixed \
			--exit-code 1 vps-$$service:test || exit 1; \
	done

# The whole application, on this machine only: the page is on http://127.0.0.1:8001.
STACK := $(DOCKER) compose --file tests/compose.yaml

.PHONY: stack
stack: ## Run the images together (make images builds them).
	$(STACK) up --detach

.PHONY: stop-stack
stop-stack: ## Stop them.
	$(STACK) --profile zap down --volumes

.PHONY: test-stack
test-stack: ## Run the integration tests against the stack. They need Chrome or Chromium.
	$(UV) run --all-packages pytest tests/integration

# Each warning is a failure, but for the rules that tests/zap/ gives a reason to ignore. The
# reports are in .zap/. "-silent": ZAP asks nothing to the Internet, which it cannot reach.
ZAP = $(STACK) run --rm --no-deps zap $(1) -J $(2).json -r $(2).html -z -silent

.zap: $(wildcard tests/zap/*)
	@mkdir -p .zap && cp tests/zap/*.tsv .zap/ && chmod a+rwx .zap && touch .zap

.PHONY: zap-page
zap-page: .zap ## Look for the weaknesses of the page of the stack, with OWASP ZAP.
	$(call ZAP,zap-baseline.py -t http://ssr:8000 -c page.tsv,page)

.PHONY: zap-api
zap-api: .zap ## Attack every route that the api of the stack describes, with OWASP ZAP.
	$(call ZAP,zap-api-scan.py -t http://api:8000/api/openapi.json -f openapi,api)
