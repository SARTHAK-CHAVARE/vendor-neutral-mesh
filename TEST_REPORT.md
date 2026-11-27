# Test report

Every test written for this project, how it was run, when, and what happened. Nothing is reported as passing unless it was executed. Raw outputs are in [docs/evidence/](docs/evidence/).

Two passes were made in the build sandbox: the first on **21 November 2026** (build and first verification) and a second on **22 November 2026** (audit, fixes, and a re-run of everything that can run here). The "Last run" column says which pass a result comes from.

## Environment

| | |
|---|---|
| Machine | Build sandbox: Ubuntu 24.04 VM, 2 vCPU, 8 GB RAM |
| Container runtime | Docker 29.10.0 |
| Kubernetes | k3s v1.36.6+k3s1, single node (Kubernetes 1.36) |
| Python | 3.13 on the host for tests; 3.12 inside the images |
| Network limits | Docker Hub, gcr.io, quay.io, ghcr.io, registry.k8s.io and storage.googleapis.com were **blocked** (checked again in the second pass); GitHub releases, PyPI, npm and the Ubuntu archive were reachable |
| Consequence | Istio, kind node, addon and official Python images could not be pulled. Images were built on a stand-in base (Ubuntu 24.04 + Python 3.12, tagged `python:3.12-slim` locally). Istio was validated but not run. |
| Sandbox-only k3s settings | `--kubelet-arg=fail-cgroupv1=false` (cgroup v1 host), relaxed disk-eviction thresholds (the disk is about 89% full), `restrict_oom_score_adj` in containerd, no proxy variables for k3s. Not needed on normal machines. |

**Status legend**

- **Executed**: ran here, result shown.
- **Written, not executed**: the test exists and is ready, but could not run here.
- **Not possible here**: needs something the sandbox lacks.

## Results

| Component / feature | Test performed | Status | Last run | Result | Issues identified | Resolution |
|---|---|---|---|---|---|---|
| Original recipe: app code | Import line `from flask import Flask, requests` with Flask 3.0.3 | Executed | 21 Nov | **ImportError**: frontend and backend cannot start | Recipe apps crash | Fixed imports in the new services |
| Original recipe: CloudFormation | cfn-lint 1.61.0 | Executed | 21 Nov | 2 parse errors; after patching those in a scratch copy, 14 errors + 14 warnings | Template cannot deploy (H.2 #10) | Replaced by Kubernetes/Istio manifests |
| Data service | 57 unit tests: seeding, concurrent init (4 processes), CRUD, 26 rejected inputs, 6 accepted prices, Unicode names, 10 bad `limit` forms, 404/413/415, readiness failure, legacy `/query` | Executed | 22 Nov | 57 passed | Probing in the second pass found 4 defects: `limit=abc` silently became 50; a NUL in a name → HTTP 500; a lone surrogate in a name → HTTP 500; text prices `1e2`, `1_000`, `١٢` accepted | Strict `limit` parsing; price text must be ASCII digits with at most 2 decimals; control characters and lone surrogates rejected with `400`; regression tests for each |
| Backend | 17 unit tests: v1/v2 responses, summary maths, header forwarding, timeouts and connection errors → 503, 5xx → 502, invalid body, failure injection, POST pass-through | Executed | 22 Nov | 17 passed | None open | - |
| Frontend | 13 unit tests: page content, v2 summary, HTML escaping (XSS), error pages 502/503, `/api/info`, form redirect and errors, security headers, header forwarding, static files | Executed | 22 Nov | 13 passed | None open | - |
| Benchmark summarizer | 6 unit tests: median across runs, error rate pooled by requests, app vs mesh CPU (istio-proxy, ztunnel), old single-run files, comparison table, command line | Executed | 22 Nov | 6 passed | New in the second pass | - |
| Service chain | 8 integration tests with three real Gunicorn processes: page through the chain, `/api/info`, add product, validation error, v2 summary on real data, request ID reaches the database log, data survives a database restart, database outage handled (502/503, readiness unaffected) | Executed | 22 Nov | 8 passed | The first version of the new price check refused `-1` as "not a number" instead of "must be greater than 0" (caught by `test_validation_error_end_to_end`) | Pattern allows a leading minus so the clearer range message is shown |
| Code quality | ruff lint + format check, ShellCheck (all scripts), hadolint (3 Dockerfiles), actionlint 1.7.12 (CI workflow) | Executed | 22 Nov | No findings | First pass: ruff S108 on `/dev/shm`; SC1091/SC2015 in scripts | `/dev/shm` is Gunicorn's documented heartbeat dir (justified ignore); scripts fixed |
| Documentation | `scripts/check-docs.sh`: relative links and `#anchors` in 6 Markdown files; all Mermaid diagrams parsed with Mermaid 11.17.2; negative controls (a broken diagram, a missing anchor and file) | Executed | 22 Nov | 0 broken links; 9/9 diagrams parse; all negative controls rejected | New in the second pass | Runs in `validate.sh` and CI |
| Container images | `scripts/build-images.sh` | Executed | 22 Nov | 3 images built (240-245 MB on the stand-in base); the database image contains the new validation | First pass: `# syntax=docker/dockerfile:1` pulled a Docker Hub image, breaking offline builds | Directive removed (not needed) |
| Docker Compose stack | `make compose-up` (8 smoke checks); `1e2`, `1_000`, `-1`, a tab and a 0x01 byte in a name, sent through the form; restart database; v2 profile; user and filesystem | Executed | 22 Nov | 8/8 passed; all five bad inputs → `400` with a clear message; 6 products before and after restart; v2 returned `summary`; UID 10001; root filesystem read-only | First attempt in the second pass: **all 8 checks failed**, because the smoke test ran as soon as the containers started, before the frontend listened | `docker compose up --wait`; the smoke test now waits (up to 90 s, `SMOKE_WAIT`) for a first `200` from `/healthz`. Re-run passed |
| Kubernetes manifests | kubeconform `-strict` with Kubernetes + Istio CRD schemas | Executed | 22 Nov | 42/42 valid | None | - |
| Kustomize overlays | Render `istio` and `plain`; check the namespace label patch | Executed | 22 Nov | Rendered | First pass: label patch replaced all namespace labels | Patch now adds the single label |
| Deployment on Kubernetes | `scripts/deploy.sh` (MESH=none) on k3s; rollout; HPA min replicas; PVC bound; pod security context | Executed | 22 Nov (new images) | All workloads ready; HPAs at 2/2; PVC Bound | First pass: fixed `replicas:` would fight the HPA. Second pass: re-importing an image with the same tag does not restart running pods | Removed `replicas:` from HPA-managed Deployments; added `make reload` (build, load, restart) |
| End-to-end on Kubernetes | `scripts/smoke-test.sh` through a port-forward | Executed | 22 Nov | 8/8 passed | None | - |
| Validation in the cluster | Form POST with `1e2`; from a backend pod: `GET /products?limit=abc`, POST with a NUL in the name | Executed | 22 Nov | `400`, `400`, `400`; a valid product → `303` | None | - |
| Persistence | Delete pod `database-0`; StatefulSet recreates it on the same PVC | Executed | 21 + 22 Nov | Product count 6 → 6 (first pass), 8 → 8 (second pass) | None | - |
| Autoscaling | k6 `stress-hpa.js` (peak 100 req/s, 6 min) against the frontend ClusterIP; HPA sampled every 15 s | Executed | 21 Nov (manifests unchanged since) | frontend 2 → 4, backend-v1 2 → 4; 24,269 requests, 0 failures, p95 7.82 ms | None | - |
| Load-test scripts | `baseline.js`, `stress-hpa.js` with k6 v2.4.0 | Executed | 21 Nov | Both run; baseline 601 requests, 0 errors, p95 11.0 ms (via port-forward) | None | - |
| Load-test script | `canary.js` | Written, not executed | - | - | Needs a mesh to produce a split | Run after `make canary W=10` |
| No-mesh traffic split | 2 v1 pods + 1 v2 pod behind one Service, 300 requests | Executed | 21 Nov | 72.3% / 27.7% | Shows why weights need a mesh | Documented (H.2 #2) |
| `verify-split.sh` | 40 requests, plain deployment | Executed | 21 Nov | 100% v1, 0 errors | None | - |
| `canary.sh` | Applied the backend VirtualService (Istio CRDs present, no istiod), ran `10`, `status`, `150` (invalid), `rollback`; renamed a route and ran again | Executed | 21 Nov | Weights patched on both routes; invalid weight refused; layout change refused by JSON-patch `test` | None | - |
| `deploy.sh` safety | `MESH=istio` without Istio installed | Executed | 21 Nov | Stops with a clear message | None | - |
| Istio config, offline | `istioctl analyze --use-kube=false` on the rendered overlay + telemetry; negative control with a wrong subset | Executed | 22 Nov (negative control 21 Nov) | No issues; negative control caught `IST0101` | First pass: fault file analysed alone lacked its namespace | Added `namespace: mesh-demo` |
| Istio config, real API server | Installed Istio 1.31.4 CRDs in k3s; `kubectl apply --dry-run=server` of the istio overlay, telemetry and fault files; negative control with `mode: STRICTX` | Executed | 21 Nov | All accepted; invalid mode rejected | None | - |
| Istio install settings | `istioctl manifest generate` for default and ambient (plus ambient + k3s in the first pass) | Executed | 22 Nov | Generated; first pass counted 39 / 50 / 50 objects, ingress NodePort 30080, `REGISTRY_ONLY`, Jaeger provider, k3s CNI paths | None | - |
| Cluster readiness for Istio | `istioctl x precheck` on k3s 1.36 | Executed | 21 Nov | No issues | None | - |
| mTLS / authorization probes | Probe commands from `e2e-mesh-test.sh` run against the plain deployment | Executed | 21 Nov | Probe mechanics work (`HTTP 200` without a mesh, `CONN` on a closed port) | None | Expect `CONN ...` and `403` with Istio |
| Benchmark harness, 1 run | `bench/run-benchmark.sh` mode `none`, 50 req/s, 60 s, in-cluster k6 Job | Executed | 21 Nov | 3,001 requests, 0 errors, p50 5.97 / p90 7.29 / p99 11.02 ms; CPU samples recorded; summary + chart written | `kubectl logs` failed (sandbox proxy setting) | Sandbox k3s restarted without proxy variables; troubleshooting entry added |
| Benchmark harness, repeated runs | `REPEATS=2` mode `none`, 50 req/s, 2 × 30 s, in-cluster k6 Job | Executed | 22 Nov | Both runs completed: 3,001 requests, 0 errors; median p50 8.09 / p90 10.44 / p99 17.21 ms, p99 range 16.23-18.18 ms; run-tagged CPU samples; table and error-bar chart | Same setup measured p50 5.97 ms the day before: sessions differ | Medians over repeated runs; compare modes within one session (documented) |
| Benchmark, sidecar and ambient modes | Same harness | Not possible here | - | - | Needs Istio images | Run `ISTIO_PROFILE=ambient make istio && make bench` |
| Mesh end-to-end | `scripts/e2e-mesh-test.sh`: sidecars, canary 0/100/50, STRICT mTLS, authorization, retries during a bad canary | Written, not executed | - | - | Needs Istio | Runs in the CI `e2e-mesh` job and with `make e2e` |
| Ingress gateway, tracing, dashboards, fault injection | Manual demo steps (README) | Not possible here | - | - | Needs Istio and addon images | Verify on a laptop before the demo |
| kind cluster | `scripts/cluster-up.sh` (kind) | Not possible here | - | - | kind node image is on Docker Hub | Runs in CI and on laptops |
| CI workflow | actionlint 1.7.12; every download URL used by CI and scripts fetched (10 release assets) | Executed (static only; the workflow has not run on GitHub) | 22 Nov | Clean; 10/10 URLs resolve | `actions/checkout@v4` and `setup-python@v5` target Node 20, which GitHub removed from its runners on 23 Sep 2026. First pass: the e2e job wrote to `/usr/local/bin` (needs sudo on runners) | Upgraded to `@v7` (Node 24); actionlint added to CI; tools go to `$HOME/bin` |
| Free cloud VM | k3s path on Oracle/Azure | Not possible here | - | - | No cloud account in the sandbox; the k3s installer's "stable" channel moves over time | k3s path exercised in the sandbox; VM installs pinned with `K3S_VERSION` |

**Totals executed in the second pass:** 101 automated Python tests (93 unit + 8 integration), 16 smoke checks (8 on Compose, 8 on k3s) plus 16 extra runtime checks (10 on Compose, 6 on k3s: validation, persistence, hardening, v2), 42 schema validations, 6 Markdown files and 9 diagrams checked with 3 negative controls, 1 benchmark run with 2 repetitions, 10 download URLs. First-pass results that were not re-run (autoscaling, load-test scripts, canary tooling, API-server dry runs) are dated 21 Nov above; the files they test have not changed since.

## Version and compatibility checks (second pass)

| Claim in the project | Checked against | Result |
|---|---|---|
| Istio 1.31 supports Kubernetes 1.32-1.37 (kind node 1.37.0, k3s 1.36) | istio.io supported-releases page | Confirmed; 1.31.4 has no known CVEs; 1.31 supported until about Mar 2027. Istio 1.32.0 (9 Nov 2026) also exists |
| kind v0.33.0 default node image `v1.37.0@sha256:a1ed56...` | kind source at tag v0.33.0 | Digest matches |
| Latest releases: k6 v2.4.0, metrics-server v0.9.1, kubeconform v0.8.0, hadolint v2.15.1, kind v0.33.0 | Git tags of each project | All are the latest |
| `telemetry.yaml` uses the built-in `envoy` access-log provider while `istio-config.yaml` adds a custom `jaeger` provider | Istio 1.31.4 source (`pkg/config/mesh/mesh.go`) | Custom providers are merged with the defaults, so `envoy` still exists |
| Jaeger addon is 2.17.0 and accepts OTLP gRPC on 4317 | Istio 1.31.4 `samples/addons/jaeger.yaml` | Confirmed (`jaeger-collector` service, port `grpc-otel` 4317) |
| GitHub Actions versions | GitHub changelog; action release notes | Node 20 removed 23 Sep 2026; upgraded to `checkout@v7`, `setup-python@v7` (no input changes affecting this workflow) |

## Results to record after running on a laptop or in CI

Fill these in when the mesh runs (they are what the evaluators will ask about):

| Check | Command | Expected | Your result |
|---|---|---|---|
| Sidecars | `kubectl -n mesh-demo get pods` | all `2/2` | |
| Canary 10% | `make canary W=10 && make split N=500` | v2 ≈ 10% (roughly 7-13%) | |
| mTLS | `make e2e` step 4 | `CONN ...` (refused) | |
| Authorization | `make e2e` step 5 | frontend → database `403`, backend → database `200` | |
| Retries | `make e2e` step 6 | errors ≤ 30 of 200 (≈ 3% expected) | |
| Trace | Jaeger, service `frontend.mesh-demo` | spans from frontend, backend, database in one trace | |
| Benchmark | `make bench` | table with none / sidecar / ambient, 3 runs each | |

## How to run the tests

```bash
make venv && make test        # unit + integration
make docs-check               # links, anchors, Mermaid diagrams
make validate                 # everything that needs no cluster
make compose-up               # containers + smoke test
make up && make e2e           # full mesh end-to-end on kind
```
