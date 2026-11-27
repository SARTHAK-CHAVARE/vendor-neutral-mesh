#!/usr/bin/env bash
# Make the locally built images available to the cluster - no registry needed.
#   kind      -> kind load docker-image
#   k3s       -> docker save | k3s ctr images import
#   existing  -> docker push (IMAGE_PREFIX must be a registry you can push to,
#                e.g. ghcr.io/<github-user>/mesh-demo, which is free for public images)
# shellcheck source=lib/common.sh
source "$(dirname "$0")/lib/common.sh"
require docker

for svc in "${SERVICES[@]}"; do
  ref="$(image_ref "$svc")"
  docker image inspect "$ref" >/dev/null 2>&1 || die "Image $ref not found. Run scripts/build-images.sh first."
  case "$CLUSTER_TYPE" in
    kind)
      require kind
      log "Loading ${ref} into kind cluster '${CLUSTER_NAME}'"
      kind load docker-image "$ref" --name "$CLUSTER_NAME"
      ;;
    k3s)
      require k3s
      log "Importing ${ref} into k3s containerd"
      if [[ $EUID -eq 0 ]]; then
        docker save "$ref" | k3s ctr images import -
      else
        docker save "$ref" | sudo k3s ctr images import -
      fi
      ;;
    existing)
      log "Pushing ${ref}"
      docker push "$ref"
      ;;
    *)
      die "Unknown CLUSTER_TYPE '$CLUSTER_TYPE'"
      ;;
  esac
done
ok "Images are available to the cluster"
