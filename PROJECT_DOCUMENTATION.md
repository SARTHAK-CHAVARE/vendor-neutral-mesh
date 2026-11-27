# Vendor-Neutral Service Mesh on Kubernetes

**Project documentation** · Cloud Computing (IS355TBD), Semester V, RV College of Engineering · November 2026

A three-tier microservices application (frontend, backend, data service) running on Kubernetes inside an Istio service mesh, with canary releases, retries, circuit breaking, mutual TLS, authorization policies, autoscaling, observability and a benchmark that measures what the mesh costs. Everything runs on free, open-source software, on a laptop or a free cloud VM.

It began as a rework of the AWS recipe *"EKS Microservices with App Mesh Service Mesh"* ([mzazon/cloud-projects](https://github.com/mzazon/cloud-projects/tree/main/aws/eks-app-mesh-microservices)). That recipe can no longer be run: AWS discontinued App Mesh on 30 September 2026. It also has bugs that stop it working even when App Mesh was available (section H.2).

> **What was verified, and where.** Every test and measurement in this document says how it was run. The build sandbox could run Docker and a real Kubernetes cluster (k3s 1.36), but could not download container images from Docker Hub, gcr.io, quay.io or ghcr.io. So the application, its containers, the Kubernetes manifests, autoscaling, persistence and the benchmark's no-mesh mode were **executed**. The Istio configuration was **validated** (schema checks, a real API server, `istioctl analyze`), but Istio itself was **not run**. `scripts/e2e-mesh-test.sh` and the CI workflow exist to run those checks on a machine with normal internet access. See [TEST_REPORT.md](TEST_REPORT.md).
>
> A second verification pass on 22 November 2026 re-ran every executable check, found and fixed five defects (four input-validation bugs and a start-up race in the smoke test), and checked every version and compatibility claim against its source (H.1).

---

## Contents

- [A. Project overview](#a-project-overview)
- [B. Technology stack](#b-technology-stack)
- [C. System architecture](#c-system-architecture)
- [D. Technical implementation](#d-technical-implementation)
- [E. Diagrams](#e-diagrams)
- [F. Installation and execution](#f-installation-and-execution)
- [G. Testing and results](#g-testing-and-results)
- [H. Improvements and future scope](#h-improvements-and-future-scope)
- [I. Project structure](#i-project-structure)
- [Sources](#sources)

---

## A. Project overview

### A.1 Name and purpose

**Vendor-Neutral Service Mesh on Kubernetes** (repository `vendor-neutral-mesh`). It shows how a service mesh manages the communication between microservices: routing, security and observability are handled by Envoy proxies, not by application code. It also measures how much that costs in latency and resources.

### A.2 Problem statement and motivation

1. **Vendor lock-in became an outage.** AWS discontinued App Mesh on 30 September 2026. After that date the App Mesh console and App Mesh resources are no longer accessible. Every architecture built on it, including the original recipe, has to migrate.
2. **The managed version costs money a student does not have.** The original needs an EKS cluster, three m5.large nodes, a load balancer and a NAT gateway. That costs roughly $0.46-$0.96 per hour, or about $335-$700 per month if someone forgets to delete it (section H.3).
3. **The recipe does not work as written.** Its frontend and backend crash on start-up, and its canary split could not have produced 90/10 (section H.2).
4. **Mesh overhead is rarely measured at small scale.** Teams adopt sidecars or the newer sidecar-less "ambient" mode without numbers for their own workload.

### A.3 Objectives

| # | Objective | Status |
|---|---|---|
| O1 | Rebuild the recipe's architecture on free, open-source components, runnable on a laptop | Done; app and Kubernetes layer executed, Istio layer validated |
| O2 | Fix the recipe's defects and make the app production-shaped (health checks, timeouts, real persistence, security) | Done and tested |
| O3 | Demonstrate canary release, retries, circuit breaking, mTLS, authorization, autoscaling, observability | Implemented; autoscaling executed; mesh features need Istio (CI / your laptop) |
| O4 | Quantify mesh overhead: no mesh vs sidecar vs ambient | Harness built, with repeated runs and medians; "no mesh" executed; mesh modes need Istio |
| O5 | Make it reproducible: one-command setup, tests, CI, documentation | Done; links, anchors and diagrams are checked automatically |

### A.4 Intended users

- The project team and evaluators for the Cloud Computing course: the demo, the viva and the report.
- Students learning Kubernetes and service meshes on a laptop without a cloud bill.
- Small teams evaluating Istio's data-plane modes for their own services.

### A.5 Key features

- **Three services**: Flask apps served by Gunicorn. The frontend renders the catalogue, the backend holds the business logic, and the data service owns a SQLite database on a persistent volume.
- **Canary releases**: backend v2 gets any share of traffic, from 0 to 100% (`scripts/canary.sh 10`). There is also a switch that simulates a bad release (`scripts/canary.sh break 0.3`).
- **Resilience**: retries for reads only, timeouts, connection pools and outlier detection (circuit breaking).
- **Zero-trust security**: STRICT mutual TLS, deny-by-default authorization policies and one identity per service. Workloads may only call services registered in the mesh.
- **Autoscaling**: HorizontalPodAutoscalers that measure only the app container's CPU, plus PodDisruptionBudgets.
- **Observability**: Prometheus, Grafana, Jaeger and Kiali, with tracing headers propagated by the apps so each request forms one trace.
- **Load testing and capacity planning**: k6 scripts for baseline, ramp-to-scale and canary-split tests.
- **Benchmark**: the same app and load in three data-plane modes, with latency and CPU/memory recorded.
- **Automation**: Make targets, idempotent scripts, Docker Compose for development, and GitHub Actions CI with a real kind + Istio end-to-end job.

### A.6 Expected outcomes

- A working demo: open `http://localhost:8080`, shift traffic to v2, and watch it in Kiali and Grafana.
- Evidence for the report: test results, an autoscaling timeline, a benchmark table, and a defect list for the original.
- A reusable pattern for running a mesh locally for free.

### A.7 Scope and limitations

- In scope: one cluster, one namespace, three services, HTTP traffic, Istio 1.31 in sidecar mode (ambient mode for the benchmark).
- Out of scope: multi-cluster, user authentication, HTTPS at the ingress, managed databases.
- The data tier is single-replica SQLite. It is real persistence, but not highly available (H.5).
- See H.5 for the full list of remaining limitations.

### A.8 How the project maps to the syllabus

| Unit | Syllabus topic | Where it appears |
|---|---|---|
| I | Service models (IaaS, PaaS, CaaS), open standards | Kubernetes as Container-as-a-Service; migration away from a proprietary mesh to open standards (Envoy xDS, SPIFFE, OpenTelemetry) |
| II | Cloud architecture, SOA, managing and monitoring services | Microservices as modern SOA; the mesh as the management layer; Kiali, Grafana, Jaeger |
| III | Web APIs, cloud storage, security | REST APIs between services; PersistentVolumeClaim storage; mTLS and authorization |
| IV | Virtualization, load balancing, capacity planning, scaling | Containers vs VMs; Envoy load balancing; k6 baseline metrics; HPA scaling timeline (G.4) |
| V | Development, troubleshooting, application management | Build, test, deploy and debug workflows; CI; troubleshooting guide (F.7) |

---

## B. Technology stack

### B.1 Technologies and why each is used

| Layer | Technology (version) | Why it is used |
|---|---|---|
| Language | Python 3.12 | Same language as the original recipe; readable for the team |
| Web framework | Flask 3.1.3 | Kept from the original (targeted fix, not a rewrite); small and well known |
| App server | Gunicorn 27.0.1 (gthread workers) | Replaces Flask's development server, which is not meant for production |
| HTTP client | requests 2.34.2 | Calls between services, with pooled connections and explicit timeouts |
| Database | SQLite (Python standard library) | Real persistence with no extra container; fits a single-replica data service |
| Containers | Docker, Docker Compose | Build images; run the stack without Kubernetes during development |
| Kubernetes (laptop) | kind v0.33.0 with Kubernetes 1.37.0 | Real Kubernetes in Docker on Windows (WSL2), macOS and Linux |
| Kubernetes (VM) | k3s v1.36.6+k3s1 (pinned in `K3S_VERSION`) | Lightweight single-binary Kubernetes for a free cloud VM; ships metrics-server |
| Manifests | Kustomize (built into kubectl) | Base + overlays (mesh / no mesh) without extra tools |
| Service mesh | Istio 1.31.4 (Envoy data plane) | Fully open-source stable releases; sidecar and ambient modes; supports Kubernetes 1.32-1.37. 1.31.4 has no known CVEs and is supported until about March 2027. Istio 1.32.0 (9 Nov 2026) is the newer option; 1.31.4 stays pinned because everything here was validated against it |
| Metrics | Prometheus (Istio sample addon) | Scrapes Envoy metrics; feeds Grafana and Kiali |
| Dashboards | Grafana (Istio sample addon) | Ready-made Istio mesh, service and workload dashboards |
| Tracing | Jaeger 2.17.0 (Istio sample addon, OTLP) | Distributed traces of each request across services |
| Mesh console | Kiali (Istio sample addon) | Live service graph; shows the canary split and mTLS |
| Autoscaling | metrics-server v0.9.1 + HorizontalPodAutoscaler | CPU-based scaling |
| Load testing | k6 v2.4.0 | Scriptable load tests, also run inside the cluster for the benchmark |
| Testing and linting | pytest 9.2.0, responses 0.26.3, ruff 0.17.6, ShellCheck, hadolint v2.15.1, kubeconform v0.8.0, actionlint 1.7.12 | Unit and integration tests; Python, shell, Dockerfile, manifest and workflow checks |
| Documentation checks | Mermaid 11.17.2 + jsdom 26.1.0 (Node.js), `scripts/check_links.py` (Python standard library) | Every diagram parses; every relative link and `#anchor` resolves |
| CI | GitHub Actions (`actions/checkout@v7`, `actions/setup-python@v7`) | Free for public repositories; runs validation and a kind + Istio end-to-end job. The v7 actions run on Node 24, which GitHub Actions has required since Node 20 was removed on 23 Sep 2026 |

### B.2 Free alternatives considered

| Need | Chosen | Alternatives considered | Why the choice |
|---|---|---|---|
| Service mesh | Istio | Linkerd; Cilium service mesh; Amazon VPC Lattice | Linkerd is lighter, but since February 2024 the project no longer publishes open-source *stable* release artifacts: stable builds come from Buoyant's enterprise distribution, and edge builds stay open source. Cilium would mean replacing the cluster's network plugin. VPC Lattice is AWS's suggested App Mesh successor for EKS, but it is a paid AWS service. Istio has open-source stable releases, ambient mode for the benchmark, and the API closest to App Mesh's (mapping table in D.6). |
| Local cluster | kind | minikube, k3d, Docker Desktop's Kubernetes | kind runs anywhere Docker runs, is a platform Istio documents for local clusters, and loads local images without a registry |
| VM cluster | k3s | kubeadm, MicroK8s | Single binary, low memory, metrics-server and storage built in |
| Data tier | SQLite on a PVC | PostgreSQL (e.g. CloudNativePG), the original's fake stub | Real, persistent and simple. PostgreSQL would add about 200+ MB of RAM and an operator; it is listed as future work. The stub stored nothing. |
| App server | Gunicorn | uWSGI, Waitress | Most common for Flask; simple config file |
| Image registry | None locally (`kind load`, `k3s ctr import`); GHCR for remote | Docker Hub, ECR | No account, no pulls, no rate limits for local work; GHCR is free for public images |
| Observability | Self-hosted Prometheus, Grafana, Jaeger, Kiali | Grafana Cloud free tier | Self-hosted has no account, no limits, and works offline |
| CI | GitHub Actions | GitLab CI, Jenkins | Free for public repos; the team already uses GitHub |

### B.3 Final choices and justification

The stack keeps the original's architecture: three tiers, sidecar proxies, weighted routing, an ingress entry point, tracing and metrics. Each AWS-specific part is replaced by its open-source counterpart (full table in [IMPROVEMENT_REPORT.md](IMPROVEMENT_REPORT.md#2-paid-components-and-free-alternatives)). Python and Flask are kept so the application changes stay targeted fixes, not a rewrite.

---

## C. System architecture

### C.1 High-level architecture (implemented)

```mermaid
flowchart LR
    client(["Browser / k6 / curl"])
    subgraph cluster["Kubernetes cluster: kind on a laptop, or k3s on a VM"]
        subgraph sys["namespace: istio-system"]
            istiod["istiod<br/>config (xDS), certificates,<br/>sidecar injection"]
            gw["istio-ingressgateway<br/>Envoy, NodePort 30080"]
            prom["Prometheus"]
            graf["Grafana"]
            kiali["Kiali"]
            jaeger["Jaeger"]
        end
        subgraph app["namespace: mesh-demo (istio-injection=enabled)"]
            fe["frontend<br/>Deployment, 2-5 pods (HPA)"]
            be1["backend-v1<br/>Deployment, 2-6 pods (HPA)"]
            be2["backend-v2 (canary)<br/>Deployment, 1 pod"]
            db["database<br/>StatefulSet, 1 pod"]
            pvc[("PVC data-database-0<br/>1 Gi, SQLite file")]
        end
    end
    client -- "HTTP, localhost:8080" --> gw
    gw -- "mTLS" --> fe
    fe -- "mTLS, weight 100% by default" --> be1
    fe -. "mTLS, canary weight" .-> be2
    be1 -- "mTLS" --> db
    be2 -- "mTLS" --> db
    db --- pvc
    istiod -. "routes, policies, certificates" .-> gw
    istiod -. "routes, policies, certificates" .-> app
    prom -. "scrapes Envoy metrics" .-> app
    app -. "trace spans (OTLP)" .-> jaeger
    graf --> prom
    kiali --> prom
```

Every pod in `mesh-demo` holds the app container plus an injected `istio-proxy` (Envoy) container. All arrows between pods are Envoy-to-Envoy connections using mutual TLS. The apps themselves only speak plain HTTP to `http://backend:8080` and `http://database:8080`.

### C.2 Components and responsibilities

| Component | Kind | Responsibility |
|---|---|---|
| frontend | Deployment + Service `frontend:8080` + HPA + PDB | Renders the catalogue page, accepts the add-product form, exposes `/api/info` (which versions and pods served the request) |
| backend-v1 / backend-v2 | Two Deployments + one Service `backend:8080` + HPA (v1) + PDB (v1) | Business logic: lists and creates products by calling the data service; v2 adds a price summary; optional injected failures |
| database | StatefulSet + Service `database:8080` + PVC | Owns the SQLite database: schema, seed data, validation, persistence |
| istiod | Istio control plane | Pushes routes and policies to every Envoy (xDS), issues workload certificates, injects sidecars |
| istio-ingressgateway | Envoy at the cluster edge | Single entry point (replaces the AWS ALB) |
| Gateway, VirtualServices, DestinationRules | Istio config (`istio/app/`) | Ingress routing, canary weights, retries, timeouts, connection pools, outlier detection |
| PeerAuthentication, AuthorizationPolicies | Istio config (`istio/app/security.yaml`) | STRICT mTLS; deny-by-default; tier-to-tier allow rules |
| Telemetry | Istio config (`istio/mesh/telemetry.yaml`) | 100% trace sampling to Jaeger; Envoy access logs |
| Prometheus, Grafana, Jaeger, Kiali | Istio sample addons | Metrics, dashboards, traces, service graph |
| metrics-server | kube-system | CPU and memory metrics for the HPAs and `kubectl top` |

### C.3 Communication between modules

| From | To | Protocol / port | Identity checked | Rule |
|---|---|---|---|---|
| Client | ingress gateway | HTTP, host 127.0.0.1:8080 → NodePort 30080 → 8080 | none (public entry) | Gateway `mesh-demo-gateway`, port 80, any host |
| Ingress gateway | frontend | HTTP over mTLS, 8080 | `istio-system/sa/istio-ingressgateway-service-account` | AuthorizationPolicy `frontend-allow-ingress`: GET, HEAD, POST |
| frontend | backend | HTTP over mTLS, 8080 | `mesh-demo/sa/frontend` | `backend-allow-frontend`: GET, POST on `/api/*`; VirtualService `backend` splits v1/v2 |
| backend | database | HTTP over mTLS, 8080 | `mesh-demo/sa/backend` | `database-allow-backend`: GET, POST on `/products`, `/products/*`, `/query` |
| Every sidecar | istiod | gRPC (xDS), 15012 | workload certificate | configuration and certificate rotation |
| Prometheus | every sidecar | HTTP, 15020 (merged metrics) | none (scrape port is not intercepted) | Prometheus scrape config from the addon |
| Every sidecar | Jaeger collector | OTLP gRPC, 4317 | none | `meshConfig.extensionProviders.jaeger` + Telemetry |

### C.4 Data flow and processing pipeline

```mermaid
flowchart TD
    A["Browser submits name + price<br/>(form POST /products)"] --> B["frontend: forwards JSON to backend<br/>POST /api/products"]
    B --> C{"backend: body is a JSON object?"}
    C -- "no" --> C1["400 to frontend"]
    C -- "yes" --> D["database: POST /products"]
    D --> E{"validate:<br/>name 1-100 chars, no control characters;<br/>price a number or text like 12.50,<br/>0 < price <= 1,000,000,<br/>at most 2 decimals"}
    E -- "invalid" --> E1["400 + list of errors"]
    E -- "valid" --> F["INSERT INTO products<br/>(name, price_cents)"]
    F --> G[("SQLite file /data/catalog.db<br/>on the PersistentVolume")]
    F --> H["201 Created + Location header"]
    H --> I["frontend: 303 redirect to /?added=1<br/>(Post/Redirect/Get)"]
    E1 --> J["frontend: re-renders the form with<br/>the errors and the typed values (400)"]
    C1 --> J
    I --> K["Browser GET / : frontend -> backend GET /api/products<br/>-> database GET /products -> rows rendered<br/>(names HTML-escaped)"]
    G --> K
```

Prices are stored as integer cents (`price_cents`) to avoid floating-point rounding, and converted to a decimal number only in API responses.

### C.5 External integrations and dependencies

The running system has **no external runtime dependencies**: no cloud APIs, no credentials, and egress is limited to registered services (`REGISTRY_ONLY`). Setup downloads these, all free:

| What | From | When |
|---|---|---|
| Base image `python:3.12-slim`, kind node image, Istio and addon images, `grafana/k6` | Docker Hub, gcr.io, quay.io and similar | Image builds and cluster start-up |
| istioctl + Istio samples (`istio-1.31.4-*.tar.gz`) | GitHub releases | `scripts/install-istio.sh` |
| metrics-server manifest | GitHub releases | `scripts/cluster-up.sh` (kind only) |
| Python packages | PyPI | Image builds, `make venv` |
| k3s | get.k3s.io (GitHub releases) | `scripts/cluster-up.sh` with `CLUSTER_TYPE=k3s` |

---

## D. Technical implementation

### D.1 Frontend (`services/frontend/app.py`)

- `create_app(config)` application factory, used by Gunicorn (`app:create_app()`) and the tests.
- `GET /` renders `templates/index.html` with the product list and four "served by" boxes: frontend pod, backend version, backend pod, data-service pod. The v2 box is highlighted, so canary traffic is visible in the browser.
- `POST /products` forwards the form to the backend. On `201` it redirects with `303` (Post/Redirect/Get, so refreshing does not resubmit). On `4xx` it re-renders the form with the errors and the typed values (`400`). If the backend is unreachable it answers `503`, and `502` for other backend errors.
- `GET /api/info` returns JSON (`frontend_pod`, `backend_version`, `backend_pod`, `product_count`, `has_summary`), used by `verify-split.sh`, k6 and the e2e tests.
- Security: Jinja2 auto-escaping (tested with a `<script>` product name), `Content-Security-Policy: default-src 'self'`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, request body limit 16 KiB.

### D.2 Backend (`services/backend/app.py`)

- `GET /api/products` (and the legacy `GET /api/data`) calls the data service, then adds `version`, `pod` and `database_pod`. When `VERSION=v2` it adds `summary` (count, average, minimum and maximum price): the "new feature" being canaried.
- `POST /api/products` checks the body is a JSON object, forwards it, and passes `201`/`4xx` through unchanged.
- Error mapping: database unreachable or timed out → `503`; database `5xx` or a malformed answer → `502`. Returning real error codes (the original returned `200` with an error string) is what lets mesh retries and outlier detection work.
- `FAILURE_RATE` (0.0-1.0) makes that share of `/api/*` requests fail with `500` before any database call. Used to demonstrate a bad canary and its rollback.
- Response headers `X-Backend-Version` and `X-Backend-Pod`.
- Readiness (`/readyz`) checks only this process, not the database. A database blip must not take every backend pod out of service (integration test `test_database_outage_is_handled_gracefully`).

### D.3 Data service (`services/database/app.py`)

**Schema** (created on start-up, idempotent):

```sql
CREATE TABLE IF NOT EXISTS products (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL CHECK (length(name) BETWEEN 1 AND 100),
    price_cents INTEGER NOT NULL CHECK (price_cents > 0),
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
```

```mermaid
erDiagram
    PRODUCTS {
        INTEGER id PK "AUTOINCREMENT"
        TEXT name "1-100 characters"
        INTEGER price_cents "greater than 0"
        TEXT created_at "UTC ISO-8601, default now"
    }
```

The data model has one entity. There are no relationships to draw; future entities are listed in H.6.

- **Seeding:** five sample products, including the original recipe's "Product A" (29.99) and "Product B" (39.99), inserted only when the table is empty (`SEED_DATA=true`).
- **Concurrency:** two Gunicorn workers start at the same time. Initialisation runs inside `BEGIN IMMEDIATE`, which takes SQLite's write lock, so check-then-seed happens once. A test starts four processes at once to prove it. WAL journal mode lets reads proceed during writes. Each request opens and closes its own connection.
- **Validation** (`validate_product`): `name` is a non-empty string of at most 100 characters after trimming, with no control characters or lone surrogates (Unicode categories `Cc`/`Cs`). `price` is a JSON number, or text of ASCII digits with at most 2 decimals (`12`, `12.50`); text such as `1e2`, `1_000`, `12,50` or non-ASCII digits (`١٢`, `१२`) is refused. It must be greater than 0 and at most 1,000,000, and is parsed with `Decimal` (no float rounding). Booleans are rejected. Tests: 26 rejected inputs, 6 accepted prices, Unicode names kept.
- **Why the stricter rules (second pass):** a NUL character made SQLite's `CHECK (length(name) ...)` fail, because `length()` stops counting at a NUL; a lone surrogate could not be encoded as UTF-8. Both reached the database and returned HTTP 500 instead of a 400. `Decimal()` alone also accepted exponents, underscores and non-ASCII digits.
- **`limit`** must be a whole number from 1 to 200 (10 rejected forms are tested). Before the second pass, text such as `abc`, an empty value or `2.5` silently fell back to 50, because `request.args.get(type=int)` returns the default when conversion fails.
- **Endpoints:** `GET /products?limit=1..200`, `GET /products/<id>`, `POST /products`, legacy `GET /query`, `GET /healthz`, `GET /readyz` (runs `SELECT` against the table; `503` if it fails).

### D.4 API reference

| Service | Method and path | Purpose | Success | Errors |
|---|---|---|---|---|
| frontend | `GET /` | Catalogue page | 200 HTML | 502/503 page if backend fails |
| frontend | `POST /products` (form) | Add product | 303 → `/?added=1` | 400 (validation), 502, 503 |
| frontend | `GET /api/info` | Which versions and pods served the request | 200 JSON | 502/503 JSON |
| frontend | `GET /static/style.css` | Stylesheet | 200 | - |
| backend | `GET /api/products`, `GET /api/data` | Product list (+ summary on v2) | 200 JSON | 500 (injected), 502, 503 |
| backend | `POST /api/products` | Create (validated by data service) | 201 | 400, 502, 503 |
| database | `GET /products?limit=` | List | 200 | 400 (limit) |
| database | `GET /products/<id>` | One product | 200 | 404 |
| database | `POST /products` | Create | 201 + `Location` | 400, 413, 415 |
| database | `GET /query` | Legacy shape `{"records": [...]}` | 200 | - |
| all | `GET /healthz`, `GET /readyz` | Liveness, readiness | 200 | 503 (database readiness) |

### D.5 Kubernetes layer (`k8s/`)

- **Base** (`k8s/base/`): namespace, three ServiceAccounts (`automountServiceAccountToken: false`), Deployments for frontend, backend-v1 and backend-v2, the database StatefulSet with a 1 Gi `volumeClaimTemplate`, three ClusterIP Services (port name `http`, `appProtocol: http`, so Istio detects HTTP), two HPAs and two PDBs.
- **Labels:** `app` and `version` on every pod. Istio subsets, telemetry and Kiali use them.
- **Pod hardening:** `runAsNonRoot`, UID/GID 10001, `seccompProfile: RuntimeDefault`, `allowPrivilegeEscalation: false`, `readOnlyRootFilesystem: true` (Gunicorn's heartbeat file goes to `/dev/shm`), all Linux capabilities dropped, `fsGroup: 10001` for the volume.
- **Probes:** readiness `/readyz` every 5 s; liveness `/healthz` every 10 s after 10 s.
- **Resources:** requests 100m CPU / 96 Mi; limits 500m / 256 Mi.
- **Autoscaling:** HPA `type: ContainerResource` targets 60% of the *app container's* CPU request. Envoy's CPU is excluded, so the sidecar does not distort scaling. The Kubernetes formula is `desiredReplicas = ceil(currentReplicas × currentUtilization / target)`, with a 10% tolerance band. HPA-managed Deployments deliberately have no `replicas:` field, so re-applying manifests does not fight the autoscaler.
- **Overlays:** `overlays/istio` adds `istio-injection=enabled` and the Istio config. `overlays/plain` is the same app with no mesh, with backend-v2 scaled to 0, because without a mesh Kubernetes cannot split traffic by percentage (G.4).

### D.6 Istio layer (`istio/`)

**Installation** (`istio/install/istio-config.yaml`, applied by `istioctl install`):

- `profile: default` (istiod + ingress gateway). The benchmark adds `--set profile=ambient` (adds `istio-cni-node` and `ztunnel` DaemonSets). On k3s it adds `--set values.global.platform=k3s` (k3s's CNI paths). All three renderings were generated with `istioctl manifest generate`.
- `outboundTrafficPolicy: REGISTRY_ONLY`: pods may only call services Istio knows about (the original used App Mesh's `ALLOW_ALL`).
- `holdApplicationUntilProxyStarts: true`: the app starts after Envoy is ready, so its first calls do not fail.
- Tracing provider `jaeger` (OpenTelemetry, `jaeger-collector.istio-system:4317`).
- Ingress gateway as a NodePort on 30080, mapped by kind to `127.0.0.1:8080` (not exposed to the local network).
- Small sidecar requests (20m CPU / 48 Mi) so the demo fits in 8 GB of RAM.

**Traffic management** (`istio/app/traffic.yaml`):

- DestinationRule `backend`: subsets `v1` and `v2` select pods by the `version` label. Envoy receives each subset's pod IPs from istiod, which is why weights are exact per request, unlike the original's DNS-based split (H.2).
- VirtualService `backend` has two routes:
  - `reads` (GET): weights v1/v2, timeout 10 s, retries `attempts: 3, perTryTimeout: 3s, retryOn: 5xx,gateway-error,connect-failure,reset`.
  - `writes` (everything else): same weights, timeout 10 s, `retries.attempts: 0`. A retried POST could create the same product twice, so writes are never retried.
- **Retry arithmetic:** a v2 pod failing a fraction *p* of requests makes a GET fail only if all 4 attempts fail, with probability *p*⁴. A retry stays on the subset Envoy first picked. At *p* = 0.5 with half the traffic on v2, about 25% of requests would fail without retries and about 0.5 × 0.5⁴ ≈ 3% with them. `scripts/e2e-mesh-test.sh` step 6 checks this.
- **Circuit breaking:** `outlierDetection` ejects a pod after 5 consecutive `5xx` for 30 s (at most 50% of pods). Connection pools cap concurrent connections (100) and pending requests (100).
- `canary.sh` changes the weights on the live cluster with a JSON patch. Six `test` operations make the patch refuse to run if the route layout ever changes, instead of editing the wrong route (verified, G.2).

**Security** (`istio/app/security.yaml`): `PeerAuthentication` STRICT, an empty `AuthorizationPolicy` (deny all), and three ALLOW policies keyed on SPIFFE identities from the ServiceAccounts (table C.3).

**Telemetry** (`istio/mesh/telemetry.yaml`): mesh-wide tracing at 100% to Jaeger, plus Envoy access logs. The apps forward the 12 tracing headers listed by Istio (`x-request-id`, `traceparent`, `tracestate`, the `x-b3-*` family, `b3` and others). Without that, Envoy produces disconnected spans. The integration test `test_request_id_reaches_the_database` proves a request ID sent to the frontend reaches the data service's access log.

**Experiment** (`istio/experiments/backend-fault-injection.yaml`): delays 50% of reads by 2 s and aborts 10% with `503` in the mesh itself, with no code change.

**Mapping from App Mesh:**

| AWS App Mesh object | Istio equivalent here |
|---|---|
| Mesh (+ namespace label, sidecar injector webhook) | Istio install + `istio-injection=enabled` namespace label |
| VirtualNode (one per version) | Deployment with `version` label + DestinationRule subset |
| VirtualRouter + Route (weights, retries) | VirtualService `backend` |
| VirtualService (name clients call) | Kubernetes Service `backend` |
| App Mesh controller | istiod |
| AWS Load Balancer Controller + ALB | istio-ingressgateway + Gateway + VirtualService `frontend-ingress` |
| X-Ray daemon | Jaeger collector (OTLP) |
| CloudWatch | Prometheus + Grafana |
| `egressFilter: ALLOW_ALL` | `outboundTrafficPolicy: REGISTRY_ONLY` |
| ACM Private CA for mTLS (the recipe's "challenge") | istiod's built-in CA + `PeerAuthentication: STRICT` |

### D.7 Automation (`scripts/`, `Makefile`)

| Script | What it does |
|---|---|
| `lib/common.sh` | Loads `.env`, defaults, logging, tool checks, rollout waits |
| `up.sh` | Cluster → build → load images → Istio → addons → deploy → smoke test |
| `cluster-up.sh` | Creates a kind cluster (plus metrics-server), installs or checks k3s, or uses the current context |
| `build-images.sh`, `load-images.sh` | Build the three images; load into kind/k3s, or push to a registry |
| `install-istio.sh` | Downloads pinned istioctl, runs `istioctl x precheck`, installs, applies telemetry |
| `install-addons.sh`, `dashboards.sh` | Install and open Prometheus, Grafana, Jaeger, Kiali (port-forward only) |
| `deploy.sh` | Applies the `istio` or `plain` overlay with image overrides; checks every pod has a sidecar |
| `canary.sh` | `<0-100>`, `status`, `rollback`, `break <rate>`, `fix` |
| `verify-split.sh` | Sends N requests and counts v1/v2/errors |
| `smoke-test.sh` | Waits (up to 90 s, `SMOKE_WAIT`) for a first `200` from `/healthz`, then runs 8 end-to-end checks against any deployment |
| `e2e-mesh-test.sh` | Mesh checks: sidecars, canary 0/100/50, mTLS, authorization, retries |
| `validate.sh` | All checks that need no cluster |
| `check-docs.sh` (+ `check_links.py`, `check-mermaid.mjs`) | Every relative link and `#anchor` in the Markdown files resolves; every Mermaid diagram parses with the real Mermaid parser (pinned 11.17.2, installed into `.tools/` on first use); a broken diagram is checked as a negative control |
| `teardown.sh` | Deletes the kind cluster, or removes everything the project installed |

All scripts use `set -euo pipefail`, are idempotent, and pass ShellCheck. `make reload` rebuilds and loads the images, then restarts the pods: needed after a code change because the image tag stays `1.0.0` and running pods keep the image they started with.

### D.8 Benchmark method (`bench/`)

`bench/run-benchmark.sh` deploys the same app into `bench-none`, `bench-sidecar` and `bench-ambient` (namespace labels select the data plane). Each run uses fixed capacity: HPAs removed, 2 frontend and 2 backend pods. Tracing and access logs are switched off in both mesh namespaces so they carry the same telemetry cost. A k6 Job inside the cluster sends a constant arrival rate (default 50 req/s) to `http://frontend:8080/api/info`, which goes frontend → backend → database. A 15 s warm-up is excluded. The k6 pod stays outside the mesh in every mode, so only the three-service chain changes between runs. `kubectl top` samples app and mesh CPU and memory every 10 s (sidecars or ztunnel). Each mode runs `REPEATS` times (default 3), back to back. `bench/summarize.py` reports the **median** of each latency statistic across runs, the p99 range (lowest and highest run) and errors pooled over all runs, with percentage changes against "none", plus a chart with min-max error bars. Modes run one after another, so compare modes from the same session on the same machine. For extra robustness, run the benchmark a second time with `MODES` in reverse order. The summarizer is unit-tested (6 tests) and still reads single-run results from before `REPEATS` existed.

### D.9 Configuration and environment variables

Application settings (set in the manifests):

| Variable | Service | Default | Meaning |
|---|---|---|---|
| `BACKEND_URL` | frontend | `http://backend:8080` | Backend base URL |
| `DATABASE_URL` | backend | `http://database:8080` | Data service base URL |
| `VERSION` | backend | `v1` | `v2` enables the price summary |
| `FAILURE_RATE` | backend | `0` | Share of `/api/*` requests that fail (demo) |
| `CONNECT_TIMEOUT_SECONDS`, `READ_TIMEOUT_SECONDS` | frontend, backend | 2, 8 (frontend) / 2, 5 (backend) | Outbound call timeouts |
| `DB_PATH` | database | `/data/catalog.db` | SQLite file location |
| `SEED_DATA` | database | `true` | Insert sample products into an empty table |
| `POD_NAME` | all | pod name (Downward API) | Shown in responses |
| `PORT`, `GUNICORN_WORKERS`, `GUNICORN_THREADS`, `GUNICORN_TIMEOUT`, `LOG_LEVEL` | all | 8080, 2, 4, 30, info | Server settings |

Project settings (`.env`, all optional; template in [.env.example](.env.example)): `CLUSTER_TYPE`, `CLUSTER_NAME`, `KIND_NODE_IMAGE`, `INGRESS_HOST_PORT`, `K3S_VERSION`, `IMAGE_PREFIX`, `IMAGE_TAG`, `PYTHON_IMAGE`, `ISTIO_VERSION`, `ISTIO_PROFILE`, `COMPOSE_PORT`, `SMOKE_WAIT`, and the benchmark's `MODES`, `RATE`, `DURATION`, `WARMUP`, `REPEATS`, `K6_IMAGE`. The project needs **no secrets**. The namespace is fixed at `mesh-demo` because the authorization policies name it.

---

## E. Diagrams

All diagrams are Mermaid source in this file and show the implemented system. The one proposed design is labelled as such.

| # | Diagram | Location |
|---|---|---|
| 1 | System architecture | C.1 |
| 2 | Data flow (write and read path) | C.4 |
| 3 | Database ER diagram | D.3 |
| 4 | Read request with canary routing and retries (sequence) | E.1 |
| 5 | Deployment environments | E.2 |
| 6 | Canary release workflow (state) | E.3 |
| 7 | Setup and CI pipeline (workflow) | E.4 |
| 8 | Benchmark method | E.5 |
| 9 | Proposed future architecture (**not implemented**) | H.6 |

### E.1 Sequence: a read request during a canary

```mermaid
sequenceDiagram
    autonumber
    participant C as Client
    participant G as Ingress gateway (Envoy)
    participant FE as frontend + sidecar
    participant BE as backend v1 or v2 + sidecar
    participant DB as database + sidecar
    C->>G: GET /api/info
    G->>FE: mTLS, AuthorizationPolicy allows the gateway identity
    FE->>FE: app calls http://backend:8080/api/products (forwards x-request-id, traceparent)
    Note over FE: frontend sidecar picks subset v1 or v2<br/>using the VirtualService weights
    FE->>BE: mTLS
    alt backend returns 5xx (e.g. FAILURE_RATE on v2)
        BE-->>FE: 500
        FE->>BE: retry (up to 3, perTryTimeout 3s, same subset)
    end
    BE->>DB: GET /products (mTLS, only the backend identity is allowed)
    DB-->>BE: 200 rows
    BE-->>FE: 200 {version, pod, products, summary on v2}
    FE-->>G: 200 {frontend_pod, backend_version, backend_pod}
    G-->>C: 200
    Note over G,DB: each sidecar reports a span to Jaeger and metrics to Prometheus
```

A `POST` follows the same path through the `writes` route, which has `retries.attempts: 0`.

### E.2 Deployment environments

```mermaid
flowchart TB
    subgraph laptop["Option A: laptop (Windows via WSL2, macOS, Linux)"]
        docker["Docker Desktop / Docker Engine"]
        subgraph kindnode["kind node container (Kubernetes 1.37.0)"]
            k1["Istio + addons + mesh-demo pods"]
        end
        docker --> kindnode
        browser["Browser at http://localhost:8080"] -- "127.0.0.1:8080 to NodePort 30080" --> kindnode
        images["Local images built by scripts/build-images.sh"] -- "kind load docker-image" --> kindnode
    end
    subgraph vm["Option B: free Linux VM, e.g. Oracle Always Free Arm (2 OCPU / 12 GB)"]
        k3s["k3s server (Traefik disabled)"]
        k2["Istio + addons + mesh-demo pods"]
        k3s --> k2
    end
    you["Your browser"] -- "http://VM-IP:30080 (open port 30080 in the VM firewall)" --> vm
    subgraph ci["Option C: GitHub Actions runner (CI)"]
        k4["kind + Istio + app, then e2e-mesh-test.sh and k6"]
    end
```

Observability UIs are never exposed publicly. They are reached with `scripts/dashboards.sh`, which uses a port-forward (over an SSH tunnel on a VM).

### E.3 Canary release workflow

```mermaid
stateDiagram-v2
    [*] --> Stable
    Stable: Stable, v1 100% / v2 0%
    Canary10: Canary, v1 90% / v2 10%
    Canary50: Canary, v1 50% / v2 50%
    Promoted: Promoted, v1 0% / v2 100%
    Stable --> Canary10: canary.sh 10
    Canary10 --> Canary50: error rate and latency OK (Grafana, Kiali)
    Canary50 --> Promoted: canary.sh 100
    Canary10 --> Stable: errors rise, canary.sh rollback
    Canary50 --> Stable: errors rise, canary.sh rollback
    Promoted --> [*]: next release, v2 becomes the new stable
```

`canary.sh break 0.3` and `canary.sh fix` simulate and clear a bad release, so the rollback path can be shown live.

### E.4 Setup and CI pipeline

```mermaid
flowchart LR
    subgraph local["make up (scripts/up.sh)"]
        a1["cluster-up"] --> a2["build-images"] --> a3["load-images"] --> a4["install-istio"] --> a5["install-addons"] --> a6["deploy MESH=istio"] --> a7["smoke-test"]
    end
    subgraph gha["GitHub Actions (.github/workflows/ci.yml)"]
        b1["validate:<br/>ruff, pytest, shellcheck, actionlint,<br/>docs check, hadolint, kubeconform,<br/>istioctl analyze, manifest generate,<br/>image build"] --> b2["e2e-mesh:<br/>scripts/up.sh on kind,<br/>e2e-mesh-test.sh, k6 baseline"]
    end
    push["git push"] --> gha
```

### E.5 Benchmark method

```mermaid
flowchart LR
    s["bench/run-benchmark.sh"] --> m{"for each mode"}
    m --> n1["bench-none<br/>no labels"]
    m --> n2["bench-sidecar<br/>istio-injection=enabled"]
    m --> n3["bench-ambient<br/>istio.io/dataplane-mode=ambient"]
    n1 & n2 & n3 --> d["same app, fixed 2+2+1 pods,<br/>tracing and access logs off"]
    d --> k["k6 Job outside the mesh, REPEATS runs:<br/>constant rate to frontend /api/info,<br/>15 s warm-up excluded"]
    k --> r["BENCH_RESULT JSON<br/>(p50, p90, p95, p99, errors)"]
    d --> t["kubectl top every 10 s<br/>(app vs istio-proxy / ztunnel)"]
    r & t --> sum["bench/summarize.py:<br/>median per statistic, p99 range,<br/>summary.md + latency.png"]
```

---

## F. Installation and execution

The step-by-step guide is in [README.md](README.md). This section lists requirements, configuration and troubleshooting.

### F.1 Prerequisites and system requirements

| Item | Minimum | Recommended |
|---|---|---|
| RAM available to Docker | 6 GB (`SKIP_ADDONS=1`) | 8 GB+ (16 GB laptop) |
| CPU | 2 cores | 4 cores |
| Disk | 10 GB free | 20 GB free |
| OS | Linux; macOS; Windows 10/11 with WSL2 | - |
| Tools | Docker 24+, kubectl, kind v0.33.0, curl, make, Python 3.10+ (tests only), k6 (load tests) | Node.js 20+ (optional: the Mermaid part of `make docs-check`) |

On Windows, run every command inside a WSL2 Ubuntu shell with Docker Desktop's WSL integration enabled. istioctl is downloaded by the scripts (pinned to `ISTIO_VERSION`).

### F.2 Dependency installation and environment setup

```bash
git clone <your-repo-url> vendor-neutral-mesh && cd vendor-neutral-mesh
cp .env.example .env          # optional; defaults work
make venv                     # Python tools for tests (optional)
```

### F.3 Configuration

Edit `.env` (D.9). Common changes: `INGRESS_HOST_PORT` if 8080 is taken, `CLUSTER_TYPE=k3s` on a VM, `ISTIO_PROFILE=ambient` before running the benchmark.

### F.4 Database initialisation

Automatic. The data service creates the table and seeds sample products on first start. Data lives in the PVC `data-database-0` and survives pod restarts. Delete it to reset: `kubectl -n mesh-demo delete statefulset database && kubectl -n mesh-demo delete pvc data-database-0 && make deploy`.

### F.5 Running the application

```bash
make up                       # cluster + images + Istio + addons + app + smoke test
open http://localhost:8080    # or paste into a browser
make canary W=10 && make split N=200
make dashboard D=kiali        # or grafana, jaeger, prometheus
make e2e                      # mesh feature tests
make teardown                 # delete everything
```

Without Kubernetes (fast development loop): `make compose-up` → `http://localhost:8080`; `make compose-down`.

### F.6 Local vs "production-like" deployment

| | Local (kind) | Free VM (k3s) |
|---|---|---|
| Create cluster | `make cluster` | `CLUSTER_TYPE=k3s make cluster` (installs k3s `K3S_VERSION`, default v1.36.6+k3s1, with Traefik disabled; pinned because the installer's "stable" channel moves) |
| Images | `kind load` | built on the VM, imported with `k3s ctr images import` |
| Entry point | `http://localhost:8080` | `http://<VM-IP>:30080`; open TCP 30080 in the VM's firewall/security list |
| Dashboards | `make dashboard` | SSH tunnel + `make dashboard` (do not expose publicly) |
| Notes | - | Oracle's Always Free Arm shape is arm64: build images on the VM; Istio and `python:3.12-slim` publish arm64 images |

### F.7 Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `port is already allocated` when creating kind | Something uses 8080 | Set `INGRESS_HOST_PORT=8081` in `.env`, recreate the cluster |
| Pods show `1/1` instead of `2/2`; no traffic split | Pods created before Istio, or namespace not labelled | `kubectl -n mesh-demo rollout restart deploy,statefulset` (deploy.sh warns about this) |
| `ErrImagePull` / `ImagePullBackOff` for `mesh-demo/*` | Images not loaded into the cluster | `make build load`; keep `imagePullPolicy: IfNotPresent` and a fixed tag (never `:latest`, which forces a pull) |
| HPA shows `<unknown>/60%` | metrics-server missing or not ready | kind: `make cluster` installs it; wait about 1 minute after pods start |
| `503 UH` / `no healthy upstream` at the gateway | Backend pods not ready | `kubectl -n mesh-demo get pods`; check readiness and logs |
| `RBAC: access denied` (403) between services | AuthorizationPolicy working as designed, or namespace renamed | Only gateway → frontend → backend → database is allowed; policies name the `mesh-demo` namespace |
| Plain-text calls from outside the mesh fail | STRICT mTLS working as designed | Call through the ingress gateway, or from a pod in the mesh |
| kind cluster is slow or pods are evicted | Docker Desktop memory too low | Give Docker 8 GB, or `SKIP_ADDONS=1 make up` |
| `kubectl logs` fails with `EOF` on k3s | k3s inherited an `HTTPS_PROXY` and sends kubelet traffic through the proxy | Add the node IP to `NO_PROXY`, or start k3s without proxy variables (seen in the build sandbox) |
| k3s kubelet exits: "cgroup v1 ... unsupported" | Kubernetes 1.35+ refuses cgroup v1 hosts by default | Use a cgroup v2 host (all current distributions), or `--kubelet-arg=fail-cgroupv1=false` |
| `istioctl x precheck` reports problems | Kubernetes version outside Istio 1.31's supported range (1.32-1.37) | Use the pinned kind node image or a supported k3s version |
| Changes to canary weights disappear | `make deploy` re-applies the files (100/0) | Run `make canary W=<n>` again after deploying |
| A code change does not show up after `make build load` | The tag stays `1.0.0` and pods use `IfNotPresent`, so running pods keep the old image | `make reload` (rebuild, load, restart the pods), or set a new `IMAGE_TAG` in `.env` and run `make build load deploy` |
| Smoke test fails right after start-up | The app is not listening yet, or the gateway has not received its routes | The smoke test waits up to 90 s for a first `200`; set `SMOKE_WAIT=180` on slow machines |
| `scripts/check-docs.sh` skips the Mermaid check | Node.js/npm not installed | Install Node.js 20+ (CI runners have it); the link check still runs |

---

## G. Testing and results

Full table: [TEST_REPORT.md](TEST_REPORT.md). Raw outputs: [docs/evidence/](docs/evidence/).

### G.1 Methodology

| Level | What | Tool | Where it ran |
|---|---|---|---|
| Unit | Each service alone; downstream HTTP mocked | pytest, Flask test client, responses | Build sandbox |
| Integration | Three real Gunicorn processes over real HTTP; restart, outage, header propagation | pytest + subprocess | Build sandbox |
| Container | Images built; Compose stack with read-only root FS, no capabilities, non-root | Docker, `smoke-test.sh` | Build sandbox |
| Kubernetes | Plain overlay on real Kubernetes: rollout, smoke, PVC persistence, HPA under load, benchmark harness | k3s 1.36, k6 | Build sandbox |
| Configuration | Schemas, Istio analysis, real API-server validation, install rendering | kubeconform, istioctl, `kubectl --dry-run=server` | Build sandbox |
| Static | Python, shell, Dockerfiles, CI workflow | ruff, ShellCheck, hadolint, actionlint 1.7.12 | Build sandbox |
| Documentation | Relative links and anchors resolve; every Mermaid diagram parses; negative controls for both | `scripts/check-docs.sh` (Mermaid 11.17.2) | Build sandbox |
| Mesh end-to-end | Sidecars, canary weights, mTLS, authorization, retries | `scripts/e2e-mesh-test.sh` | **Not run here** (needs Istio images); runs in CI and on your laptop |

Build sandbox: Ubuntu 24.04 VM, 2 vCPU, 8 GB RAM, Docker 29.10, k3s v1.36.6+k3s1. First pass 21 November 2026; second pass (re-run of everything executable, plus the new checks) 22 November 2026. Python base image: a local Ubuntu 24.04 + Python 3.12 image tagged `python:3.12-slim`, because Docker Hub was not reachable; your builds use the official image.

### G.2 Results summary

| Check | Result |
|---|---|
| Unit tests | 93 passed (59 from the first pass + 34 added in the second: validation regressions and the benchmark summarizer) |
| Integration tests | 8 passed |
| ruff, ShellCheck, hadolint, actionlint 1.7.12 | No findings (workflow linted after the v7 action upgrade) |
| Documentation check | 6 Markdown files, 0 broken links or anchors; 9/9 Mermaid diagrams parse; a broken diagram and a broken link were rejected (negative controls) |
| Docker Compose smoke test | 8/8 checks passed (second pass, after fixing a start-up race that failed all 8 on a fresh start); `1e2`, `1_000`, `-1`, a tab and a 0x01 byte in a name answered `400`; data survived a database restart (6 → 6); non-root, read-only root filesystem |
| k3s deploy (plain overlay) + smoke test | 8/8 checks passed in both passes; HPAs at their minimum of 2; in-cluster `limit=abc` and a NUL name answered `400` |
| PVC persistence | Product count unchanged after deleting `database-0` (6 → 6 first pass, 8 → 8 second pass) |
| HPA under load | frontend and backend-v1 scaled 2 → 4 (G.4) |
| kubeconform | 42/42 resources valid (Kubernetes + Istio CRD schemas) |
| Real API server, Istio CRDs 1.31.4 | All 10 Istio objects in the overlay, plus the telemetry and fault-injection files, accepted; an invalid mTLS mode was rejected (negative control) |
| `istioctl analyze` | No issues; a deliberately wrong subset was caught (negative control) |
| `istioctl manifest generate` | default: 39 objects (istiod, ingress gateway); ambient: 50 (+ istio-cni-node, ztunnel); k3s platform paths applied |
| `istioctl x precheck` on k3s 1.36 | No issues |
| `canary.sh` against a real API server | Weights patched on both routes; invalid input and changed layout refused |
| Benchmark with `REPEATS=2` (mode none) | Both runs completed; per-run JSON, run-tagged CPU samples, median table and error-bar chart written |

### G.3 Performance observations (build sandbox, labelled as such)

These numbers come from a 2-vCPU sandbox VM with no mesh. They show the method and a baseline. Results on your laptop, with Istio, will differ.

| Test | Load | Result |
|---|---|---|
| Benchmark, mode `none` (in-cluster k6) | 50 req/s, 60 s measured | 3,001 requests, 0 errors; p50 5.97 ms, p90 7.29 ms, p99 11.02 ms; app CPU about 331 millicores in total |
| k6 baseline through `kubectl port-forward` | 20 req/s, 30 s | 601 requests, 0 errors; p95 11.0 ms |
| k6 ramp (`stress-hpa.js`, peak 100 req/s) | 6 min, 24,269 requests | 0 failures; p95 7.82 ms, p99 12.02 ms, max 57.39 ms |
| Benchmark, mode `none`, 2 runs (second pass) | 50 req/s, 30 s measured per run | 3,001 requests, 0 errors; median p50 8.09 ms, p90 10.44 ms, p99 17.21 ms (p99 range 16.23-18.18 ms); app CPU about 338 millicores |

The same no-mesh setup measured a p50 of 5.97 ms on 21 November and 8.09 ms on 22 November (run lengths differed: 60 s and 2 × 30 s). Differences of this size between sessions are why the benchmark repeats each run and reports medians, and why modes must be compared within one session.

### G.4 Autoscaling and traffic-split evidence

HPA timeline during the k6 ramp (CPU as % of the app container's request; target 60%):

| Time (s) | frontend CPU | frontend pods | backend CPU | backend pods |
|---|---|---|---|---|
| 0 | 29% | 2 | 28% | 2 |
| 120 | 65% | 2 | 60% | 2 |
| 150 | 78% | 3 | 72% | 3 |
| 195 | 71% | 4 | 69% | 3 |
| 210 | 57% | 4 | 74% | 4 |
| 285 | 60% | 4 | 60% | 4 |
| 390 | 6% | 4 | 8% | 4 |

Both tiers scaled from 2 to 4 pods as utilisation crossed the 60% target, and settled near 60% at the peak. Scale-down follows after the 60 s stabilisation window. Full series: `docs/evidence/k3s-hpa-scaling.csv`.

**Why the mesh is needed for canaries:** with no mesh, 2 v1 pods and 1 v2 pod behind one Service, 300 requests split **72.3% / 27.7%**. The ratio follows pod count and connection reuse, and cannot be set to 90/10. This is the mechanism behind the original recipe's broken canary (H.2).

### G.5 Known bugs and limitations found by testing

- Found and fixed in the second pass, each with a regression test or a re-executed check:
  1. `GET /products?limit=abc` (also an empty value or `2.5`) silently returned 50 rows instead of `400`.
  2. A NUL character in a product name returned HTTP 500: SQLite's `length()` stops at a NUL, so the `CHECK` constraint failed inside the database.
  3. A lone surrogate (`"\ud800"` in JSON) in a name returned HTTP 500: it cannot be encoded as UTF-8.
  4. Text prices were parsed too leniently: `1e2`, `1_000` and non-ASCII digits were accepted.
  5. `make compose-up` ran the smoke test as soon as the containers started, before the frontend listened, so all 8 checks failed on a fresh start. The same race could hit the CI job right after `make deploy`, while the gateway receives its routes.
- No open defects in executed tests.
- Not yet executed anywhere: Istio runtime behaviour (sidecar injection, weights, retries, outlier detection, mTLS, authorization, tracing, dashboards) and the sidecar/ambient benchmark modes. Run `make up && make e2e` on a laptop, or push to GitHub to run the `e2e-mesh` CI job, and record the results in TEST_REPORT.md.

### G.6 Evidence of execution

`docs/evidence/` holds the raw outputs referenced above: `validate.txt` and `smoke-compose.txt` (second pass), `k3s-*.txt` (setup, deploy, smoke, persistence, k6; `k3s-recheck-plain.txt` is the second pass), `k3s-hpa-scaling.csv`, `bench-none/` (first pass, single run) and `bench-none-repeats/` + `bench-none-repeats-k3s.txt` (second pass, 2 runs, with the chart), `istio-server-dry-run.txt`, `istio-precheck-k3s.txt`, `canary-script-k3s.txt`, `no-mesh-split-k3s.txt`, `original-recipe-audit.txt`.

---

## H. Improvements and future scope

Detailed improvement list (problem, justification, complexity, impact) and the full final report: [IMPROVEMENT_REPORT.md](IMPROVEMENT_REPORT.md).

### H.1 Changes made during completion

The App Mesh-specific infrastructure code (CloudFormation, Terraform, CDK, eksctl scripts) was replaced by a free Kubernetes + Istio stack. The three services were fixed and extended in place (still Flask), and tests, automation, CI, a benchmark and documentation were added.

**Second pass (22 November 2026).** An audit of the completed project, re-running everything that can run in the sandbox:

- Fixed four input-validation defects in the data service and a start-up race in `make compose-up` and the smoke test (G.5).
- Updated the CI to `actions/checkout@v7` and `actions/setup-python@v7`. GitHub Actions removed Node 20 on 23 Sep 2026, and the v4/v5 actions targeted Node 20. actionlint now runs in CI too.
- Pinned the k3s version for VM installs (`K3S_VERSION`), so a VM gets the Kubernetes version that was tested.
- Added `REPEATS` to the benchmark (medians, p99 range, error bars) and unit tests for the summarizer.
- Added automatic documentation checks (links, anchors, Mermaid diagrams) and `make reload`.
- Verified versions against primary sources: Istio 1.31.4 supports Kubernetes 1.32-1.37 and has no known CVEs; kind v0.33.0's default node image digest matches the pinned one; k6 v2.4.0, metrics-server v0.9.1, kubeconform v0.8.0 and hadolint v2.15.1 are the latest releases; every download URL used by the scripts and CI resolves. Also verified in the Istio 1.31.4 source: the built-in `envoy` access-log provider used by `telemetry.yaml` is kept when custom providers are added, and the Jaeger addon (2.17.0) listens for OTLP on 4317.

### H.2 Problems discovered in the original and how they were resolved

| # | Problem in the original | How it was established | Resolution |
|---|---|---|---|
| 1 | `from flask import Flask, requests` raises `ImportError`, so frontend and backend crash on start | **Executed** with Flask 3.0.3 (the pinned version) | Correct imports; tests cover every endpoint |
| 2 | Canary split could not be 90/10: both VirtualNodes resolve the same DNS name (`backend.<ns>.svc.cluster.local`) of one Service that selects all versions, so traffic follows the pod ratio (3 v1 : 1 v2 ≈ 75/25) | Configuration analysis, plus the no-mesh measurement in G.4 (72/28 with a 2:1 ratio) | DestinationRule subsets by `version` label; weights in a VirtualService |
| 3 | The App Mesh VirtualService is named `backend-virtual-service`, but the app calls `backend`, and the mesh allows all egress, so calls likely bypassed the router (no weights, no retries) | Configuration analysis; not executable (App Mesh is shut down) | VirtualService host is the name the app calls (`backend`); `REGISTRY_ONLY` egress |
| 4 | Errors returned as `HTTP 200` with an error string, so retries on `server-error` never fire and health checks cannot see failures | Code reading | Real status codes (502/503/500), tested |
| 5 | Health checks call `/` and `/api/data`, which exercise the whole chain, so one failing database marks every tier unhealthy | Code reading | Local `/healthz` and `/readyz`; integration-tested outage |
| 6 | Outbound calls have no timeout (in the recipe text) | Code reading | 2 s connect / 5-8 s read timeouts + mesh timeouts |
| 7 | "Enable tracing" patches `spec.meshSpec.tracing` onto the Mesh resource. That field is not in the App Mesh controller's v1beta2 Mesh API as we read it, so the patch most likely has no effect (App Mesh enables X-Ray through the controller's Helm values). The step actually changes access logging. | Configuration analysis | Telemetry API + Jaeger provider; header propagation tested |
| 8 | Flask development server, `:latest` tags, root user, no probes | Code reading | Gunicorn, fixed tags, non-root, read-only filesystem, probes |
| 9 | Kubernetes version drift: recipe 1.31, scripts/Terraform/CloudFormation/CDK 1.28 | Code reading | One pinned version per tool (`.env.example`, CI) |
| 10 | CloudFormation template does not validate: 2 parse errors (`!Sub` used as a map key; unquoted `Null` key), then 14 errors (non-existent `AWS::EC2::RouteTableAssociation` type, invalid EKS endpoint properties, circular security-group dependency, `${ClusterName}` outside `!Sub`). No IAM OIDC provider is created, so IRSA cannot work. | **Executed** with cfn-lint 1.61.0 (`docs/evidence/original-recipe-audit.txt`) | Replaced by Kubernetes + Istio manifests validated against real schemas |
| 11 | Cost figures disagree: README lists hourly prices summing to about $0.72/h but quotes $50-100 per 4 h; the recipe says $75-125 | Arithmetic on the recipe's own figures | Runs for free (H.3) |
| 12 | `validate_aws_permissions()` builds a permission list but checks none of it | Code reading | Scripts check for real prerequisites (`require`, `istioctl x precheck`) |
| 13 | Public EKS endpoint open to `0.0.0.0/0`; broad managed policies (`AWSAppMeshFullAccess`, `AWSCloudMapFullAccess`) | Code reading | No cloud credentials needed; ingress bound to 127.0.0.1 on kind; least-privilege mesh policies |
| 14 | AWS App Mesh discontinued on 30 September 2026 | AWS documentation; cfn-lint warning W3696 | Istio |

### H.3 Cost comparison

Running the original for a 4-hour session, from AWS list prices (us-east-1): EKS control plane $0.10/h (standard support) or $0.60/h (extended support; the recipe pins 1.31 and its own cost note includes extended support). Three m5.large nodes at $0.096/h each. ALB $0.0225/h plus usage. NAT gateway $0.045/h plus data. That is about **$0.46-0.96 per hour**: a few dollars for a short session, but **about $335-700 a month** if it is left running. This project: **₹0** on a laptop, a free-tier VM, or GitHub Actions for public repositories. Hidden costs: laptop RAM and electricity. Oracle's free tier needs a card for verification and now offers 2 OCPU / 12 GB on Arm (reduced from 4 / 24 in August 2026).

### H.4 Improvements implemented and their impact

Essential: fixed crash; Istio replaces the discontinued mesh; exact canary routing; real status codes, timeouts and local health checks; Gunicorn; real persistence with validation; tests; free local cluster path. High-value: trace propagation, retry policy split by method, circuit breaking, STRICT mTLS and authorization, restricted egress, pod hardening, container-level HPA and PDBs, observability, k6 tests, benchmark harness, CI with a real mesh e2e job, canary tooling. Second pass: stricter validation, start-up-safe smoke tests, Node 24 CI actions, pinned k3s, repeated benchmark runs, documentation checks. Details and complexity: IMPROVEMENT_REPORT.md sections 3 and 6.

### H.5 Remaining limitations

- Istio runtime behaviour has not been executed in the build sandbox (registries blocked). It must be confirmed with `make e2e` or CI before the demo.
- The data tier is one SQLite replica: no high availability, and writes are limited by one disk.
- No user authentication, no HTTPS at the ingress, no rate limiting. The add-product form has no CSRF token; this is acceptable only because there are no sessions or logins.
- 100% trace sampling is for demos. Use 1-10% under real load.
- The sample addons are not production-grade (no persistence, Grafana with anonymous access); keep them behind port-forwards.
- The namespace is fixed (`mesh-demo`) because authorization policies name it.
- Benchmark numbers depend on hardware and vary between sessions (G.3); compare modes on the same machine, in the same session.
- `istio/app/security.yaml` uses L7 rules (methods, paths). They are enforced in sidecar mode, which the demo uses. In ambient mode without a waypoint proxy, ztunnel cannot evaluate L7 attributes: ALLOW rules that contain them stop matching, so the traffic they allowed would be denied. That is why the ambient benchmark runs in its own namespace without these policies; an ambient version of the demo needs a waypoint (H.6).
- The CI workflow has been linted but has not yet run on GitHub: the sandbox has no repository to push to.

### H.6 Future scope

Possible next steps, roughly in order of value for the course:

1. Run and record the sidecar vs ambient benchmark; add an ambient **waypoint** proxy to compare L7 features in ambient mode.
2. Kubernetes **Gateway API** (`Gateway` + `HTTPRoute`) for ingress and canary weights. It is Istio's recommended direction and needed for ambient L7 routing.
3. **Automated canary analysis** (Argo Rollouts or Flagger) driven by Prometheus error rates, instead of manual `canary.sh`.
4. **PostgreSQL** with an operator (e.g. CloudNativePG) for a replicated data tier.
5. **GitOps** with Argo CD.
6. TLS at the ingress (cert-manager), JWT authentication (`RequestAuthentication`), rate limiting, NetworkPolicies as defence in depth.
7. Upgrade to Istio 1.32 (released 9 Nov 2026) before 1.31 reaches end of life (about March 2027).

**Proposed future architecture (NOT implemented):**

```mermaid
flowchart LR
    dev["git push"] --> argo["Argo CD (GitOps)<br/>PROPOSED"]
    argo --> rollout["Argo Rollouts / Flagger<br/>automated canary analysis<br/>PROPOSED"]
    prom["Prometheus"] --> rollout
    user["Client"] -- "HTTPS (cert-manager)<br/>PROPOSED" --> gwapi["Gateway API Gateway<br/>+ HTTPRoute weights<br/>PROPOSED"]
    gwapi --> fe["frontend"] --> be["backend v1/v2"]
    rollout -. "adjusts weights" .-> gwapi
    be --> pg[("PostgreSQL cluster<br/>CloudNativePG, 3 replicas<br/>PROPOSED")]
```

---

## I. Project structure

```text
vendor-neutral-mesh/
├── README.md                     Setup and usage guide
├── PROJECT_DOCUMENTATION.md      This document
├── IMPROVEMENT_REPORT.md         Audit, free alternatives, improvements, final report
├── TEST_REPORT.md                Every test: what ran, what did not, results
├── Makefile                      Shortcuts for the scripts (make help)
├── .env.example                  All settings with defaults (no secrets needed)
├── docker-compose.yml            Run the 3 services without Kubernetes
├── pyproject.toml                pytest and ruff configuration
├── requirements-dev.txt          Test and lint dependencies
├── services/
│   ├── frontend/                 app.py, templates/, static/, gunicorn.conf.py, Dockerfile
│   ├── backend/                  app.py, gunicorn.conf.py, Dockerfile
│   └── database/                 app.py (SQLite schema, validation), gunicorn.conf.py, Dockerfile
├── k8s/
│   ├── base/                     Namespace, ServiceAccounts, Deployments, StatefulSet, Services, HPAs, PDBs
│   └── overlays/
│       ├── istio/                Base + sidecar injection + istio/app config  (the demo)
│       └── plain/                Base without a mesh, backend-v2 at 0 replicas
├── istio/
│   ├── install/istio-config.yaml istioctl install settings (profile, egress, tracing, gateway)
│   ├── mesh/telemetry.yaml       Mesh-wide tracing and access logs
│   ├── app/                      Gateway, VirtualServices, DestinationRules, mTLS, AuthorizationPolicies
│   └── experiments/              Fault injection (delay/abort) experiment
├── platform/
│   ├── kind/kind-config.yaml     kind cluster template (pinned node image, port mapping)
│   └── metrics-server/           metrics-server for kind
├── scripts/                      Setup, deploy, canary, tests, docs checks, dashboards, teardown (see D.7)
├── load-tests/                   k6: baseline.js, stress-hpa.js, canary.js
├── bench/                        Mesh overhead benchmark: runner, k6 script and Job, summarizer
├── tests/
│   ├── unit/                     One file per service + the benchmark summarizer (93 tests)
│   └── integration/              Real processes over HTTP (8 tests)
├── docs/evidence/                Raw outputs of the executed tests
└── .github/workflows/ci.yml      validate + e2e-mesh jobs
```

Generated and ignored: `.venv/` (Python tools), `.tools/` (downloaded Istio; Mermaid for the docs check), `.build/` (rendered kustomizations), `results/` (benchmark output), `.env`.

---

## Sources

- Original recipe: [mzazon/cloud-projects, aws/eks-app-mesh-microservices](https://github.com/mzazon/cloud-projects/tree/main/aws/eks-app-mesh-microservices)
- App Mesh end of support: [AWS App Mesh concepts (end of support notice)](https://docs.aws.amazon.com/app-mesh/latest/userguide/concepts.html), [AWS services integrated with App Mesh](https://docs.aws.amazon.com/app-mesh/latest/userguide/appmesh-integrations.html), [Migrating from AWS App Mesh to Amazon ECS Service Connect](https://aws.amazon.com/blogs/containers/migrating-from-aws-app-mesh-to-amazon-ecs-service-connect/)
- Istio support matrix: [Istio supported releases](https://istio.io/docs/releases/supported-releases/)
- Linkerd release model: [Linkerd releases](https://linkerd.io/releases)
- AWS prices: [Amazon EKS pricing](https://aws.amazon.com/eks/pricing/), [EC2 m5.large on-demand, us-east-1](https://instances.vantage.sh/aws/ec2/m5.large?region=us-east-1), [Elastic Load Balancing pricing](https://aws.amazon.com/elasticloadbalancing/pricing/), [Amazon VPC pricing (NAT gateway)](https://aws.amazon.com/vpc/pricing/)
- Oracle free tier: [Always Free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/resourceref.htm), [report on the August 2026 reduction](https://linuxiac.com/oracle-quietly-cuts-free-tier-ampere-a1-resources-in-half/)
- k6 image tags: [k6 v2.4.0 build workflow](https://github.com/grafana/k6/blob/v2.4.0/.github/workflows/build.yml)
- Second-pass checks: [GitHub: Node 20 is no longer available in GitHub Actions](https://github.blog/changelog/2026-09-23-node-20-is-no-longer-available-in-github-actions), [actions/checkout v7.0.0](https://github.com/actions/checkout/releases/tag/v7.0.0), [kind v0.33.0 default node image](https://github.com/kubernetes-sigs/kind/blob/v0.33.0/pkg/apis/config/defaults/image.go), [Istio 1.31.4 mesh-config defaults](https://github.com/istio/istio/blob/1.31.4/pkg/config/mesh/mesh.go), [Istio 1.31.4 Jaeger addon](https://github.com/istio/istio/blob/1.31.4/samples/addons/jaeger.yaml)
- Ambient-mode policies: [Istio: migrate policies to ambient](https://istio.io/latest/docs/ambient/migrate/migrate-policies/), [Solo.io: authorization policy in ambient mesh](https://solo.io/blog/a-guide-to-authorization-policy-in-ambient-mesh)
