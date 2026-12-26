#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
#
# Checks what runs in the clusters against the rules of Trivy: rights of the containers,
# secrets in clear, limits... It looks at the objects that Flux applies in each environment,
# with the settings of the environment, at what the charts of application/ render, at the
# Dockerfiles, and at the modules of infra/.
#
# A finding of severity MEDIUM or more fails, unless .trivyignore.yaml says why it stays.
# Trivy uses the rules that it was built with (--skip-check-update): only a change of its
# version brings new ones.
#
# Usage: scripts/check-manifests.sh
#   Needs trivy, kubectl, helm, and python with PyYAML.
set -euo pipefail

cd "$(dirname "$0")/.."
rendered=$(mktemp -d)
trap 'rm -rf "$rendered"' EXIT

# One file for each component: an exception names the one that it is about.
for directory in kubernetes/environments/*/; do
  environment=$(basename "$directory")
  mkdir "${rendered}/${environment}"
  python scripts/kubernetes-render.py HEAD "$environment" \
    | awk -v to="${rendered}/${environment}" '
        /^# kubernetes\// {if (file) close(file); n = split($2, path, "/"); file = to "/" path[n] ".yaml"}
        {print > file}'
done

mkdir "${rendered}/charts"
for chart in application/*/charts/*/; do
  name=$(basename "$chart")
  options=(--namespace vps --set ciliumNetworkPolicy.enabled=true)
  helm template "$name" "$chart" "${options[@]}" > "${rendered}/charts/${name}.yaml"
  helm template "$name" "$chart" "${options[@]}" --set mtls.enabled=true --set mtls.secretName=tls \
    --set mtls.forGateway=false --set 'mtls.allowedDnsNames={client.test.svc}' > "${rendered}/charts/${name}-mtls.yaml"
done

status=0
check() {
  trivy config --quiet --skip-check-update --severity MEDIUM,HIGH,CRITICAL --exit-code 1 \
    --ignorefile .trivyignore.yaml "$@" || status=1
}
check "$rendered"
# Their templates were checked once rendered.
check --skip-dirs '**/charts' --skip-dirs '**/node_modules' --skip-dirs '**/.venv' application
check infra
exit "$status"
