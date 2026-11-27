# Vendor-Neutral Service Mesh on Kubernetes

A three-tier microservices app (frontend → backend → data service) running on Kubernetes inside an **Istio** service mesh. It demonstrates canary releases, retries, circuit breaking, mutual TLS, authorization policies, autoscaling and observability, and includes a benchmark of what the mesh costs. Everything is free and open source, and runs on a laptop.

It is a working, fixed replacement for the AWS recipe *"EKS Microservices with App Mesh"*. AWS discontinued App Mesh on 30 September 2026, and the recipe's apps did not start (see [IMPROVEMENT_REPORT.md](IMPROVEMENT_REPORT.md)).

| Document | What's in it |
|---|---|
| [PROJECT_DOCUMENTATION.md](PROJECT_DOCUMENTATION.md) | Full documentation: architecture, diagrams, implementation, API, configuration, results |
| [TEST_REPORT.md](TEST_REPORT.md) | Every test, what was executed and what was not |
| [IMPROVEMENT_REPORT.md](IMPROVEMENT_REPORT.md) | Audit of the original, free alternatives, improvements, final report |

---

## Quick start (laptop)

```bash
cp .env.example .env     # optional: every setting has a default
make up                  # kind cluster + images + Istio + dashboards + app + smoke test (~10 min the first time)
```

Open **http://localhost:8080**. Then:

```bash
make canary W=10         # send 10% of backend traffic to v2
make split N=200         # count which version answered
make dashboard D=kiali   # live service graph (also: grafana, jaeger, prometheus)
make e2e                 # test canary weights, mTLS, authorization and retries
make reload              # after changing service code: rebuild, load and restart the pods
make teardown            # delete the cluster
```

Run `make help` to list every command.

## Prerequisites

| Tool | Version used | Install |
|---|---|---|
| Docker | 24+ (Docker Desktop on Windows/macOS) | https://docs.docker.com/get-docker/ |
| kind | v0.33.0 | https://kind.sigs.k8s.io/docs/user/quick-start/#installation |
| kubectl | any recent version | https://kubernetes.io/docs/tasks/tools/ |
| make, curl, bash | - | Preinstalled on macOS/Linux; in WSL2: `sudo apt install make curl` |
| k6 (load tests) | v2.4.0 | https://grafana.com/docs/k6/latest/set-up/install-k6/ |
| Python 3.10+ (tests only) | 3.12 | https://www.python.org/downloads/ |

- **Windows:** use WSL2 (Ubuntu) and turn on Docker Desktop's WSL integration. Run every command inside the WSL shell.
- **Memory:** give Docker at least 8 GB. With less, run `SKIP_ADDONS=1 make up`, which skips the dashboards (saves about 1 GB).
- istioctl is downloaded automatically (Istio 1.31.4) into `.tools/`.

## Step by step

`make up` runs these in order. Each can be run on its own, and each is safe to re-run.

| Step | Command | What happens |
|---|---|---|
| 1 | `make cluster` | Creates the kind cluster (Kubernetes 1.37) and installs metrics-server |
| 2 | `make build` | Builds `mesh-demo/frontend`, `backend`, `database` images (tag `1.0.0`) |
| 3 | `make load` | Copies the images into the cluster (no registry needed) |
| 4 | `make istio` | Installs Istio (istiod + ingress gateway) and mesh-wide tracing |
| 5 | `make addons` | Installs Prometheus, Grafana, Jaeger, Kiali |
| 6 | `make deploy` | Deploys the app with sidecars, routing, mTLS and authorization policies |
| 7 | `make smoke` | 8 end-to-end checks through the gateway |

Check the result:

```bash
kubectl -n mesh-demo get pods          # every pod READY 2/2 (app + Envoy sidecar)
kubectl -n mesh-demo get hpa           # autoscalers with CPU targets
```

## Demo walkthrough (for the presentation)

1. **The app**: open http://localhost:8080. The boxes show which frontend pod, backend version and pods served the page. Refresh a few times.
2. **The mesh**: run `make dashboard D=kiali`, then go to Graph → namespace `mesh-demo`. Generate traffic in a second terminal with `make split N=300`. Turn on Display → Security to see lock icons on the edges (mTLS).
3. **Canary release**: `make canary W=10`, then `make split N=200`. About 10% of requests come from v2, and the page shows a purple "v2" box with the new price summary.
4. **Bad release**: `scripts/canary.sh break 0.3` makes v2 fail 30% of its requests. Run `make split N=200`: almost no errors reach users, because GET retries hide them. Kiali and Grafana (Istio Service Dashboard) still show v2's errors.
5. **Rollback**: `scripts/canary.sh rollback` and `scripts/canary.sh fix`.
6. **Security**: `make e2e` shows a pod outside the mesh being refused (STRICT mTLS), and the frontend being denied direct database access (`403`). It also tests the canary weights and retries, then resets routing to 100% v1.
7. **Tracing**: `make dashboard D=jaeger`, then search service `frontend.mesh-demo`. One request appears as one trace across all three services.
8. **Autoscaling**: run `make stress` in one terminal and `kubectl -n mesh-demo get hpa -w` in another. Replicas grow as CPU passes 60%.
9. **Fault injection**: `kubectl apply -f istio/experiments/backend-fault-injection.yaml` delays and aborts some requests inside the mesh, with no code change. `make deploy` restores normal routing.

## Running on a free cloud VM (k3s)

On a Linux VM (e.g. Oracle Cloud Always Free Arm, Azure for Students):

```bash
sudo apt-get update && sudo apt-get install -y docker.io make curl git
git clone <your-repo-url> && cd vendor-neutral-mesh
echo "CLUSTER_TYPE=k3s" > .env           # installs k3s K3S_VERSION (pinned, default v1.36.6+k3s1)
export KUBECONFIG=/etc/rancher/k3s/k3s.yaml
sudo -E make up
```

Open TCP port **30080** in the VM's firewall or security list, then browse to `http://<VM-public-IP>:30080`. Keep the dashboards private: use `ssh -L 20001:localhost:20001 <vm>` and then run `make dashboard D=kiali` on the VM. Oracle's Arm VMs are arm64; building the images on the VM handles that.

## Without Kubernetes (fast development loop)

```bash
make compose-up          # 3 services in Docker Compose at http://localhost:8080
docker compose --profile v2 up -d backend-v2   # v2 on http://localhost:8082
make compose-down
```

## Tests and checks

```bash
make venv                # .venv with pytest, ruff, etc.
make test                # 93 unit + 8 integration tests
make validate            # tests + ruff + shellcheck + actionlint + hadolint + kubeconform + istioctl analyze + docs check
make docs-check          # Markdown links/anchors resolve and every Mermaid diagram parses
```

`make validate` skips tools that are not installed. CI (`.github/workflows/ci.yml`) installs all of them, and also runs a real kind + Istio end-to-end job on every push. It is free for public GitHub repositories.

## Benchmark: no mesh vs sidecar vs ambient

```bash
ISTIO_PROFILE=ambient make istio      # ambient profile also supports sidecars
make bench                            # 3 runs per mode; or: MODES="none sidecar" RATE=100 REPEATS=5 bench/run-benchmark.sh
```

Results go to `results/bench-<time>/summary.md` (median latency percentiles across runs, the p99 range, errors, CPU and memory of the app and the mesh) and `latency.png` (with min-max error bars). Compare modes from the same session on the same machine: results vary between sessions. Method: PROJECT_DOCUMENTATION.md section D.8.

## Configuration

All settings are listed with defaults in [.env.example](.env.example). No passwords, API keys or cloud credentials are needed. Application environment variables are listed in PROJECT_DOCUMENTATION.md section D.9.

## Troubleshooting

| Problem | Fix |
|---|---|
| Port 8080 already in use | Set `INGRESS_HOST_PORT=8081` in `.env`, then `make teardown && make up` |
| Pods `1/1` instead of `2/2` | `kubectl -n mesh-demo rollout restart deploy,statefulset` |
| `ImagePullBackOff` for `mesh-demo/*` | `make build load` |
| HPA shows `<unknown>` | Wait a minute for metrics-server; on kind, `make cluster` installs it |
| Code change not visible in the cluster | `make reload` (the image tag stays `1.0.0`, so pods must be restarted) |
| Out of memory, pods evicted | Give Docker 8 GB, or `SKIP_ADDONS=1 make up` |

More: PROJECT_DOCUMENTATION.md section F.7.

## Project layout

```text
services/     frontend, backend, database (Flask + Gunicorn, one Dockerfile each)
k8s/          Kustomize base + overlays (istio = demo, plain = no mesh)
istio/        install settings, routing, security, telemetry, experiments
platform/     kind config, metrics-server
scripts/      setup, deploy, canary, tests, dashboards, teardown
load-tests/   k6 scripts
bench/        mesh overhead benchmark
tests/        unit + integration tests
docs/evidence raw outputs of the executed tests
```
