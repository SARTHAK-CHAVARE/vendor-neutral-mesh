# Shortcuts for the scripts in scripts/. Settings come from .env (see .env.example).
# On Windows, run these inside WSL2.

.DEFAULT_GOAL := help
SHELL := /usr/bin/env bash

.PHONY: help venv test validate docs-check compose-up compose-down up cluster build load istio addons \
        deploy deploy-plain reload smoke e2e canary split dashboard load-test stress bench teardown

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

venv: ## Create .venv with the test and lint tools
	python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt

test: ## Unit + integration tests
	.venv/bin/pytest

validate: ## All checks that need no cluster (lint, tests, manifests, Istio config)
	scripts/validate.sh

docs-check: ## Check Markdown links/anchors and that every Mermaid diagram parses
	scripts/check-docs.sh

compose-up: ## Run the 3 services locally with Docker Compose (http://localhost:8080)
	docker compose up --build -d --wait && scripts/smoke-test.sh http://localhost:$${COMPOSE_PORT:-8080}

compose-down: ## Stop Docker Compose and delete its data volume
	docker compose --profile v2 down -v

up: ## Everything: cluster, images, Istio, addons, app, smoke test
	scripts/up.sh

cluster: ## Create the cluster (CLUSTER_TYPE=kind|k3s|existing)
	scripts/cluster-up.sh

build: ## Build the service images
	scripts/build-images.sh

load: ## Load the images into the cluster
	scripts/load-images.sh

istio: ## Install Istio (ISTIO_PROFILE=default|ambient)
	scripts/install-istio.sh

addons: ## Install Prometheus, Grafana, Jaeger, Kiali
	scripts/install-addons.sh

deploy: ## Deploy the app inside the mesh
	MESH=istio scripts/deploy.sh

deploy-plain: ## Deploy the app without a mesh
	MESH=none scripts/deploy.sh

reload: ## After a code change: rebuild + load images, restart the pods (image tag stays the same)
	scripts/build-images.sh && scripts/load-images.sh && \
	kubectl -n mesh-demo rollout restart deploy,statefulset && \
	kubectl -n mesh-demo rollout status statefulset/database --timeout=300s

smoke: ## Smoke test through the ingress
	scripts/smoke-test.sh

e2e: ## Mesh feature tests (canary, mTLS, authorization, retries)
	scripts/e2e-mesh-test.sh

canary: ## Set the canary weight, e.g. make canary W=10
	scripts/canary.sh $(W)

split: ## Count v1/v2 responses, e.g. make split N=200
	scripts/verify-split.sh $(or $(N),100)

dashboard: ## Open a dashboard, e.g. make dashboard D=kiali
	scripts/dashboards.sh $(or $(D),kiali)

load-test: ## k6 baseline load test
	k6 run -e BASE_URL=http://localhost:$${INGRESS_HOST_PORT:-8080} load-tests/baseline.js

stress: ## k6 ramp test to trigger autoscaling
	k6 run -e BASE_URL=http://localhost:$${INGRESS_HOST_PORT:-8080} load-tests/stress-hpa.js

bench: ## Compare no mesh vs sidecar vs ambient (needs ISTIO_PROFILE=ambient)
	bench/run-benchmark.sh

teardown: ## Delete the cluster (kind) or everything this project installed
	scripts/teardown.sh
