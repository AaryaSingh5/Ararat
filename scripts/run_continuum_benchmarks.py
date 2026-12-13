#!/usr/bin/env python3
"""
Compute Continuum empirical benchmark suite for Ararat.
Executes live measurements against Neo4j 5.26, PostgreSQL 16.16, compiled Mojo 0.26.3,
and the Python LFP data-plane modules:
  1. 3-tier Compute Continuum placement spillover & O(|V|*|E|) Mojo heuristic scaling
  2. Multi-hop DHG traversal & hot-swap scaling (10..250 nodes: Neo4j vs PostgreSQL)
  3. Contention-Spread window ablation (W in {1, 4, 8, 16, 32, 64} at d=16 workers)
  4. Sync vs Async thin-edge closed-loop latency across injected Continuum WAN RTTs
  5. Multi-stream 30 kHz LFP telemetry uplink scaling (1..16 concurrent sensor streams)
Exports scripts/continuum_results.json.
"""

import json
import math
import os
import statistics
import subprocess
import sys
import threading
import time

from neo4j import GraphDatabase
from neo4j.exceptions import TransientError

try:
    import psycopg2
except ImportError:
    import psycopg as psycopg2  # type: ignore

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "neuromod-pm")))

import plant_model  # noqa: E402
from scripts import feature_extractor  # noqa: E402

NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASS = os.getenv("NEO4J_PASSWORD", "araratbench")
PG_DSN = os.getenv("PG_DSN", "host=localhost port=5432 dbname=ararat user=postgres password=araratbench")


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


def ensure_neo4j_indexes(driver):
    with driver.session() as s:
        s.run("CREATE INDEX service_node_status IF NOT EXISTS FOR (n:ServiceNode) ON (n.status)")
        s.run("CREATE INDEX service_node_id IF NOT EXISTS FOR (n:ServiceNode) ON (n.id)")
        s.run("CREATE INDEX hyperedge_id IF NOT EXISTS FOR (e:Hyperedge) ON (e.id)")
        s.run("CREATE INDEX hyperedge_status IF NOT EXISTS FOR (e:Hyperedge) ON (e.status)")
        s.run("CREATE INDEX network_node_id IF NOT EXISTS FOR (n:NetworkNode) ON (n.id)")


def bench_mojo_continuum(driver):
    """Runs compiled Mojo 3-tier spillover + scaling sweep and measures Neo4j :MAPPED_TO write."""
    ensure_neo4j_indexes(driver)
    mapping_times = []
    with driver.session() as s:
        s.run("MATCH (n) DETACH DELETE n")
        s.run("CREATE (:ServiceNode {id: 0, status: 'PENDING'})")
        s.run("CREATE (:NetworkNode {id: 1, name: 'Paris'})")
        for idx in range(60):
            s.run("MATCH (:ServiceNode {id: 0})-[r:MAPPED_TO]->(:NetworkNode) DELETE r")
            t0 = time.perf_counter_ns()
            s.run("MATCH (s:ServiceNode {id: 0}), (n:NetworkNode {id: 1}) CREATE (s)-[:MAPPED_TO]->(n)")
            t1 = time.perf_counter_ns()
            if idx >= 10:
                mapping_times.append((t1 - t0) / 1e6)

    mojo_cmd = ["pixi", "run", "mojo", "-I", ".", "scripts/bench_heuristic.mojo"]
    res = subprocess.run(mojo_cmd, capture_output=True, text=True, check=True)
    mojo_data = json.loads(res.stdout.strip().splitlines()[-1])
    mojo_data["neo4j_mapping_write"] = summarize(mapping_times)
    return mojo_data


def bench_dhg_scaling(driver, pg_conn, sizes=(10, 25, 50, 100, 250), warmup=5, iters=30):
    """Measures Neo4j 5.26 vs PostgreSQL 16.16 DHG dicycle detection, pruning, and hot-swap."""
    results = []
    ensure_neo4j_indexes(driver)

    for num_nodes in sizes:
        edges = []
        eid = 0
        for i in range(num_nodes - 1):
            dests = [i + 1]
            if i % 10 == 0 and i + 5 < num_nodes:
                dests.append(i + 5)
            edges.append((eid, i, dests))
            eid += 1

        cycle_nodes = []
        if num_nodes == 10:
            edges.append((eid, 3, [1]))
            eid += 1
            cycle_nodes = [1, 2, 3]
            fail_id = 5
        else:
            fail_id = num_nodes - 6
            for base in range(2, num_nodes - 8, 10):
                edges.append((eid, base + 3, [base]))
                eid += 1
                cycle_nodes.extend([base, base + 1, base + 2, base + 3])

        with driver.session() as s:
            s.run("MATCH (n) DETACH DELETE n")
            s.run("UNWIND range(0, $n - 1) AS i CREATE (:ServiceNode {id: i, status: 'PENDING'})", n=num_nodes)
            for edge_id, src, dests in edges:
                s.run(
                    "MATCH (a:ServiceNode {id: $src}) "
                    "CREATE (e:Hyperedge {id: $eid, status: 'IDLE', is_blocking: 1}) "
                    "CREATE (a)-[:OUTFLOW]->(e) "
                    "WITH e UNWIND $dests AS d "
                    "MATCH (b:ServiceNode {id: d}) CREATE (e)-[:INFLOW]->(b)",
                    src=src, eid=edge_id, dests=dests,
                )

        with pg_conn.cursor() as cur:
            cur.execute("DROP TABLE IF EXISTS dhg_inflow, dhg_hyperedges, dhg_nodes")
            cur.execute("CREATE TABLE dhg_nodes (id INT PRIMARY KEY, status TEXT NOT NULL)")
            cur.execute("CREATE TABLE dhg_hyperedges (id INT PRIMARY KEY, source_id INT NOT NULL REFERENCES dhg_nodes(id))")
            cur.execute("CREATE TABLE dhg_inflow (edge_id INT NOT NULL REFERENCES dhg_hyperedges(id), dest_id INT NOT NULL REFERENCES dhg_nodes(id), PRIMARY KEY (edge_id, dest_id))")
            cur.execute("CREATE INDEX idx_dhg_he_src ON dhg_hyperedges(source_id)")
            cur.execute("CREATE INDEX idx_dhg_in_dst ON dhg_inflow(dest_id)")
            cur.executemany("INSERT INTO dhg_nodes (id, status) VALUES (%s, 'PENDING')", [(i,) for i in range(num_nodes)])
            cur.executemany("INSERT INTO dhg_hyperedges (id, source_id) VALUES (%s, %s)", [(e[0], e[1]) for e in edges])
            inflow_rows = [(e[0], d) for e in edges for d in e[2]]
            cur.executemany("INSERT INTO dhg_inflow (edge_id, dest_id) VALUES (%s, %s)", inflow_rows)
        pg_conn.commit()

        neo_cycle_q = (
            "MATCH (n:ServiceNode) "
            "WHERE EXISTS { (n)-[:OUTFLOW|INFLOW*2..12]->(n) } "
            "RETURN n.id AS id"
        )
        pg_cycle_q = (
            "WITH RECURSIVE reach(start_id, curr_id, depth) AS ("
            "  SELECT h.source_id, i.dest_id, 1 "
            "  FROM dhg_hyperedges h JOIN dhg_inflow i ON h.id = i.edge_id "
            "  UNION ALL "
            "  SELECT r.start_id, i.dest_id, r.depth + 1 "
            "  FROM reach r JOIN dhg_hyperedges h ON r.curr_id = h.source_id "
            "  JOIN dhg_inflow i ON h.id = i.edge_id "
            "  WHERE r.depth < 6 AND r.curr_id <> r.start_id"
            ") SELECT DISTINCT start_id FROM reach WHERE curr_id = start_id"
        )

        neo_cycle_ms, pg_cycle_ms = [], []
        with driver.session() as s:
            for idx in range(warmup + iters):
                t0 = time.perf_counter_ns()
                neo_rows = sorted([r["id"] for r in s.run(neo_cycle_q)])
                t1 = time.perf_counter_ns()
                if idx >= warmup:
                    neo_cycle_ms.append((t1 - t0) / 1e6)

        with pg_conn.cursor() as cur:
            for idx in range(warmup + iters):
                t0 = time.perf_counter_ns()
                cur.execute(pg_cycle_q)
                pg_rows = sorted([r[0] for r in cur.fetchall()])
                t1 = time.perf_counter_ns()
                if idx >= warmup:
                    pg_cycle_ms.append((t1 - t0) / 1e6)

        assert neo_rows == pg_rows == sorted(cycle_nodes), f"Cycle mismatch at N={num_nodes}: {neo_rows} vs {pg_rows}"

        neo_prune_q = (
            "MATCH (failed:ServiceNode {id: $fid}) "
            "MATCH (failed)-[:OUTFLOW|INFLOW*2..20]->(downstream:ServiceNode) "
            "WHERE downstream <> failed AND NOT (downstream)-[:OUTFLOW|INFLOW*2..20]->(failed) "
            "SET downstream.status = 'BLOCKED' "
            "RETURN DISTINCT downstream.id AS id"
        )
        pg_prune_q = (
            "WITH RECURSIVE ds(nid, depth) AS ("
            "  SELECT i.dest_id, 1 FROM dhg_hyperedges h JOIN dhg_inflow i ON h.id = i.edge_id WHERE h.source_id = %s "
            "  UNION "
            "  SELECT i.dest_id, ds.depth + 1 FROM ds JOIN dhg_hyperedges h ON ds.nid = h.source_id JOIN dhg_inflow i ON h.id = i.edge_id WHERE ds.depth < 10"
            ") "
            "UPDATE dhg_nodes SET status = 'BLOCKED' WHERE id IN (SELECT nid FROM ds WHERE nid <> %s) RETURNING id"
        )

        neo_prune_ms, pg_prune_ms = [], []
        with driver.session() as s:
            for idx in range(warmup + iters):
                s.run("MATCH (n:ServiceNode) WHERE n.id > $fid SET n.status = 'PENDING'", fid=fail_id)
                t0 = time.perf_counter_ns()
                neo_p = sorted([r["id"] for r in s.run(neo_prune_q, fid=fail_id)])
                t1 = time.perf_counter_ns()
                if idx >= warmup:
                    neo_prune_ms.append((t1 - t0) / 1e6)

        with pg_conn.cursor() as cur:
            for idx in range(warmup + iters):
                cur.execute("UPDATE dhg_nodes SET status = 'PENDING' WHERE id > %s", (fail_id,))
                pg_conn.commit()
                t0 = time.perf_counter_ns()
                cur.execute(pg_prune_q, (fail_id, fail_id))
                pg_p = sorted([r[0] for r in cur.fetchall()])
                pg_conn.commit()
                t1 = time.perf_counter_ns()
                if idx >= warmup:
                    pg_prune_ms.append((t1 - t0) / 1e6)

        expected_tail = list(range(fail_id + 1, num_nodes))
        assert neo_p == pg_p == expected_tail, f"Prune mismatch at N={num_nodes}: {neo_p} vs {pg_p}"

        hotswap_q = (
            "MATCH (e:Hyperedge {id: 0}) "
            "OPTIONAL MATCH (e)-[r_out:INFLOW]->(:ServiceNode) DELETE r_out "
            "WITH DISTINCT e UNWIND [1, 2] AS d "
            "MATCH (dst:ServiceNode {id: d}) CREATE (e)-[:INFLOW]->(dst) "
            "SET e.is_blocking = 0, e.status = 'ACTIVE' RETURN e.id AS id"
        )
        neo_hotswap_ms = []
        with driver.session() as s:
            for idx in range(warmup + iters):
                t0 = time.perf_counter_ns()
                s.run(hotswap_q).consume()
                t1 = time.perf_counter_ns()
                if idx >= warmup:
                    neo_hotswap_ms.append((t1 - t0) / 1e6)

        results.append({
            "nodes": num_nodes,
            "hyperedges": len(edges),
            "cycle_nodes": len(neo_rows),
            "neo4j_dicycle": summarize(neo_cycle_ms),
            "postgres_dicycle": summarize(pg_cycle_ms),
            "neo4j_prune": summarize(neo_prune_ms),
            "postgres_prune": summarize(pg_prune_ms),
            "neo4j_hotswap": summarize(neo_hotswap_ms),
        })
        print(f"[DHG Scale N={num_nodes}] Neo cycle={results[-1]['neo4j_dicycle']['mean_ms']:.2f} ms, "
              f"PG cycle={results[-1]['postgres_dicycle']['mean_ms']:.2f} ms, "
              f"Neo prune={results[-1]['neo4j_prune']['mean_ms']:.2f} ms, "
              f"HotSwap={results[-1]['neo4j_hotswap']['mean_ms']:.2f} ms")
    return results


def bench_window_ablation(driver, windows=(1, 4, 8, 16, 32, 64), num_daemons=16, num_tasks=160):
    """Sweeps candidate window W at d=16 concurrent workers on live Neo4j 5.26."""
    ensure_neo4j_indexes(driver)
    claim_q = (
        "MATCH (n:ServiceNode {status: 'PENDING'}) "
        "WITH collect(n)[0..$window] AS cands "
        "WITH cands, size(cands) AS sz WHERE sz > 0 "
        "WITH cands[$worker_slot % sz] AS n "
        "SET n._claim_lock = $worker_id "
        "WITH n WHERE n.status = 'PENDING' "
        "SET n.status = 'RUNNING', n.claimed_by = $worker_id "
        "REMOVE n._claim_lock "
        "RETURN n.id AS id"
    )

    out = []
    for w in windows:
        with driver.session() as s:
            s.run("MATCH (n:ServiceNode) DETACH DELETE n")
            s.run(
                "UNWIND range(0, $n - 1) AS i "
                "CREATE (:ServiceNode {id: i, name: 'Task-' + toString(i), status: 'PENDING'})",
                n=num_tasks,
            )

        latencies_ms = []
        claimed_ids = []
        retry_counts = [0]
        transient_counts = [0]
        lock = threading.Lock()
        barrier = threading.Barrier(num_daemons)

        def worker(wid):
            worker_name = f"ablation-w{w}-{wid}"
            local_lat, local_ids = [], []
            local_retries, local_transients = 0, 0
            with driver.session() as session:
                barrier.wait()
                while True:
                    t0 = time.perf_counter_ns()
                    claimed = False
                    exhausted = False
                    while not claimed:
                        try:
                            rec = session.run(
                                claim_q,
                                worker_id=worker_name,
                                worker_slot=wid,
                                window=w,
                            ).single()
                            if rec is not None:
                                t1 = time.perf_counter_ns()
                                local_lat.append((t1 - t0) / 1e6)
                                local_ids.append(int(rec["id"]))
                                claimed = True
                            else:
                                rem = session.run("MATCH (n:ServiceNode {status: 'PENDING'}) RETURN count(n) AS c").single()["c"]
                                if rem == 0:
                                    exhausted = True
                                    break
                                local_retries += 1
                        except TransientError:
                            local_transients += 1
                            local_retries += 1
                    if exhausted:
                        break
            with lock:
                latencies_ms.extend(local_lat)
                claimed_ids.extend(local_ids)
                retry_counts[0] += local_retries
                transient_counts[0] += local_transients

        t_wall0 = time.perf_counter()
        threads = [threading.Thread(target=worker, args=(i,)) for i in range(num_daemons)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        wall_s = time.perf_counter() - t_wall0

        assert len(claimed_ids) == num_tasks, f"Expected {num_tasks} claims for W={w}, got {len(claimed_ids)}"
        assert len(set(claimed_ids)) == num_tasks, f"Duplicate claim detected for W={w}!"

        stats = summarize(latencies_ms)
        stats["window"] = w
        stats["daemons"] = num_daemons
        stats["throughput_tasks_s"] = round(num_tasks / wall_s, 2)
        stats["recheck_retries"] = retry_counts[0]
        stats["transient_errors"] = transient_counts[0]
        stats["zero_duplicate_claims"] = True
        out.append(stats)
        print(f"[Window Ablation d=16 W={w:2d}] mean={stats['mean_ms']:.2f} ms, "
              f"tput={stats['throughput_tasks_s']:.1f} tasks/s, retries={stats['recheck_retries']}")
    return out


def bench_sync_async_continuum_rtt(driver, rtt_tiers_ms=(0, 5, 20, 50), aux_sink_ms=25.0, warmup=3, iters=20):
    """
    Executes a live 4-node closed-loop workflow + auxiliary telemetry logger (25 ms sink)
    comparing Sync (is_blocking=1, CONFIRMED) vs Async thin edge (is_blocking=0, ASYNC_EMITTED)
    across injected Compute Continuum control-plane RTT tiers (0, 5, 20, 50 ms per Neo4j step).
    """
    ensure_neo4j_indexes(driver)
    results = []

    def run_tx(session, query, rtt_ms, **params):
        if rtt_ms > 0:
            time.sleep(rtt_ms / 1000.0)
        return list(session.run(query, **params))

    claim_node_q = (
        "MATCH (n:ServiceNode {id: $nid, status: 'PENDING'}) "
        "WHERE NOT (n)<-[:INFLOW]-(:Hyperedge {status: 'IDLE'}) "
        "SET n._claim_lock = 'worker-0' "
        "WITH n WHERE n.status = 'PENDING' "
        "SET n.status = 'RUNNING' REMOVE n._claim_lock RETURN n.id AS id"
    )
    complete_node_q = (
        "MATCH (n:ServiceNode {id: $nid}) "
        "SET n.status = 'COMPLETED' "
        "WITH n OPTIONAL MATCH (n)-[:OUTFLOW]->(e:Hyperedge) "
        "SET e.status = 'ACTIVE', "
        "    e.ack_status = CASE WHEN e.is_blocking = 1 THEN 'CONFIRMED' ELSE 'ASYNC_EMITTED' END "
        "RETURN count(e) AS edges_updated"
    )
    reset_nodes_q = "MATCH (n:ServiceNode) SET n.status = 'PENDING'"
    reset_edges_q = (
        "MATCH (e:Hyperedge) "
        "SET e.status = CASE WHEN e.is_feedback = true THEN 'ACTIVE' ELSE 'IDLE' END"
    )

    for rtt_ms in rtt_tiers_ms:
        mode_stats = {}
        for mode_name, is_blocking in (("sync", 1), ("async", 0)):
            with driver.session() as s:
                s.run("MATCH (n) DETACH DELETE n")
                for nid in range(5):
                    s.run("CREATE (:ServiceNode {id: $nid, status: 'PENDING'})", nid=nid)
                # Critical loop: 0->1->2->3->0 (feedback active), plus thin edge 0->4
                edges = [
                    (0, 0, [1], 1, False),
                    (1, 1, [2], 1, False),
                    (2, 2, [3], 1, False),
                    (3, 3, [0], 1, True),
                    (4, 0, [4], is_blocking, False),
                ]
                for eid, src, dsts, blk, fb in edges:
                    s.run(
                        "MATCH (a:ServiceNode {id: $src}) "
                        "CREATE (e:Hyperedge {id: $eid, is_blocking: $blk, is_feedback: $fb, status: $st}) "
                        "CREATE (a)-[:OUTFLOW]->(e) "
                        "WITH e UNWIND $dsts AS d "
                        "MATCH (b:ServiceNode {id: d}) CREATE (e)-[:INFLOW]->(b)",
                        src=src, eid=eid, blk=blk, fb=fb, st=("ACTIVE" if fb else "IDLE"), dsts=dsts,
                    )

            cycle_times = []
            with driver.session() as s:
                for idx in range(warmup + iters):
                    s.run(reset_nodes_q).consume()
                    s.run(reset_edges_q).consume()
                    bg_threads = []
                    t0 = time.perf_counter_ns()
                    # Node 0 executes sensing
                    run_tx(s, claim_node_q, rtt_ms, nid=0)
                    run_tx(s, complete_node_q, rtt_ms, nid=0)

                    # Node 4 auxiliary logger sink (25 ms cloud/disk flush)
                    if is_blocking == 1:
                        run_tx(s, claim_node_q, rtt_ms, nid=4)
                        time.sleep(aux_sink_ms / 1000.0)
                        run_tx(s, complete_node_q, rtt_ms, nid=4)
                    else:
                        def bg_logger():
                            with driver.session() as bs:
                                run_tx(bs, claim_node_q, rtt_ms, nid=4)
                                time.sleep(aux_sink_ms / 1000.0)
                                run_tx(bs, complete_node_q, rtt_ms, nid=4)
                        bt = threading.Thread(target=bg_logger)
                        bt.start()
                        bg_threads.append(bt)

                    # Critical closed loop continues 1 -> 2 -> 3
                    for nid in (1, 2, 3):
                        run_tx(s, claim_node_q, rtt_ms, nid=nid)
                        run_tx(s, complete_node_q, rtt_ms, nid=nid)

                    t1 = time.perf_counter_ns()
                    for bt in bg_threads:
                        bt.join()
                    if idx >= warmup:
                        cycle_times.append((t1 - t0) / 1e6)

            mode_stats[mode_name] = summarize(cycle_times)

        reduction_pct = round(
            (1.0 - (mode_stats["async"]["mean_ms"] / mode_stats["sync"]["mean_ms"])) * 100.0,
            2,
        )
        results.append({
            "injected_rtt_ms": rtt_ms,
            "aux_sink_ms": aux_sink_ms,
            "sync": mode_stats["sync"],
            "async": mode_stats["async"],
            "async_reduction_pct": reduction_pct,
        })
        print(f"[Sync vs Async RTT={rtt_ms:2d} ms] Sync={mode_stats['sync']['mean_ms']:.2f} ms, "
              f"Async={mode_stats['async']['mean_ms']:.2f} ms (-{reduction_pct:.2f}%)")
    return results


def bench_telemetry_uplink_scaling(stream_counts=(1, 2, 4, 8, 16)):
    """Executes real 30 kHz 4-ch LFP generation and biomarker extraction across 1..16 concurrent streams."""
    results = []
    for k in stream_counts:
        t0 = time.perf_counter_ns()
        raw_bytes_total = 0
        edge_bytes_total = 0
        for ch_seed in range(k):
            payload = plant_model.generate_lfp_stream(
                duration_s=1.0, sample_rate_hz=30000, channels=4, stimulation_amp=1.5 + 0.05 * ch_seed, seed=ch_seed
            )
            feats = feature_extractor.extract_features_from_lfp_payload(payload)
            raw_bytes_total += int(feats["raw_payload_bytes"])
            edge_bytes_total += int(feats["biomarker_payload_bytes"])
        t1 = time.perf_counter_ns()

        raw_mbps = (raw_bytes_total * 8.0) / 1e6
        edge_mbps = (edge_bytes_total * 8.0) / 1e6
        filt_pct = (1.0 - (edge_bytes_total / raw_bytes_total)) * 100.0
        results.append({
            "streams": k,
            "raw_bytes_per_s": raw_bytes_total,
            "edge_bytes_per_s": edge_bytes_total,
            "raw_mbps": round(raw_mbps, 4),
            "edge_mbps": round(edge_mbps, 6),
            "filtration_pct": round(filt_pct, 4),
            "extract_time_ms": round((t1 - t0) / 1e6, 2),
        })
        print(f"[Telemetry Streams={k:2d}] Raw={raw_mbps:.3f} Mbps, Edge={edge_mbps:.5f} Mbps "
              f"({filt_pct:.2f}%), compute={results[-1]['extract_time_ms']:.1f} ms")
    return results


def main():
    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASS))
    pg_conn = psycopg2.connect(PG_DSN)
    try:
        driver.verify_connectivity()
        mojo_continuum = bench_mojo_continuum(driver)
        dhg_scaling = bench_dhg_scaling(driver, pg_conn)
        window_ablation = bench_window_ablation(driver)
        sync_async_rtt = bench_sync_async_continuum_rtt(driver)
        telemetry_scaling = bench_telemetry_uplink_scaling()

        payload = {
            "mojo_continuum": mojo_continuum,
            "dhg_scaling": dhg_scaling,
            "window_ablation": window_ablation,
            "sync_async_continuum_rtt": sync_async_rtt,
            "telemetry_uplink_scaling": telemetry_scaling,
        }
        out_path = os.path.join(os.path.dirname(__file__), "continuum_results.json")
        with open(out_path, "w") as f:
            json.dump(payload, f, indent=2)
        print(f"Saved Compute Continuum benchmark outputs to {out_path}")
    finally:
        driver.close()
        pg_conn.close()


if __name__ == "__main__":
    main()
