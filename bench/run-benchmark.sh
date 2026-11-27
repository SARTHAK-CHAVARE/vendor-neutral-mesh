#!/usr/bin/env bash
# Measure what the service mesh costs: run the same load against the same app in
#   none     plain Kubernetes networking (baseline)
#   sidecar  Istio sidecar mode (one Envoy per pod)
#   ambient  Istio ambient mode (per-node ztunnel, no sidecars; L4 mTLS)
# and record latency, errors and CPU/memory for each.
#
#   bench/run-benchmark.sh                          all three modes, 3 runs each
#   MODES="none sidecar" RATE=100 DURATION=120s REPEATS=5 bench/run-benchmark.sh
#   REPEATS=1 bench/run-benchmark.sh                quick single run per mode
#
# Needs: Istio installed with ISTIO_PROFILE=ambient for the "ambient" mode
# (the ambient profile also supports sidecars), images loaded, metrics-server.
# Results: results/bench-<timestamp>/  (one JSON per mode with every run + resources.csv + summary.md)
# The summary reports the median of each latency statistic across runs and the p99 range,
# because a single run on a laptop is noisy.
# shellcheck source=../scripts/lib/common.sh
source "$(dirname "$0")/../scripts/lib/common.sh"
require kubectl

MODES="${MODES:-none sidecar ambient}"
RATE="${RATE:-50}"
DURATION="${DURATION:-60s}"
WARMUP="${WARMUP:-15s}"
REPEATS="${REPEATS:-3}"               # k6 runs per mode (median is reported)
K6_IMAGE="${K6_IMAGE:-grafana/k6:2.4.0}"
KEEP="${KEEP:-0}"                     # 1 = keep the bench namespaces afterwards
SAMPLE_EVERY="${SAMPLE_EVERY:-10}"    # seconds between kubectl top samples
if ! [[ "$REPEATS" =~ ^[1-9][0-9]*$ ]]; then
  die "REPEATS must be a whole number of 1 or more"
fi

stamp="$(date +%Y%m%d-%H%M%S)"
results="${REPO_ROOT}/results/bench-${stamp}"
mkdir -p "$results"
echo "mode,run,elapsed_s,pod,container,cpu_millicores,memory_mib" > "${results}/resources.csv"

has_istio() { kubectl -n istio-system get deploy istiod >/dev/null 2>&1; }
has_ztunnel() { kubectl -n istio-system get daemonset ztunnel >/dev/null 2>&1; }

render() {  # render <mode> <namespace> -> writes a kustomization into .build/bench-<mode>
  local mode="$1" ns="$2" dir="${BUILD_DIR}/bench-$1" label=""
  case "$mode" in
    sidecar) label='istio-injection: enabled' ;;
    ambient) label='istio.io/dataplane-mode: ambient' ;;
  esac
  mkdir -p "$dir"
  {
    echo "apiVersion: kustomize.config.k8s.io/v1beta1"
    echo "kind: Kustomization"
    echo "namespace: ${ns}"
    echo "resources:"
    echo "  - ../../k8s/overlays/plain"
    echo "images:"
    for svc in "${SERVICES[@]}"; do
      echo "  - name: mesh-demo/${svc}"
      echo "    newName: ${IMAGE_PREFIX}/${svc}"
      echo "    newTag: \"${IMAGE_TAG}\""
    done
    echo "patches:"
    # Fixed capacity: no autoscaling during a benchmark, 2 replicas per stateless tier.
    for hpa in frontend backend-v1; do
      echo "  - target: {kind: HorizontalPodAutoscaler, name: ${hpa}}"
      echo "    patch: |-"
      echo "      \$patch: delete"
      echo "      apiVersion: autoscaling/v2"
      echo "      kind: HorizontalPodAutoscaler"
      echo "      metadata: {name: ${hpa}}"
      echo "  - target: {kind: Deployment, name: ${hpa}}"
      echo "    patch: |-"
      echo "      - {op: add, path: /spec/replicas, value: 2}"
    done
    if [[ -n "$label" ]]; then
      echo "  - target: {kind: Namespace}"
      echo "    patch: |-"
      echo "      - {op: add, path: /metadata/labels/${label%%:*}, value: \"${label#*: }\"}"
    fi
  } > "${dir}/kustomization.yaml"
  printf '%s' "$dir"
}

sample_resources() {  # sample_resources <mode> <run> <ns> <pid-to-watch>
  local mode="$1" run="$2" ns="$3" pid="$4" t=0
  while kill -0 "$pid" 2>/dev/null; do
    sleep "$SAMPLE_EVERY"
    t=$((t + SAMPLE_EVERY))
    kubectl -n "$ns" top pods --containers --no-headers 2>/dev/null \
      | awk -v m="$mode" -v r="$run" -v t="$t" '$1 !~ /^k6-bench/ {gsub("m","",$3); gsub("Mi","",$4); print m","r","t","$1","$2","$3","$4}' \
      >> "${results}/resources.csv" || true
    if [[ "$mode" == "ambient" ]]; then
      kubectl -n istio-system top pods -l app=ztunnel --containers --no-headers 2>/dev/null \
        | awk -v m="$mode" -v r="$run" -v t="$t" '{gsub("m","",$3); gsub("Mi","",$4); print m","r","t","$1","$2","$3","$4}' \
        >> "${results}/resources.csv" || true
    fi
  done
}

for mode in $MODES; do
  ns="bench-${mode}"
  case "$mode" in
    none) ;;
    sidecar) has_istio || die "Mode 'sidecar' needs Istio (scripts/install-istio.sh)" ;;
    ambient)
      if ! has_istio || ! has_ztunnel; then
        die "Mode 'ambient' needs Istio with ISTIO_PROFILE=ambient"
      fi
      ;;
    *) die "Unknown mode '$mode' (use none, sidecar, ambient)" ;;
  esac

  log "[$mode] deploying the app into namespace ${ns}"
  dir="$(render "$mode" "$ns")"
  kubectl apply -k "$dir" >/dev/null
  if [[ "$mode" != "none" ]]; then
    # Same telemetry cost for both mesh modes: no tracing, no access logs.
    cat <<EOF | kubectl apply -f - >/dev/null
apiVersion: telemetry.istio.io/v1
kind: Telemetry
metadata:
  name: bench-no-tracing
  namespace: ${ns}
spec:
  tracing:
    - randomSamplingPercentage: 0.0
  accessLogging:
    - disabled: true
EOF
  fi
  wait_rollouts "$ns" 300s

  kubectl -n "$ns" create configmap k6-bench-script --from-file="${REPO_ROOT}/bench/k6-bench.js" \
    --dry-run=client -o yaml | kubectl apply -f - >/dev/null
  runs=()
  for ((run = 1; run <= REPEATS; run++)); do
    log "[$mode] run ${run}/${REPEATS}: k6 at ${RATE} req/s for ${DURATION} (+${WARMUP} warm-up)"
    kubectl -n "$ns" delete job k6-bench --ignore-not-found --wait=true >/dev/null
    sed -e "s|__NAMESPACE__|${ns}|" -e "s|__K6_IMAGE__|${K6_IMAGE}|" -e "s|__RATE__|${RATE}|" \
        -e "s|__DURATION__|${DURATION}|" -e "s|__WARMUP__|${WARMUP}|" \
        "${REPO_ROOT}/bench/k6-job.yaml" | kubectl apply -f - >/dev/null

    kubectl -n "$ns" wait --for=condition=complete job/k6-bench --timeout=900s &
    waiter=$!
    sample_resources "$mode" "$run" "$ns" "$waiter" &
    sampler=$!
    if ! wait "$waiter"; then
      kubectl -n "$ns" logs job/k6-bench --tail=50 >&2 || true
      die "[$mode] run ${run}: the k6 job did not complete"
    fi
    wait "$sampler" || true

    result="$(kubectl -n "$ns" logs job/k6-bench | grep '^BENCH_RESULT ' | tail -1 | cut -d' ' -f2-)"
    [[ -n "$result" ]] || die "[$mode] run ${run}: no BENCH_RESULT line in the k6 output"
    runs+=("$result")
    ok "[$mode] run ${run}: $(printf '%s' "$result" | head -c 200)"
  done
  # One file per mode with every run: {"mode": "...", "runs": [{...}, ...]}
  (IFS=,; printf '{"mode": "%s", "runs": [%s]}\n' "$mode" "${runs[*]}") > "${results}/${mode}.json"

  if [[ "$KEEP" != "1" ]]; then
    kubectl delete namespace "$ns" --wait=true >/dev/null
  fi
done

python3 "${REPO_ROOT}/bench/summarize.py" "$results"
ok "Results in ${results}"
