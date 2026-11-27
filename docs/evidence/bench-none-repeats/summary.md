| Mode | Runs | Requests | Errors | p50 ms | p90 ms | p99 ms | p99 range ms | App CPU (m) | Mesh CPU (m) | Mesh memory (MiB) |
|---|---|---|---|---|---|---|---|---|---|---|
| none | 2 | 3001 | 0.00% | 8.09 | 10.44 | 17.21 | 16.23-18.18 | 338 | 0 | 0 |

Target rate 50 req/s. Latency is measured by k6 inside the cluster, client outside the mesh; each latency value is the median across runs, and percentages compare with `none`. Errors are pooled over all runs. CPU/memory are averages of `kubectl top` samples taken during the runs (mesh = istio-proxy sidecars, or ztunnel for ambient).
