#!/usr/bin/env python3
"""Turn bench/run-benchmark.sh output into a Markdown table (and a chart if
matplotlib is installed).

    python3 bench/summarize.py results/bench-<timestamp>

Each mode may have several runs (REPEATS). Latency statistics are the median
across runs; the p99 column also shows the lowest and highest run, so the
spread is visible. Uses only the standard library unless a chart is requested.
"""

from __future__ import annotations

import csv
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ORDER = ["none", "sidecar", "ambient"]
LATENCY_STATS = ("avg", "p50", "p90", "p95", "p99", "max")


def load_results(folder: Path) -> dict[str, list[dict]]:
    """Runs per mode. Accepts {"runs": [...]} and the older single-run {"result": {...}}."""
    results: dict[str, list[dict]] = {}
    for mode in ORDER:
        path = folder / f"{mode}.json"
        if not path.exists():
            continue
        data = json.loads(path.read_text())
        runs = data.get("runs") or ([data["result"]] if "result" in data else [])
        if runs:
            results[mode] = runs
    return results


def combine(runs: list[dict]) -> dict:
    """One summary per mode: median latency per statistic, pooled error rate, min/max per statistic."""
    requests = sum(r["requests"] for r in runs)
    failed = sum(r["error_rate"] * r["requests"] for r in runs)
    latency, spread = {}, {}
    for stat in LATENCY_STATS:
        values = [r["latency_ms"][stat] for r in runs]
        latency[stat] = statistics.median(values)
        spread[stat] = (min(values), max(values))
    return {
        "runs": len(runs),
        "requests": requests,
        "error_rate": failed / requests if requests else 0.0,
        "latency_ms": latency,
        "spread_ms": spread,
        "target_rps": runs[0]["target_rps"],
    }


def load_resources(folder: Path) -> dict[str, dict[str, float]]:
    """Average CPU (millicores) and memory (MiB) per mode, split app vs mesh.

    Every `kubectl top` sample time (per run) is one data point; within a data
    point the containers are summed, then data points are averaged.
    """
    path = folder / "resources.csv"
    if not path.exists():
        return {}
    samples: dict[str, dict[tuple[str, int], dict[str, float]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(float))
    )
    with path.open() as fh:
        for row in csv.DictReader(fh):
            try:
                cpu = float(row["cpu_millicores"])
                mem = float(row["memory_mib"])
                elapsed = int(row["elapsed_s"])
            except (TypeError, ValueError):
                continue
            mesh = row["container"] == "istio-proxy" or row["pod"].startswith("ztunnel")
            kind = "mesh" if mesh else "app"
            bucket = samples[row["mode"]][(row.get("run") or "1", elapsed)]
            bucket[f"{kind}_cpu"] += cpu
            bucket[f"{kind}_mem"] += mem
    averages = {}
    for mode, by_time in samples.items():
        keys = ("app_cpu", "app_mem", "mesh_cpu", "mesh_mem")
        averages[mode] = {k: statistics.fmean(t.get(k, 0.0) for t in by_time.values()) for k in keys}
    return averages


def pct_change(value: float, base: float) -> str:
    if not base:
        return ""
    return f" ({(value - base) / base * 100:+.0f}%)"


def markdown(results: dict[str, list[dict]], resources: dict[str, dict[str, float]]) -> str:
    summary = {mode: combine(runs) for mode, runs in results.items()}
    base = summary.get("none")
    lines = [
        "| Mode | Runs | Requests | Errors | p50 ms | p90 ms | p99 ms | p99 range ms "
        "| App CPU (m) | Mesh CPU (m) | Mesh memory (MiB) |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for mode in ORDER:
        if mode not in summary:
            continue
        s = summary[mode]
        lat = s["latency_ms"]
        res = resources.get(mode, {})
        compare = base is not None and mode != "none"

        def cell(key: str, latency=lat, compare=compare) -> str:
            text = f"{latency[key]:.2f}"
            if compare:
                text += pct_change(latency[key], base["latency_ms"][key])
            return text

        low, high = s["spread_ms"]["p99"]
        p99_range = f"{low:.2f}-{high:.2f}" if s["runs"] > 1 else "-"
        lines.append(
            f"| {mode} | {s['runs']} | {s['requests']} | {s['error_rate'] * 100:.2f}% | {cell('p50')} | "
            f"{cell('p90')} | {cell('p99')} | {p99_range} | {res.get('app_cpu', 0):.0f} | "
            f"{res.get('mesh_cpu', 0):.0f} | {res.get('mesh_mem', 0):.0f} |"
        )
    rate = next(iter(summary.values()))["target_rps"] if summary else "?"
    lines.append("")
    lines.append(
        f"Target rate {rate} req/s. Latency is measured by k6 inside the cluster, client outside the mesh; "
        "each latency value is the median across runs, and percentages compare with `none`. "
        "Errors are pooled over all runs. CPU/memory are averages of `kubectl top` samples "
        "taken during the runs (mesh = istio-proxy sidecars, or ztunnel for ambient)."
    )
    return "\n".join(lines) + "\n"


def chart(results: dict[str, list[dict]], out: Path) -> bool:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return False
    summary = {mode: combine(runs) for mode, runs in results.items()}
    modes = [m for m in ORDER if m in summary]
    stats = ["p50", "p90", "p99"]
    fig, ax = plt.subplots(figsize=(7, 4))
    width = 0.8 / len(modes)
    for i, mode in enumerate(modes):
        values = [summary[mode]["latency_ms"][s] for s in stats]
        # Error bars show the lowest and highest run (absent for a single run).
        lows = [values[j] - summary[mode]["spread_ms"][s][0] for j, s in enumerate(stats)]
        highs = [summary[mode]["spread_ms"][s][1] - values[j] for j, s in enumerate(stats)]
        ax.bar(
            [x + i * width for x in range(len(stats))],
            values,
            width,
            yerr=[lows, highs] if summary[mode]["runs"] > 1 else None,
            capsize=3,
            label=f"{mode} ({summary[mode]['runs']} run{'s' if summary[mode]['runs'] > 1 else ''})",
        )
    ax.set_xticks([x + width * (len(modes) - 1) / 2 for x in range(len(stats))], stats)
    ax.set_ylabel("latency (ms), median of runs")
    ax.set_title("End-to-end latency by data-plane mode")
    ax.legend()
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return True


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(__doc__)
        return 2
    folder = Path(args[0])
    results = load_results(folder)
    if not results:
        print(f"No results found in {folder}", file=sys.stderr)
        return 1
    table = markdown(results, load_resources(folder))
    (folder / "summary.md").write_text(table)
    print(table)
    if chart(results, folder / "latency.png"):
        print(f"Chart: {folder / 'latency.png'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
