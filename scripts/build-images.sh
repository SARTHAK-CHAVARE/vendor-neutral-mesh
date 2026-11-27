#!/usr/bin/env bash
# Build the three service images with Docker.
# PYTHON_IMAGE lets you swap the base image (default python:3.12-slim).
# shellcheck source=lib/common.sh
source "$(dirname "$0")/lib/common.sh"
require docker

for svc in "${SERVICES[@]}"; do
  ref="$(image_ref "$svc")"
  log "Building ${ref}"
  docker build \
    --build-arg "PYTHON_IMAGE=${PYTHON_IMAGE}" \
    -t "$ref" \
    "${REPO_ROOT}/services/${svc}"
done
ok "Built: $(for s in "${SERVICES[@]}"; do printf '%s ' "$(image_ref "$s")"; done)"
