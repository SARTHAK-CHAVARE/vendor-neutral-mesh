| Mode | Requests | Errors | p50 ms | p90 ms | p99 ms | App CPU (m) | Mesh CPU (m) | Mesh memory (MiB) |
|---|---|---|---|---|---|---|---|---|
| none | 3001 | 0.00% | 5.97 | 7.29 | 11.02 | 331 | 0 | 0 |

Target rate 50 req/s. Latency is measured by k6 inside the cluster, client outside the mesh. CPU/memory are averages of `kubectl top` samples taken during the run (mesh = istio-proxy sidecars, or ztunnel for ambient).
