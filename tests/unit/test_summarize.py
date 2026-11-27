"""Tests for bench/summarize.py, which turns benchmark runs into the comparison table."""

import json

import pytest

from tests.helpers import REPO_ROOT, load_module

summarize = load_module("bench_summarize", REPO_ROOT / "bench" / "summarize.py")


def run(p50, p99, requests=3000, error_rate=0.0, rps=50):
    return {
        "target_rps": rps,
        "duration": "60s",
        "requests": requests,
        "error_rate": error_rate,
        "latency_ms": {
            "avg": p50 + 1,
            "p50": p50,
            "p90": p50 + 2,
            "p95": p50 + 3,
            "p99": p99,
            "max": p99 + 10,
        },
    }


def write_mode(folder, mode, runs):
    (folder / f"{mode}.json").write_text(json.dumps({"mode": mode, "runs": runs}))


def test_combine_uses_median_and_pools_errors():
    combined = summarize.combine(
        [
            run(5.0, 10.0, requests=1000, error_rate=0.0),
            run(7.0, 30.0, requests=3000, error_rate=0.01),
            run(6.0, 20.0, requests=1000, error_rate=0.0),
        ]
    )
    assert combined["runs"] == 3
    assert combined["latency_ms"]["p50"] == 6.0  # median, not mean
    assert combined["latency_ms"]["p99"] == 20.0
    assert combined["spread_ms"]["p99"] == (10.0, 30.0)
    assert combined["requests"] == 5000
    assert combined["error_rate"] == pytest.approx(30 / 5000)  # weighted by requests


def test_load_results_accepts_old_single_run_format(tmp_path):
    (tmp_path / "none.json").write_text(json.dumps({"mode": "none", "result": run(5.0, 11.0)}))
    write_mode(tmp_path, "sidecar", [run(6.0, 12.0), run(6.5, 13.0)])
    results = summarize.load_results(tmp_path)
    assert list(results) == ["none", "sidecar"]
    assert len(results["none"]) == 1 and len(results["sidecar"]) == 2


def test_load_resources_splits_app_and_mesh(tmp_path):
    (tmp_path / "resources.csv").write_text(
        "mode,run,elapsed_s,pod,container,cpu_millicores,memory_mib\n"
        "sidecar,1,10,frontend-a,frontend,100,50\n"
        "sidecar,1,10,frontend-a,istio-proxy,20,40\n"
        "sidecar,1,20,frontend-a,frontend,200,50\n"
        "sidecar,1,20,frontend-a,istio-proxy,40,40\n"
        "ambient,1,10,frontend-b,frontend,90,50\n"
        "ambient,1,10,ztunnel-xyz,istio-proxy,30,20\n"
        "ambient,1,10,bad-row,frontend,n/a,1\n"
    )
    res = summarize.load_resources(tmp_path)
    assert res["sidecar"]["app_cpu"] == 150  # mean of 100 and 200
    assert res["sidecar"]["mesh_cpu"] == 30
    assert res["sidecar"]["mesh_mem"] == 40
    assert res["ambient"]["mesh_cpu"] == 30  # ztunnel counts as mesh
    assert res["ambient"]["app_cpu"] == 90  # unparsable row skipped


def test_load_resources_without_run_column(tmp_path):
    # resources.csv written before REPEATS existed has no "run" column.
    (tmp_path / "resources.csv").write_text(
        "mode,elapsed_s,pod,container,cpu_millicores,memory_mib\nnone,10,frontend-a,frontend,120,60\n"
    )
    assert summarize.load_resources(tmp_path)["none"]["app_cpu"] == 120


def test_markdown_compares_with_no_mesh(tmp_path):
    write_mode(tmp_path, "none", [run(5.0, 10.0)])
    write_mode(tmp_path, "sidecar", [run(6.0, 15.0), run(6.0, 14.0), run(7.0, 16.0)])
    table = summarize.markdown(summarize.load_results(tmp_path), {})
    rows = [line for line in table.splitlines() if line.startswith("| none") or line.startswith("| sidecar")]
    assert rows[0].startswith("| none | 1 | 3000 |")
    assert "6.00 (+20%)" in rows[1]  # p50 median 6.0 vs 5.0
    assert "15.00 (+50%)" in rows[1]  # p99 median 15.0 vs 10.0
    assert "14.00-16.00" in rows[1]  # p99 range across runs
    assert "| - |" in rows[0]  # no range for a single run


def test_main_writes_summary_and_handles_empty_folder(tmp_path, capsys):
    assert summarize.main([str(tmp_path)]) == 1
    write_mode(tmp_path, "none", [run(5.0, 10.0)])
    assert summarize.main([str(tmp_path)]) == 0
    assert "| none |" in (tmp_path / "summary.md").read_text()
    assert summarize.main([]) == 2
