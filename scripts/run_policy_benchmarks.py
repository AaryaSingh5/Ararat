#!/usr/bin/env python3
"""
Energy-, Carbon-, and Cost-Aware Placement Policy Benchmark Suite for Ararat.
Executes compiled Mojo placement policy comparisons (3-tier Compute Continuum
and 12-city EuropeanCoreTopology), sweeps the (eta_w, kappa_w) Pareto frontier,
and measures live GET /policy and POST /policy Northbound HTTP endpoints over Neo4j 5.26.
Exports scripts/policy_results.json.
"""

import json
import math
import os
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import HTTPServer

from neo4j import GraphDatabase

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from scripts.northbound_api import VALID_POLICIES, make_handler  # noqa: E402

NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASS = os.getenv("NEO4J_PASSWORD", "araratbench")


def summarize(samples_ms):
    arr = sorted(samples_ms)
    n = len(arr)
    mean = statistics.mean(arr)
    std = statistics.stdev(arr) if n > 1 else 0.0
    p95_idx = min(n - 1, int(math.ceil(0.95 * n)) - 1)
    p99_idx = min(n - 1, int(math.ceil(0.99 * n)) - 1)
    ci95 = (1.96 * std / math.sqrt(n)) if n > 1 else 0.0
    return {
        "n": n,
        "mean_ms": round(mean, 4),
        "std_ms": round(std, 4),
        "ci95_ms": round(ci95, 4),
        "median_ms": round(statistics.median(arr), 4),
        "p95_ms": round(arr[p95_idx], 4),
        "p99_ms": round(arr[p99_idx], 4),
        "min_ms": round(arr[0], 4),
        "max_ms": round(arr[-1], 4),
    }


def run_mojo_policy_suite():
    cmd = ["pixi", "run", "mojo", "-I", ".", "scripts/bench_heuristic.mojo"]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"Mojo benchmark failed (code {proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
    # stdout may contain other lines if pixi prints warnings; take last JSON line
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip().startswith("{")]
    if not lines:
        raise RuntimeError(f"Mojo benchmark produced no JSON output:\n{proc.stdout}\n{proc.stderr}")
    return json.loads(lines[-1])


def bench_northbound_policy_api(driver, n=50, warmup=5):
    with driver.session() as s:
        s.run("MATCH (p:ControlPolicy) DETACH DELETE p")

    server = HTTPServer(("127.0.0.1", 0), make_handler(driver))
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{port}"

    def _req(method, path, body_dict=None):
        data = None
        headers = {}
        if body_dict is not None:
            data = json.dumps(body_dict).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(f"{base}{path}", data=data, headers=headers, method=method)
        t0 = time.perf_counter_ns()
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                code = resp.status
                raw = resp.read().decode("utf-8")
        except urllib.error.HTTPError as err:
            code = err.code
            raw = err.read().decode("utf-8")
        dt_ms = (time.perf_counter_ns() - t0) / 1e6
        return code, json.loads(raw), dt_ms

    try:
        # Warmup
        for _ in range(warmup):
            _req("POST", "/policy", {"policy": "ENERGY_AWARE"})
            _req("GET", "/policy")

        get_times = []
        post_times = []
        bad_times = []
        for i in range(n):
            pol = VALID_POLICIES[i % len(VALID_POLICIES)]
            c1, b1, dt1 = _req("POST", "/policy", {"policy": pol})
            assert c1 == 200 and b1.get("policy") == pol
            post_times.append(dt1)

            c2, b2, dt2 = _req("GET", "/policy")
            assert c2 == 200 and b2.get("policy") == pol
            get_times.append(dt2)

            c3, _, dt3 = _req("POST", "/policy", {"policy": "INVALID_POLICY"})
            assert c3 == 400
            bad_times.append(dt3)

        return {
            "get_policy": summarize(get_times),
            "post_policy_200": summarize(post_times),
            "post_policy_400": summarize(bad_times),
        }
    finally:
        server.shutdown()
        server.server_close()


def main():
    print("[Policy Bench] Running compiled Mojo energy/carbon/cost benchmarks...")
    mojo_data = run_mojo_policy_suite()

    api_bench = None
    try:
        driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASS))
        driver.verify_connectivity()
        print("[Policy Bench] Running live Northbound GET/POST /policy benchmark over Neo4j 5.26...")
        api_bench = bench_northbound_policy_api(driver, n=50, warmup=5)
        driver.close()
    except Exception as exc:
        print(f"[Policy Bench] Skipping live Neo4j /policy HTTP timing: {exc}")

    out = {
        "eu12_paris_score": mojo_data["eu12_paris_score"],
        "eu12_london_score": mojo_data["eu12_london_score"],
        "continuum_mean_ms_baseline": mojo_data["continuum_spillover"]["fg_final_mean_lat_ms"],
        "continuum_policy_comparison": mojo_data["policy_comparison"],
        "european_carbon": mojo_data["european_carbon"],
        "pareto_sweep": mojo_data["pareto_sweep"],
        "northbound_policy_http": api_bench,
    }
    out_path = os.path.join(os.path.dirname(__file__), "policy_results.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(f"[Policy Bench] Saved results to {out_path}")

    print("\n--- 3-Tier Compute Continuum (16 Services) ---")
    for row in out["continuum_policy_comparison"]["services_16"]:
        print(
            f"  {row['policy']:15s} | lat={row['mean_lat_ms']:5.2f} ms | "
            f"P={row['total_power_w']:6.2f} W | C={row['total_carbon_g_hr']:6.2f} g/h | "
            f"cost=${row['total_cost_hr']:5.2f}/h | hosts={row['active_hosts']}/12 | "
            f"E/F/C={row['edge_count']}/{row['fog_count']}/{row['cloud_count']}"
        )

    print("\n--- 3-Tier Compute Continuum (28 Services) ---")
    for row in out["continuum_policy_comparison"]["services_28"]:
        print(
            f"  {row['policy']:15s} | lat={row['mean_lat_ms']:5.2f} ms | "
            f"P={row['total_power_w']:6.2f} W | C={row['total_carbon_g_hr']:6.2f} g/h | "
            f"cost=${row['total_cost_hr']:5.2f}/h | hosts={row['active_hosts']}/12 | "
            f"E/F/C={row['edge_count']}/{row['fog_count']}/{row['cloud_count']}"
        )

    print("\n--- EuropeanCoreTopology (20 Services, EEA 2023 Grid Intensities) ---")
    for row in out["european_carbon"]:
        print(
            f"  {row['policy']:15s} | P={row['total_power_w']:7.2f} W | "
            f"CO2={row['total_carbon_g_hr']:6.2f} g/h | mean_I={row['mean_grid_carbon_g_kwh']:5.1f} g/kWh | "
            f"cities={row['active_cities']:2d}/12 | deg={row['avg_city_degree']:.2f} | {row['city_counts']}"
        )

    if api_bench is not None:
        print("\n--- Northbound Policy HTTP Endpoints (Neo4j 5.26, N=50) ---")
        for k, v in api_bench.items():
            print(f"  {k:18s}: {v['mean_ms']:.2f} +/- {v['ci95_ms']:.2f} ms (p95={v['p95_ms']:.2f} ms)")


if __name__ == "__main__":
    main()
