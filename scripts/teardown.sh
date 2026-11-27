#!/usr/bin/env bash
# Remove what the other scripts created.
#   kind      -> deletes the whole kind cluster
#   k3s       -> removes the app namespace, addons and Istio (k3s itself stays;
#                uninstall it with /usr/local/bin/k3s-uninstall.sh)
#   existing  -> removes the app namespace, addons and Istio
# shellcheck source=lib/common.sh
source "$(dirname "$0")/lib/common.sh"

if [[ "$CLUSTER_TYPE" == "kind" ]]; then
  require kind
  kind delete cluster --name "$CLUSTER_NAME"
  ok "kind cluster '${CLUSTER_NAME}' deleted"
  exit 0
fi

require kubectl
kubectl delete namespace "$NAMESPACE" --ignore-not-found
kubectl get namespace -o name | grep '^namespace/bench-' | xargs -r kubectl delete --ignore-not-found
addons="$(istio_dir)/samples/addons"
if [[ -d "$addons" ]]; then
  for addon in kiali jaeger grafana prometheus; do
    kubectl delete -f "${addons}/${addon}.yaml" --ignore-not-found
  done
fi
if ISTIOCTL="$(istioctl_bin)"; then
  "$ISTIOCTL" uninstall --purge -y || warn "istioctl uninstall reported an error"
  kubectl delete namespace istio-system --ignore-not-found
fi
ok "Teardown complete"
