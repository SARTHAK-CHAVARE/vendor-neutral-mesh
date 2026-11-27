# Improvement report

Covers the audit of the original AWS recipe, the free alternatives evaluated, every improvement with its justification, the key decisions, and the final report. Section 6 covers the second pass (22 November 2026): an audit of the completed project, its fixes and a re-run of every executable check.

Original: [mzazon/cloud-projects, aws/eks-app-mesh-microservices](https://github.com/mzazon/cloud-projects/tree/main/aws/eks-app-mesh-microservices): a Markdown recipe (1,263 lines) plus CloudFormation, Terraform, CDK (Python and TypeScript) and Bash deploy/destroy scripts (about 5,900 lines of infrastructure code).

---

## 1. Original status vs final status

| Area | Original | Final |
|---|---|---|
| Can it run today? | No. AWS discontinued App Mesh on 30 Sep 2026; its console and resources are no longer accessible. | Yes, on any laptop with Docker, a free VM, or GitHub Actions |
| Application | Frontend and backend crash on start (`ImportError`, executed). Database is a hard-coded stub on port 5432. Errors returned as HTTP 200. | Three working services, real status codes, timeouts, strict validation, SQLite on a persistent volume, 101 passing tests |
| Canary release | Configured 90/10, but traffic would follow pod counts (about 75/25) and likely bypassed the router | Istio subsets + weights; tooling to set, verify, break and roll back |
| Security | Public EKS endpoint (`0.0.0.0/0`), all egress allowed, full-access IAM policies, root containers | STRICT mTLS, deny-by-default authorization, registered-only egress, non-root read-only containers, no credentials |
| Observability | X-Ray "enable" step most likely has no effect; CloudWatch (paid) | Prometheus, Grafana, Jaeger, Kiali; trace headers propagated (tested) |
| Infrastructure code | CloudFormation fails validation (cfn-lint, executed); Kubernetes version differs between files (1.31 vs 1.28) | Kustomize + Istio manifests validated against real schemas and a real API server |
| Cost | About $0.46-0.96 per hour on AWS; about $335-700 per month if left running | ₹0 |
| Tests and CI | None | Unit, integration, smoke, mesh e2e, load tests, benchmark with repeated runs, documentation checks; GitHub Actions (Node 24 actions) |
| Documentation | Recipe walkthrough | README, full documentation with 9 diagrams (links and diagrams checked automatically), test report, this report |

## 2. Paid components and free alternatives

AWS prices are list prices in us-east-1 (sources at the end). "₹0" assumes your own laptop, a free-tier VM, or public-repository GitHub Actions.

| Existing component | Proposed alternative | Cost | Advantages | Limitations | Decision |
|---|---|---|---|---|---|
| Amazon EKS control plane | **kind** (laptop) / **k3s** (VM) | AWS: $0.10/h standard, $0.60/h extended support → **₹0** | Real Kubernetes; no account; same manifests on both | Single node; you operate it yourself; no managed upgrades | **Replace** |
| EC2 worker nodes (3 × m5.large) | Your laptop, or a free VM (Oracle Always Free Arm: now 2 OCPU / 12 GB) | AWS: $0.096/h each → **₹0** | No bill, no teardown risk | Laptop RAM (8 GB for the full stack); Oracle free tier needs a card, was halved in Aug 2026, Arm only, capacity sometimes unavailable | **Replace** |
| AWS App Mesh (+ controller) | **Istio 1.31** (Apache-2.0) | App Mesh had no fee but needed paid compute; now discontinued → **₹0** | Open standards (Envoy, SPIFFE, OpenTelemetry); stable open-source releases; sidecar + ambient modes; very large community | More components to run (istiod ~256 MB request); learning curve | **Replace** (alternatives: Linkerd: lighter, but open-source *stable* artifacts stopped in 2024; Cilium mesh: needs a CNI change; VPC Lattice: paid AWS service) |
| Application Load Balancer + AWS Load Balancer Controller | **Istio ingress gateway** (NodePort; k3s ServiceLB on a VM) | AWS: $0.0225/h + LCU usage → **₹0** | Same Envoy as the mesh; routing in the same config | No managed TLS certificates or WAF | **Replace** |
| NAT gateway (created by eksctl by default) | Not needed | AWS: $0.045/h + per-GB processing → **₹0** | Removes a cost that runs even when idle | - | **Remove** |
| Amazon ECR | **No registry** (`kind load`, `k3s ctr images import`); **GHCR** for remote clusters | AWS: per-GB storage + transfer → **₹0** | No account and no pull limits locally; GHCR free for public images | Private GHCR images count against GitHub storage quotas | **Replace** |
| Amazon CloudWatch / Container Insights | **Prometheus + Grafana** (Istio sample addons) | Usage-based → **₹0** | Ready Istio dashboards; works offline | Sample addons are not production-grade (no persistence, anonymous Grafana) | **Replace** |
| AWS X-Ray + daemon | **Jaeger** (OTLP) | Per-trace pricing → **₹0** | Standard OpenTelemetry protocol; no IAM | In-memory storage in the sample addon | **Replace** |
| App Mesh console | **Kiali** | - → **₹0** | Live graph, canary split and mTLS visible | Needs Prometheus | **Replace** |
| IAM roles for service accounts (IRSA) | Kubernetes ServiceAccounts + Istio SPIFFE identities | - → **₹0** | Identity used directly in authorization policies | Not usable for cloud APIs (none are used) | **Replace** |
| ACM Private CA (recipe's mTLS "challenge") | **istiod's built-in CA** | Paid monthly per CA → **₹0** | Automatic issue and rotation of workload certificates | Self-signed root; plug in an external CA for production | **Replace** |
| CodePipeline / CodeDeploy (recipe's "challenge") | **GitHub Actions** | Paid per pipeline → **₹0** for public repos | Runs a real kind + Istio e2e on each push | Private repos have a monthly minute quota | **Replace** |
| Flask development server | **Gunicorn** | Free → free | Multi-worker, production-grade | - | **Add** (Flask kept) |
| Hard-coded "database" stub | **SQLite on a PersistentVolumeClaim** | Free → free | Real persistence, no extra container | One replica; not highly available | **Replace** (PostgreSQL considered; future work) |
| CloudFormation / Terraform / CDK / eksctl scripts | Kustomize manifests + Bash scripts + `istioctl` | Free → free | One path that works on every free platform | No cloud provisioning (not needed) | **Replace** |
| Docker Desktop (on Windows/macOS) | Kept; Docker Engine on Linux | Free for personal and education use | Needed by kind | Licence terms for large companies | **Keep** |

**Components kept** because there was no benefit in replacing them: Python, Flask, the three-tier design, the sidecar model, Envoy (App Mesh also used Envoy), weighted canary routing.

## 3. Improvements

Complexity: **L** = under an hour, **M** = a few hours, **H** = a day or more.

### 3.1 Essential (needed for a complete, reliable project)

| # | Improvement | Problem it solves | Technical justification | Complexity | Impact | Status |
|---|---|---|---|---|---|---|
| E1 | Fix the Flask import | Apps crash on start | `requests` is a separate library; Flask exports `request` | L | App runs at all | Done, tested |
| E2 | Istio instead of App Mesh | Mesh discontinued; nothing can be deployed | Istio has the same concepts (Envoy sidecars, weighted routes) and is open source | M | Project is runnable and vendor-neutral | Done; validated, runtime in CI |
| E3 | Correct canary routing | 90/10 could not be achieved | DestinationRule subsets give Envoy per-version endpoints; weights apply per request | L | Canary demo is real | Done; validated, runtime in CI |
| E4 | Real HTTP status codes + timeouts | Retries and health checks blind to failures; hung calls | Envoy retries and outlier detection act on 5xx; timeouts bound waiting | L | Resilience features work | Done, tested |
| E5 | Local liveness/readiness endpoints | Cascading "unhealthy" when one tier fails | Readiness should reflect only the pod itself | L | Partial outages stay partial | Done, tested |
| E6 | Gunicorn, fixed image tags, `IfNotPresent` | Dev server in production; `:latest` forces pulls and breaks local images | Production server; reproducible deploys | L | Stable deploys on kind/k3s | Done, tested |
| E7 | Real data tier with validation | Stub stored nothing; no input checks | SQLite + PVC; integer cents; `BEGIN IMMEDIATE` seeding | M | Persistence and data integrity | Done, tested |
| E8 | Automated tests | None existed | Unit + integration + smoke + e2e | M | Changes can be checked in seconds | Done |
| E9 | Free local and VM cluster path with scripts | Only paid EKS supported | kind/k3s + idempotent scripts + Makefile | M | Anyone can run it for free | Done; k3s executed, kind in CI |
| E10 | Strict input validation (second pass) | `limit=abc` silently became 50; a NUL or a lone surrogate in a name returned HTTP 500; `1e2`, `1_000`, non-ASCII digits accepted as prices | Invalid input must fail with a `400` before it reaches the database; a 500 also counts against outlier detection and hides client errors | L | No crash on bad input; predictable prices | Done; 34 new tests; executed on Compose and k3s |
| E11 | Start-up-safe smoke test (second pass) | `make compose-up` failed all 8 checks on a fresh start; CI could hit the same race while the gateway receives routes | `docker compose up --wait`; bounded wait for a first `200` before checking | L | One-command setup and CI no longer depend on timing | Done; executed |

### 3.2 High-value

| # | Improvement | Problem it solves | Technical justification | Complexity | Impact | Status |
|---|---|---|---|---|---|---|
| H1 | Trace-header propagation | Jaeger would show disconnected spans | Envoy cannot link spans unless apps forward the trace headers | L | One trace per request | Done; propagation tested |
| H2 | Retries for GET only | Retried POST could duplicate data | Non-idempotent requests must not be retried | L | Safe resilience | Done; validated |
| H3 | Circuit breaking (outlier detection, connection pools) | Failing pod keeps receiving traffic | Envoy ejects a pod after consecutive 5xx | L | Faster recovery | Done; validated |
| H4 | STRICT mTLS + deny-by-default authorization + one identity per service | Any pod could call any service in plain text | Zero-trust: encrypt and authorise every hop | L-M | Covers the recipe's mTLS challenge for free | Done; validated, runtime in CI |
| H5 | `REGISTRY_ONLY` egress | Compromised pod could call the internet | Apps need no external calls | L | Smaller attack surface | Done; validated |
| H6 | Pod hardening | Containers ran as root with a writable filesystem | Non-root, read-only root, no capabilities, seccomp, no API token | L | Meets restricted-style practice (except Istio's init container) | Done; executed on Compose and k3s |
| H7 | Container-level HPA + PDBs | Sidecar CPU would distort scaling; drains could stop all pods | `ContainerResource` metric; `minAvailable: 1` | L | Correct autoscaling | Done; scaling executed (2 → 4) |
| H8 | Observability stack + telemetry config | Paid CloudWatch/X-Ray | Istio sample addons + Telemetry API | L | Free dashboards and traces | Done; runtime in CI/laptop |
| H9 | k6 load tests | No capacity data | Baseline, ramp and canary scripts | L | Unit IV capacity-planning evidence | Done; executed |
| H10 | Benchmark: none vs sidecar vs ambient | Mesh overhead unmeasured | Same app, fixed capacity, client outside the mesh, equal telemetry | M | The project's novelty | Harness done; "none" executed |
| H11 | CI with a real mesh e2e job | Manual checking only | GitHub Actions: validate + kind + Istio + e2e | L-M | Every push re-tests the mesh | Written; actionlint clean |
| H12 | Canary tooling | Hand-editing YAML during a demo | `canary.sh` with a guarded JSON patch, `verify-split.sh`, `break`/`fix` | L | Repeatable live demo | Done; executed against a real API server |
| H13 | Docker Compose dev stack | Kubernetes needed for every code change | Same images, hardened, with a v2 profile | L | Faster development | Done; executed |
| H14 | Repeated benchmark runs (second pass) | One 60 s run per mode is noisy (the same setup gave p50 5.97 ms and 8.09 ms on consecutive days) | `REPEATS` (default 3); medians per statistic, p99 range, pooled errors, error bars; summarizer unit-tested and backward compatible | L-M | Comparison that survives questions about noise | Done; executed with `REPEATS=2` |
| H15 | Documentation checks (second pass) | Broken links or a Mermaid typo would only show on GitHub | `check_links.py` (stdlib) + the real Mermaid parser, both with negative controls, in `validate.sh` and CI | L | Docs stay correct as they change | Done; executed |
| H16 | Node 24 GitHub Actions + actionlint in CI (second pass) | `checkout@v4`, `setup-python@v5` target Node 20, removed from runners on 23 Sep 2026 | Upgrade to `@v7`; lint the workflow on every push | L | CI keeps working | Done; actionlint clean |
| H17 | Pinned k3s version + `make reload` (second pass) | The k3s installer's channel moves; a re-imported image with the same tag is not picked up by running pods | `K3S_VERSION` (tested v1.36.6+k3s1); rebuild + load + restart in one command | L | Reproducible VM installs; no stale code in the cluster | Done; reload steps executed on k3s |

### 3.3 Optional (later)

| # | Improvement | Problem it solves | Complexity | Expected impact |
|---|---|---|---|---|
| O1 | Gateway API (`Gateway`, `HTTPRoute`) | Classic Istio APIs are not the future direction; ambient L7 routing needs waypoints with Gateway API | M | Up-to-date APIs; ambient L7 benchmark |
| O2 | Automated canary analysis (Argo Rollouts / Flagger) | Manual promote/rollback | M | Hands-off releases driven by metrics |
| O3 | PostgreSQL with an operator | Single-replica data tier | M-H | High availability |
| O4 | GitOps (Argo CD) | Imperative `kubectl apply` | M | Declarative, auditable deploys |
| O5 | HTTPS at the ingress (cert-manager), JWT auth, rate limiting | No TLS or user authentication at the edge | M | Internet-ready demo on a VM |
| O6 | NetworkPolicies | Only L7 policy today | L | Defence in depth |
| O7 | Multi-node kind cluster | Anti-affinity and node failure cannot be shown | L | Richer resilience demo |

## 4. Key technical decisions

1. **New repository, same architecture.** The recipe is a walkthrough plus AWS-only infrastructure code. Everything AWS-specific had to go, but the three services, sidecar model and canary design are kept, so this is a migration, not a new project.
2. **Keep Flask; add Gunicorn.** Targeted fixes over a rewrite (e.g. to FastAPI): the bugs were in imports, error handling and serving, not in the framework.
3. **Istio classic APIs over Gateway API (for now).** One-to-one mapping with App Mesh objects (table in PROJECT_DOCUMENTATION.md D.6), mature Kiali support, most learning material. Gateway API is listed as O1.
4. **Sidecar mode for the demo, ambient for the benchmark.** Sidecar mode is the most established; the ambient profile still supports sidecars, so one install serves the three-way benchmark.
5. **SQLite on a PVC.** Real persistence at near-zero memory cost; the single-replica limit is documented.
6. **No registry for local work.** `kind load` and `k3s ctr import` avoid Docker Hub limits and accounts; `imagePullPolicy: IfNotPresent` with fixed tags makes that reliable.
7. **Fixed namespace.** Authorization policies refer to `mesh-demo` by name; making it configurable would need templating for little benefit.

---

## 5. Final report

### 5.1 Original vs final project status
See section 1.

### 5.2 Features completed and bugs fixed
- Bugs fixed in the second pass: `limit` silently defaulting on bad input; HTTP 500 on a NUL or lone surrogate in a name; lenient price parsing; smoke test racing container start-up; Node 20 GitHub Actions (section 6).
- Bugs fixed: startup `ImportError`; ineffective canary split; App Mesh service-name mismatch; errors returned as 200; cascading health checks; missing timeouts; "enable tracing" step; dev server, `:latest`, root user, no probes; version drift; invalid CloudFormation (replaced); cost-estimate errors (corrected); fake permission check; open network and IAM defaults. Details: PROJECT_DOCUMENTATION.md H.2.
- Features completed: persistent catalogue with validation, add-product form, v2 feature behind a canary, failure injection, `/api/info`, canary/rollback tooling, autoscaling, zero-trust security, observability, load tests, benchmark, CI.

### 5.3 Architectural and code-level improvements
Section 3 (E1-E9, H1-H13).

### 5.4 Paid components replaced with free alternatives
Section 2: EKS, EC2, App Mesh, ALB, NAT gateway, ECR, CloudWatch, X-Ray, App Mesh console, IRSA, ACM Private CA, CodePipeline/CodeDeploy.

### 5.5 Tests executed and their actual results
[TEST_REPORT.md](TEST_REPORT.md). Executed here (second pass, 22 Nov): 101 Python tests passed (93 unit + 8 integration); docs check 0 broken links, 9/9 diagrams parse; Compose and k3s smoke tests 8/8 each, plus 16 extra runtime checks; benchmark harness with 2 repeated runs. First pass (21 Nov): 67 Python tests passed; 16/16 smoke checks (Compose + k3s); 42/42 manifests valid; Istio config accepted by `istioctl analyze` and a real API server, with negative controls; HPA scaled 2 → 4 under k6 load with 0 failures; benchmark "none" mode p50 5.97 ms / p99 11.02 ms at 50 req/s. **Not executed:** anything needing Istio at runtime (registries blocked in the sandbox). Run `make up && make e2e` or the CI job.

### 5.6 Files created, modified or removed

| Original file(s) | In this repository |
|---|---|
| Inline `app.py`/`Dockerfile`/`requirements.txt` for frontend, backend, database (in the recipe and `scripts/deploy.sh`) | **Modified and moved** to `services/<name>/`: fixed and extended, with Gunicorn config, `.dockerignore`, hardened Dockerfiles |
| App Mesh YAML (Mesh, VirtualNodes, VirtualServices, VirtualRouter) | **Replaced** by `istio/app/*.yaml` and `k8s/` |
| ALB Ingress + AWS Load Balancer Controller steps | **Replaced** by `istio/app/gateway.yaml` + `istio/install/istio-config.yaml` |
| X-Ray DaemonSet, tracing patch | **Replaced** by `istio/mesh/telemetry.yaml` + Jaeger addon |
| `code/cloudformation.yaml`, `code/terraform/*`, `code/cdk-python/*`, `code/cdk-typescript/*` | **Removed** (AWS-only, and the CloudFormation does not validate) |
| `code/scripts/deploy.sh`, `destroy.sh` | **Replaced** by `scripts/*.sh` + `Makefile` |
| `code/README.md`, recipe `.md` | **Replaced** by `README.md`, `PROJECT_DOCUMENTATION.md`, this report |
| - | **Created:** `k8s/`, `platform/`, `load-tests/`, `bench/`, `tests/`, `docker-compose.yml`, `.env.example`, `.github/workflows/ci.yml`, `TEST_REPORT.md`, `docs/evidence/`, `pyproject.toml`, `requirements-dev.txt`, `.shellcheckrc`, `.gitignore` |
| - | **Second pass, created:** `scripts/check-docs.sh`, `scripts/check_links.py`, `scripts/check-mermaid.mjs`, `tests/unit/test_summarize.py`, `docs/evidence/bench-none-repeats/`, `docs/evidence/bench-none-repeats-k3s.txt`, `docs/evidence/k3s-recheck-plain.txt` |
| - | **Second pass, modified:** `services/database/app.py`, `tests/unit/test_database.py`, `tests/helpers.py`, `bench/run-benchmark.sh`, `bench/summarize.py`, `scripts/smoke-test.sh`, `scripts/validate.sh`, `scripts/cluster-up.sh`, `scripts/lib/common.sh`, `Makefile`, `.env.example`, `.github/workflows/ci.yml`, all four Markdown documents, `docs/evidence/validate.txt`, `docs/evidence/smoke-compose.txt`. Nothing was removed. |

### 5.7 How to install and run
[README.md](README.md): `make up`, then open http://localhost:8080.

### 5.8 Remaining issues, constraints and future improvements
- Confirm the Istio runtime (mesh e2e, dashboards, benchmark sidecar/ambient) on a laptop or in CI before the demo, and record the results in TEST_REPORT.md. This is still the one unexecuted part: every container registry stayed blocked in the sandbox during both passes.
- Push the repository to GitHub so the CI workflow runs for the first time (it is linted, and all its download URLs resolve, but it has not executed on GitHub).
- Limitations: PROJECT_DOCUMENTATION.md H.5. Future work: section 3.3.

---

## 6. Second pass (22 November 2026)

**Method.** Read every source file, manifest, script and document against the actual implementation; probed the services with edge-case inputs; re-ran every check that can run in the sandbox (tests, lint, schema and Istio validation, image builds, Docker Compose, k3s deploy, persistence, benchmark); checked each version and compatibility claim against its primary source. Results are in [TEST_REPORT.md](TEST_REPORT.md), dated per pass.

**Findings and fixes**

| # | Finding | How it was found | Severity | Fix | Verified by |
|---|---|---|---|---|---|
| 1 | `GET /products?limit=abc` (also empty, `2.5`) silently used 50 | Edge-case probe | Low | Parse `limit` by hand; `400` unless 1-200 | 10 unit cases; in-cluster probe |
| 2 | NUL character in a name → HTTP 500 (SQLite `length()` stops at NUL, so the `CHECK` failed) | Edge-case probe | Medium | Reject control characters (`Cc`) with `400` | Unit cases; Compose and k3s probes |
| 3 | Lone surrogate in a name → HTTP 500 (cannot be encoded as UTF-8) | Edge-case probe | Medium | Reject lone surrogates (`Cs`) with `400` | Unit case |
| 4 | Text prices `1e2`, `1_000`, `١٢`, `१२` accepted by `Decimal()` | Edge-case probe | Low | Text prices must be ASCII digits with at most 2 decimals | 10 unit cases; Compose probes |
| 5 | `make compose-up` smoke test ran before the frontend listened: 8/8 checks failed on a fresh start | Re-running the Compose test | Medium (setup appears broken) | `docker compose up --wait`; smoke test waits for a first `200` | Compose and k3s smoke tests |
| 6 | CI used `actions/checkout@v4` and `setup-python@v5` (Node 20); GitHub removed Node 20 from runners on 23 Sep 2026 | Version check against GitHub's changelog | Medium (CI risk) | `@v7` (Node 24); actionlint added to CI | actionlint 1.7.12 |
| 7 | k3s installer's "stable" channel moves; a VM could get a Kubernetes version that the pinned Istio does not support | Version review | Low | `K3S_VERSION` (default v1.36.6+k3s1, the tested version) | shellcheck; documented |
| 8 | Same image tag: `make build load` does not update running pods | Re-deploying on k3s | Low (confusing) | `make reload` | Executed on k3s |
| 9 | One benchmark run per mode; the same setup gave p50 5.97 ms and 8.09 ms on consecutive days | Re-running the benchmark | Medium for the comparison's credibility | `REPEATS`, medians, p99 range, error bars; summarizer tests | Executed with `REPEATS=2` |
| 10 | Docs had no automatic check for links or diagrams | Review | Low | `check-docs.sh` (links, anchors, Mermaid parse) in `validate.sh` and CI | 9/9 diagrams; negative controls |

**Checked and found correct (no change needed):** Istio 1.31.4 supports Kubernetes 1.32-1.37 and has no known CVEs (1.32.0 exists; 1.31.4 stays pinned because everything was validated against it, and 1.31 is supported until about March 2027); kind v0.33.0's default node image digest matches; k6, metrics-server, kubeconform, hadolint and kind pins are the latest releases; the built-in `envoy` access-log provider survives custom providers (Istio source); the Jaeger addon accepts OTLP on 4317; all 10 release-asset URLs used by the scripts and CI resolve; the benchmark keeps L7 authorization policies out of ambient namespaces (they would fail closed without a waypoint), now documented as a limitation.

**Still not executed:** anything that needs Istio at runtime. Every container registry was still blocked in the second pass, so the mesh e2e test, dashboards, tracing and the sidecar/ambient benchmark must be run on a laptop (`make up && make e2e && make bench`) or by the CI job after pushing to GitHub.

---

## Sources

- [AWS App Mesh end-of-support notice](https://docs.aws.amazon.com/app-mesh/latest/userguide/concepts.html) and [access after 30 Sep 2026](https://docs.aws.amazon.com/app-mesh/latest/userguide/appmesh-integrations.html)
- [Amazon EKS pricing](https://aws.amazon.com/eks/pricing/)
- [EC2 m5.large on-demand price, us-east-1](https://instances.vantage.sh/aws/ec2/m5.large?region=us-east-1)
- [Elastic Load Balancing pricing](https://aws.amazon.com/elasticloadbalancing/pricing/)
- [Amazon VPC pricing (NAT gateway)](https://aws.amazon.com/vpc/pricing/)
- [Istio supported releases](https://istio.io/docs/releases/supported-releases/)
- [Linkerd releases (stable artifact policy)](https://linkerd.io/releases)
- [Oracle Always Free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/resourceref.htm), [report on the Aug 2026 reduction](https://linuxiac.com/oracle-quietly-cuts-free-tier-ampere-a1-resources-in-half/)
- Second pass: [GitHub: Node 20 is no longer available in GitHub Actions](https://github.blog/changelog/2026-09-23-node-20-is-no-longer-available-in-github-actions), [actions/checkout v7.0.0](https://github.com/actions/checkout/releases/tag/v7.0.0), [kind v0.33.0 default node image](https://github.com/kubernetes-sigs/kind/blob/v0.33.0/pkg/apis/config/defaults/image.go), [Istio 1.31.4 mesh-config defaults](https://github.com/istio/istio/blob/1.31.4/pkg/config/mesh/mesh.go), [Istio: migrate policies to ambient](https://istio.io/latest/docs/ambient/migrate/migrate-policies/)
