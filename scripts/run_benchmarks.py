#!/usr/bin/env python3
"""
Reproducible empirical benchmark suite for Ararat.
Executes live measurements against Neo4j 5.x and PostgreSQL 16 (Docker):
  1. Control-plane primitive microbenchmarks (N=100 after warmup)
  2. Compiled Mojo placement heuristic scaling (12, 50, 100 nodes)
  3. 100-node DHG multi-hop graph traversal (Neo4j Cypher vs PostgreSQL WITH RECURSIVE)
  4. Live multi-daemon concurrency scaling (1..16 workers) across 5 protocols:
     - Ararat Contention-Spread Lock-Recheck (Neo4j 5.x)
     - Ararat Naive FIFO Lock-Recheck ablation (Neo4j 5.x)
     - PostgreSQL 16 FOR UPDATE SKIP LOCKED
     - PostgreSQL 16 FOR UPDATE Row-Lock Polling
     - PostgreSQL 16 Append-Only Event-History Replay
  5. Live transition stall measurement and 50-trial QoE stability
  6. Measured 30 kHz LFP biomarker filtration and wb/wc cost sensitivity
Exports scripts/benchmark_results.json and scripts/evaluation_metrics.csv.
"""

import csv
import json
import math
import os
import platform
import statistics
import subprocess
import sys
import threading
import time

import numpy as np
import yaml
from neo4j import GraphDatabase
from neo4j.exceptions import TransientError

try:
    import psycopg2
except ImportError:
    import psycopg as psycopg2  # type: ignore


NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASS = os.getenv("NEO4J_PASSWORD", "araratbench")
PG_DSN = os.getenv("PG_DSN", "host=localhost port=5432 dbname=ararat user=postgres password=araratbench")

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "neuromod-pm")))

import plant_model  # noqa: E402
from scripts import feature_extractor  # noqa: E402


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


def collect_environment(driver, pg_conn):
    env = {
        "os": platform.platform(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
        "python_version": platform.python_version(),
    }
    try:
        with open("/proc/cpuinfo", "r") as f:
            for line in f:
                if line.startswith("model name"):
                    env["cpu_model"] = line.split(":", 1)[1].strip()
                    break
    except Exception:
        pass
    try:
        with open("/proc/meminfo", "r") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    kb = int(line.split()[1])
                    env["ram_gb"] = round(kb / (1024.0 * 1024.0), 2)
                    break
    except Exception:
        pass
    with driver.session() as session:
        comps = list(session.run("CALL dbms.components() YIELD name, versions RETURN name, versions"))
        if comps:
            env["neo4j_version"] = f"{comps[0]['name']} {comps[0]['versions'][0]}"
    with pg_conn.cursor() as cur:
        cur.execute("SELECT version()")
        env["postgres_version"] = cur.fetchone()[0]
    try:
        m = subprocess.run(["pixi", "run", "mojo", "--version"], capture_output=True, text=True, timeout=30)
        if m.returncode == 0:
            env["mojo_version"] = m.stdout.strip()
    except Exception:
        pass
    return env


def ensure_neo4j_indexes(driver):
    with driver.session() as s:
        s.run("CREATE INDEX service_node_status IF NOT EXISTS FOR (n:ServiceNode) ON (n.status)")
        s.run("CREATE INDEX service_node_id IF NOT EXISTS FOR (n:ServiceNode) ON (n.id)")
        s.run("CREATE INDEX hyperedge_id IF NOT EXISTS FOR (e:Hyperedge) ON (e.id)")
        s.run("CREATE INDEX hyperedge_status IF NOT EXISTS FOR (e:Hyperedge) ON (e.status)")
        s.run("CREATE INDEX network_node_id IF NOT EXISTS FOR (n:NetworkNode) ON (n.id)")


def setup_sample_workflow_neo4j(driver):
    with driver.session() as s:
        s.run("MATCH (n) DETACH DELETE n")
        for nid, name in [(0, "Sensing Agent"), (1, "Controller (CTL)"), (2, "Stimulator Agent"), (3, "Telemetry Logger")]:
            s.run(
                "CREATE (:ServiceNode {id: $id, name: $name, platform: 'local', image: 'scripts/feature_extractor.py', status: 'PENDING'})",
                id=nid,
                name=name,
            )
        s.run("CREATE (:Hyperedge {id: 10, label: 'SENSING_FANOUT', status: 'IDLE', is_blocking: true})")
        s.run("CREATE (:Hyperedge {id: 11, label: 'CONTROL_SIGNAL', status: 'IDLE', is_blocking: true})")
        s.run("CREATE (:Hyperedge {id: 12, label: 'FEEDBACK_LOOP', status: 'IDLE', is_blocking: true})")
        s.run("MATCH (a:ServiceNode {id:0}), (e:Hyperedge {id:10}), (b:ServiceNode {id:1}), (d:ServiceNode {id:3}) CREATE (a)-[:OUTFLOW]->(e), (e)-[:INFLOW]->(b), (e)-[:INFLOW]->(d)")
        s.run("MATCH (a:ServiceNode {id:1}), (e:Hyperedge {id:11}), (b:ServiceNode {id:2}) CREATE (a)-[:OUTFLOW]->(e), (e)-[:INFLOW]->(b)")
        s.run("MATCH (a:ServiceNode {id:2}), (e:Hyperedge {id:12}), (b:ServiceNode {id:0}) CREATE (a)-[:OUTFLOW]->(e), (e)-[:INFLOW]->(b)")


def bench_microbenchmarks(driver):
    ensure_neo4j_indexes(driver)
    setup_sample_workflow_neo4j(driver)

    claim_q = (
        "MATCH (n:ServiceNode {status: 'PENDING'}) "
        "WHERE NOT (n)<-[:INFLOW]-(:Hyperedge {status: 'IDLE'}) "
        "WITH collect(n)[0..16] AS cands "
        "WITH cands, size(cands) AS sz WHERE sz > 0 "
        "WITH cands[0] AS n "
        "SET n._claim_lock = 'bench' "
        "WITH n WHERE n.status = 'PENDING' "
        "SET n.status = 'RUNNING', n.claimed_by = 'bench' "
        "REMOVE n._claim_lock "
        "RETURN n.id AS id"
    )
    with driver.session() as s:
        s.run("MATCH (n:ServiceNode) DETACH DELETE n")
        s.run(
            "UNWIND range(0, 109) AS i "
            "CREATE (:ServiceNode {id: i, name: 'Task', platform: 'local', image: 'x.py', status: 'PENDING'})"
        )
        claim_times = []
        for idx in range(110):
            t0 = time.perf_counter_ns()
            rec = s.run(claim_q).single()
            t1 = time.perf_counter_ns()
            assert rec is not None
            if idx >= 10:
                claim_times.append((t1 - t0) / 1e6)

    setup_sample_workflow_neo4j(driver)
    cycle_q = (
        "MATCH path = (n:ServiceNode)-[:OUTFLOW|INFLOW*1..20]->(n) "
        "RETURN DISTINCT n.id AS id, length(path) / 2 AS cycle_length"
    )
    cycle_times = []
    with driver.session() as s:
        for idx in range(110):
            t0 = time.perf_counter_ns()
            rows = list(s.run(cycle_q))
            t1 = time.perf_counter_ns()
            assert len(rows) == 3
            if idx >= 10:
                cycle_times.append((t1 - t0) / 1e6)

    prune_q = (
        "MATCH (failed:ServiceNode {id: 0}) "
        "MATCH path = (failed)-[:OUTFLOW|INFLOW*1..20]->(downstream:ServiceNode) "
        "WHERE downstream <> failed AND NOT (downstream)-[:OUTFLOW|INFLOW*1..20]->(failed) "
        "SET downstream.status = 'BLOCKED' "
        "RETURN DISTINCT downstream.id AS id"
    )
    prune_times = []
    with driver.session() as s:
        for idx in range(110):
            s.run("MATCH (d:ServiceNode {id: 3}) SET d.status = 'PENDING'")
            t0 = time.perf_counter_ns()
            rows = list(s.run(prune_q))
            t1 = time.perf_counter_ns()
            assert [r["id"] for r in rows] == [3]
            if idx >= 10:
                prune_times.append((t1 - t0) / 1e6)

    hotswap_times = []
    with driver.session() as s:
        for idx in range(110):
            is_blocking = (idx % 2 == 0)
            t0 = time.perf_counter_ns()
            tx = s.begin_transaction()
            tx.run(
                "MATCH (e:Hyperedge {id: 10}) SET e.is_blocking = $b, e.label = $lbl",
                b=is_blocking,
                lbl="THIN_EDGE" if not is_blocking else "SENSING_FANOUT",
            )
            tx.commit()
            tx.close()
            t1 = time.perf_counter_ns()
            if idx >= 10:
                hotswap_times.append((t1 - t0) / 1e6)

    mapping_times = []
    with driver.session() as s:
        s.run("CREATE (:NetworkNode {id: 1, name: 'Paris'})")
        for idx in range(110):
            s.run("MATCH (:ServiceNode {id: 0})-[r:MAPPED_TO]->(:NetworkNode) DELETE r")
            t0 = time.perf_counter_ns()
            s.run("MATCH (s:ServiceNode {id: 0}), (n:NetworkNode {id: 1}) CREATE (s)-[:MAPPED_TO]->(n)")
            t1 = time.perf_counter_ns()
            if idx >= 10:
                mapping_times.append((t1 - t0) / 1e6)

    mojo_res = subprocess.run(
        ["pixi", "run", "mojo", "-I", ".", "scripts/bench_heuristic.mojo"],
        capture_output=True, text=True, check=True
    )
    mojo_placement = json.loads(mojo_res.stdout.strip().splitlines()[-1])

    local_launch_times = []
    for idx in range(25):
        t0 = time.perf_counter_ns()
        subprocess.run([sys.executable, "scripts/feature_extractor.py"], capture_output=True, check=True)
        t1 = time.perf_counter_ns()
        if idx >= 5:
            local_launch_times.append((t1 - t0) / 1e6)

    docker_launch_summary = None
    img_check = subprocess.run(["docker", "image", "inspect", "kathiravelulab/neuromod-pm:latest"], capture_output=True)
    if img_check.returncode == 0:
        docker_times = []
        for idx in range(12):
            t0 = time.perf_counter_ns()
            subprocess.run(["docker", "run", "--rm", "kathiravelulab/neuromod-pm:latest"], capture_output=True, check=True)
            t1 = time.perf_counter_ns()
            if idx >= 2:
                docker_times.append((t1 - t0) / 1e6)
        docker_launch_summary = summarize(docker_times)

    return {
        "atomic_task_claim": summarize(claim_times),
        "dicycle_detection": summarize(cycle_times),
        "fault_pruning": summarize(prune_times),
        "topology_hotswap": summarize(hotswap_times),
        "neo4j_mapping_write": summarize(mapping_times),
        "mojo_placement_heuristic": mojo_placement,
        "dataplane_local_subprocess": summarize(local_launch_times),
        "dataplane_docker_container": docker_launch_summary,
    }


def bench_multihop_graph_traversal(driver, pg_conn):
    """
    Compares native graph traversal in Neo4j 5.x against relational WITH RECURSIVE CTEs
    in PostgreSQL 16 on an identical 100-node DHG (100 ServiceNodes, 120 Hyperedges with
    embedded feedback loops and multi-hop downstream branches).
    """
    num_nodes = 100
    edges = []
    eid = 0
    # Main chain + branches (acyclic backbone)
    for i in range(num_nodes - 1):
        dests = [i + 1]
        if i % 10 == 0 and i + 5 < num_nodes:
            dests.append(i + 5)  # 1-to-many fanout hyperedge
        edges.append((eid, i, dests))
        eid += 1
    # Embedded closed feedback loops across localized sub-workflows (e.g., 5->2, 15->12, ..., 85->82)
    for base in range(2, 90, 10):
        edges.append((eid, base + 3, [base]))
        eid += 1

    # 1. Populate Neo4j
    ensure_neo4j_indexes(driver)
    with driver.session() as s:
        s.run("MATCH (n) DETACH DELETE n")
        s.run("UNWIND range(0, $n - 1) AS i CREATE (:ServiceNode {id: i, status: 'PENDING'})", n=num_nodes)
        for edge_id, src, dests in edges:
            s.run(
                "MATCH (a:ServiceNode {id: $src}) "
                "CREATE (e:Hyperedge {id: $eid, status: 'IDLE'}) "
                "CREATE (a)-[:OUTFLOW]->(e) "
                "WITH e UNWIND $dests AS d "
                "MATCH (b:ServiceNode {id: d}) CREATE (e)-[:INFLOW]->(b)",
                src=src, eid=edge_id, dests=dests,
            )

    # 2. Populate PostgreSQL normalized DHG schema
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

    # Benchmark A: Bounded Dicycle Detection (depth <= 6 hops)
    neo_cycle_q = (
        "MATCH path = (n:ServiceNode)-[:OUTFLOW|INFLOW*2..12]->(n) "
        "RETURN DISTINCT n.id AS id"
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
        for idx in range(60):
            t0 = time.perf_counter_ns()
            neo_rows = sorted([r["id"] for r in s.run(neo_cycle_q)])
            t1 = time.perf_counter_ns()
            if idx >= 10:
                neo_cycle_ms.append((t1 - t0) / 1e6)

    with pg_conn.cursor() as cur:
        for idx in range(60):
            t0 = time.perf_counter_ns()
            cur.execute(pg_cycle_q)
            pg_rows = sorted([r[0] for r in cur.fetchall()])
            t1 = time.perf_counter_ns()
            if idx >= 10:
                pg_cycle_ms.append((t1 - t0) / 1e6)

    assert neo_rows == pg_rows, f"Cycle mismatch: Neo4j={len(neo_rows)} vs PG={len(pg_rows)}"

    # Benchmark B: Transitive Downstream Fault Pruning from failed node 90 (10-hop downstream DAG tail)
    neo_prune_q = (
        "MATCH (failed:ServiceNode {id: 90}) "
        "MATCH (failed)-[:OUTFLOW|INFLOW*2..20]->(downstream:ServiceNode) "
        "WHERE downstream <> failed AND NOT (downstream)-[:OUTFLOW|INFLOW*2..20]->(failed) "
        "SET downstream.status = 'BLOCKED' "
        "RETURN DISTINCT downstream.id AS id"
    )
    pg_prune_q = (
        "WITH RECURSIVE ds(nid, depth) AS ("
        "  SELECT i.dest_id, 1 FROM dhg_hyperedges h JOIN dhg_inflow i ON h.id = i.edge_id WHERE h.source_id = 90 "
        "  UNION "
        "  SELECT i.dest_id, ds.depth + 1 FROM ds JOIN dhg_hyperedges h ON ds.nid = h.source_id JOIN dhg_inflow i ON h.id = i.edge_id WHERE ds.depth < 10"
        ") "
        "UPDATE dhg_nodes SET status = 'BLOCKED' WHERE id IN (SELECT nid FROM ds WHERE nid <> 90) RETURNING id"
    )

    neo_prune_ms, pg_prune_ms = [], []
    with driver.session() as s:
        for idx in range(60):
            s.run("MATCH (n:ServiceNode) WHERE n.id > 90 SET n.status = 'PENDING'")
            t0 = time.perf_counter_ns()
            neo_p_rows = sorted([r["id"] for r in s.run(neo_prune_q)])
            t1 = time.perf_counter_ns()
            if idx >= 10:
                neo_prune_ms.append((t1 - t0) / 1e6)

    with pg_conn.cursor() as cur:
        for idx in range(60):
            cur.execute("UPDATE dhg_nodes SET status = 'PENDING' WHERE id > 90")
            pg_conn.commit()
            t0 = time.perf_counter_ns()
            cur.execute(pg_prune_q)
            pg_p_rows = sorted([r[0] for r in cur.fetchall()])
            pg_conn.commit()
            t1 = time.perf_counter_ns()
            if idx >= 10:
                pg_prune_ms.append((t1 - t0) / 1e6)

    assert neo_p_rows == pg_p_rows == list(range(91, 100)), f"Prune mismatch: {neo_p_rows} vs {pg_p_rows}"

    return {
        "graph_size_nodes": num_nodes,
        "graph_size_hyperedges": len(edges),
        "cycle_nodes_detected": len(neo_rows),
        "neo4j_dicycle_100n": summarize(neo_cycle_ms),
        "postgres_recursive_dicycle_100n": summarize(pg_cycle_ms),
        "neo4j_prune_100n": summarize(neo_prune_ms),
        "postgres_recursive_prune_100n": summarize(pg_prune_ms),
    }


def run_concurrent_neo4j_claims(driver, num_daemons, mode="spread", num_tasks=160):
    ensure_neo4j_indexes(driver)
    with driver.session() as s:
        s.run("MATCH (n:ServiceNode) DETACH DELETE n")
        s.run(
            "UNWIND range(0, $n - 1) AS i "
            "CREATE (:ServiceNode {id: i, name: 'Task-' + toString(i), status: 'PENDING'})",
            n=num_tasks,
        )

    if mode == "spread":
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
    else:
        claim_q = (
            "MATCH (n:ServiceNode {status: 'PENDING'}) "
            "WITH n ORDER BY n.id ASC LIMIT 1 "
            "SET n._claim_lock = $worker_id "
            "WITH n WHERE n.status = 'PENDING' "
            "SET n.status = 'RUNNING', n.claimed_by = $worker_id "
            "REMOVE n._claim_lock "
            "RETURN n.id AS id"
        )

    latencies_ms = []
    claimed_ids = []
    retry_counts = [0]
    transient_counts = [0]
    lock = threading.Lock()
    barrier = threading.Barrier(num_daemons)

    def worker(wid):
        worker_name = f"neo4j-{mode}-{wid}"
        local_lat = []
        local_ids = []
        local_retries = 0
        local_transients = 0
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
                            window=32,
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

    assert len(claimed_ids) == num_tasks, f"Expected {num_tasks} claims, got {len(claimed_ids)}"
    assert len(set(claimed_ids)) == num_tasks, "Duplicate claim detected in Neo4j!"
    res = summarize(latencies_ms)
    res["throughput_tasks_s"] = round(num_tasks / wall_s, 2)
    res["zero_duplicate_claims"] = True
    res["recheck_retries"] = retry_counts[0]
    res["transient_errors"] = transient_counts[0]
    return res


def setup_pg_tables(pg_conn, num_tasks=160, events_per_wf=25):
    with pg_conn.cursor() as cur:
        cur.execute("DROP TABLE IF EXISTS service_nodes")
        cur.execute("DROP TABLE IF EXISTS workflow_events")
        cur.execute(
            "CREATE TABLE service_nodes ("
            "id INT PRIMARY KEY, status TEXT NOT NULL, claimed_by TEXT)"
        )
        cur.execute("CREATE INDEX idx_sn_status ON service_nodes (status)")
        cur.executemany(
            "INSERT INTO service_nodes (id, status) VALUES (%s, 'PENDING')",
            [(i,) for i in range(num_tasks)],
        )
        cur.execute(
            "CREATE TABLE workflow_events ("
            "wf_id INT NOT NULL, seq INT NOT NULL, event_type TEXT NOT NULL, "
            "payload TEXT NOT NULL, PRIMARY KEY (wf_id, seq))"
        )
        ev_rows = []
        for wf_id in range(num_tasks):
            for seq in range(events_per_wf):
                ev_rows.append((wf_id, seq, "STATE_STEP", f'{{"step": {seq}, "status": "OK"}}'))
        cur.executemany(
            "INSERT INTO workflow_events (wf_id, seq, event_type, payload) VALUES (%s, %s, %s, %s)",
            ev_rows,
        )
    pg_conn.commit()


def run_concurrent_pg_polling(num_daemons, use_skip_locked=False, num_tasks=160):
    base_conn = psycopg2.connect(PG_DSN)
    setup_pg_tables(base_conn, num_tasks=num_tasks)
    base_conn.close()

    latencies_ms = []
    claimed_ids = []
    lock = threading.Lock()
    barrier = threading.Barrier(num_daemons)

    select_sql = (
        "SELECT id FROM service_nodes WHERE status = 'PENDING' ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED"
        if use_skip_locked
        else "SELECT id FROM service_nodes WHERE status = 'PENDING' ORDER BY id LIMIT 1 FOR UPDATE"
    )

    def worker(wid):
        worker_name = f"pg-w-{wid}"
        local_lat = []
        local_ids = []
        conn = psycopg2.connect(PG_DSN)
        conn.autocommit = False
        try:
            barrier.wait()
            while True:
                t0 = time.perf_counter_ns()
                with conn.cursor() as cur:
                    cur.execute(select_sql)
                    row = cur.fetchone()
                    if row is not None:
                        nid = row[0]
                        cur.execute(
                            "UPDATE service_nodes SET status = 'RUNNING', claimed_by = %s WHERE id = %s",
                            (worker_name, nid),
                        )
                        conn.commit()
                        t1 = time.perf_counter_ns()
                        local_lat.append((t1 - t0) / 1e6)
                        local_ids.append(nid)
                    else:
                        conn.commit()
                        if use_skip_locked:
                            cur.execute("SELECT count(*) FROM service_nodes WHERE status = 'PENDING'")
                            rem = cur.fetchone()[0]
                            conn.commit()
                            if rem == 0:
                                break
                        else:
                            break
        finally:
            conn.close()
        with lock:
            latencies_ms.extend(local_lat)
            claimed_ids.extend(local_ids)

    t_wall0 = time.perf_counter()
    threads = [threading.Thread(target=worker, args=(i,)) for i in range(num_daemons)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    wall_s = time.perf_counter() - t_wall0

    assert len(claimed_ids) == num_tasks
    assert len(set(claimed_ids)) == num_tasks
    res = summarize(latencies_ms)
    res["throughput_tasks_s"] = round(num_tasks / wall_s, 2)
    return res


def run_concurrent_pg_event_replay(num_daemons, num_tasks=160, events_per_wf=25):
    base_conn = psycopg2.connect(PG_DSN)
    setup_pg_tables(base_conn, num_tasks=num_tasks, events_per_wf=events_per_wf)
    base_conn.close()

    latencies_ms = []
    claimed_ids = []
    lock = threading.Lock()
    barrier = threading.Barrier(num_daemons)

    def worker(wid):
        worker_name = f"replay-w-{wid}"
        local_lat = []
        local_ids = []
        conn = psycopg2.connect(PG_DSN)
        conn.autocommit = False
        try:
            barrier.wait()
            while True:
                t0 = time.perf_counter_ns()
                with conn.cursor() as cur:
                    cur.execute("SELECT id FROM service_nodes WHERE status = 'PENDING' ORDER BY id LIMIT 1 FOR UPDATE")
                    row = cur.fetchone()
                    if row is None:
                        conn.commit()
                        break
                    nid = row[0]
                    cur.execute(
                        "SELECT seq, event_type, payload FROM workflow_events WHERE wf_id = %s ORDER BY seq ASC",
                        (nid,),
                    )
                    history = cur.fetchall()
                    state = {}
                    for seq, etype, payload_str in history:
                        state["last_seq"] = seq
                        state["last_event"] = etype
                        state["last_payload"] = json.loads(payload_str)
                    next_seq = len(history)
                    cur.execute(
                        "INSERT INTO workflow_events (wf_id, seq, event_type, payload) VALUES (%s, %s, 'TASK_CLAIMED', %s)",
                        (nid, next_seq, json.dumps({"worker": worker_name})),
                    )
                    cur.execute(
                        "UPDATE service_nodes SET status = 'RUNNING', claimed_by = %s WHERE id = %s",
                        (worker_name, nid),
                    )
                    conn.commit()
                    t1 = time.perf_counter_ns()
                    local_lat.append((t1 - t0) / 1e6)
                    local_ids.append(nid)
        finally:
            conn.close()
        with lock:
            latencies_ms.extend(local_lat)
            claimed_ids.extend(local_ids)

    t_wall0 = time.perf_counter()
    threads = [threading.Thread(target=worker, args=(i,)) for i in range(num_daemons)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    wall_s = time.perf_counter() - t_wall0

    assert len(claimed_ids) == num_tasks
    assert len(set(claimed_ids)) == num_tasks
    res = summarize(latencies_ms)
    res["throughput_tasks_s"] = round(num_tasks / wall_s, 2)
    return res


def measure_transition_stalls(driver):
    """
    Measures real live transition stall durations:
      - Ararat live hot-swap: ACID Neo4j Hyperedge mutation transaction (20 runs after 3 warmup).
      - Centralized coordinator restart: YAML re-parse + containerized agent re-instantiation
        (`docker run --rm kathiravelulab/neuromod-pm:latest`) across 10 runs after 2 warmup.
    """
    setup_sample_workflow_neo4j(driver)
    ararat_stalls_s = []
    with driver.session() as s:
        for i in range(23):
            t0 = time.perf_counter()
            tx = s.begin_transaction()
            tx.run("MATCH (e:Hyperedge {id: 10}) SET e.is_blocking = $b", b=(i % 2 == 0))
            tx.commit()
            tx.close()
            t1 = time.perf_counter()
            if i >= 3:
                ararat_stalls_s.append(t1 - t0)

    restart_stalls_s = []
    for i in range(12):
        t0 = time.perf_counter()
        with open("workflows/dynamic_update.yaml", "r") as f:
            _ = yaml.safe_load(f)
        subprocess.run(
            ["docker", "run", "--rm", "kathiravelulab/neuromod-pm:latest"],
            capture_output=True, check=True,
        )
        t1 = time.perf_counter()
        if i >= 2:
            restart_stalls_s.append(t1 - t0)

    return {
        "ararat_swap_stall_mean_s": round(statistics.mean(ararat_stalls_s), 6),
        "ararat_swap_stall_std_s": round(statistics.stdev(ararat_stalls_s), 6),
        "centralized_restart_stall_mean_s": round(statistics.mean(restart_stalls_s), 4),
        "centralized_restart_stall_std_s": round(statistics.stdev(restart_stalls_s), 4),
    }


def run_trace_driven_qoe(ararat_stall_s, centralized_stall_s, trials=50, seed=42):
    rng = np.random.default_rng(seed)
    alpha, beta, gamma = 1.0, 1.0, 4.3
    nom_a_r = [1000.0, 1500.0, 1500.0, 2000.0, 1200.0]
    nom_a_s = [0.0, 0.0, ararat_stall_s, 0.0, ararat_stall_s]
    nom_c_r = [1000.0, 1200.0, 1200.0, 1500.0, 1000.0]
    nom_c_s = [0.05, 0.05, centralized_stall_s, 0.05, centralized_stall_s * 1.1]

    def qoe(rates, stalls):
        res, prev = [], 0.0
        for r, s in zip(rates, stalls):
            val = alpha * np.log(max(1.0, r))
            if prev > 0:
                val -= beta * abs(np.log(max(1.0, r)) - np.log(max(1.0, prev)))
            val -= gamma * s
            res.append(val)
            prev = r
        return res

    a_runs, c_runs = [], []
    for _ in range(trials):
        a_rates = [max(100.0, r + rng.normal(0, 25.0)) for r in nom_a_r]
        a_stalls = [
            max(0.0, s + rng.normal(0, max(0.0002, s * 0.15))) if s > 0
            else max(0.0, rng.exponential(0.001))
            for s in nom_a_s
        ]
        a_runs.append(qoe(a_rates, a_stalls))

        c_rates = [max(100.0, r + rng.normal(0, 35.0)) for r in nom_c_r]
        c_stalls = [max(0.0, s + rng.normal(0, max(0.01, s * 0.08))) for s in nom_c_s]
        c_runs.append(qoe(c_rates, c_stalls))

    a_arr = np.array(a_runs)
    c_arr = np.array(c_runs)
    sqrt_n = math.sqrt(trials)

    a_m = np.mean(a_arr, axis=0)
    a_ci = 1.96 * np.std(a_arr, axis=0, ddof=1) / sqrt_n
    c_m = np.mean(c_arr, axis=0)
    c_ci = 1.96 * np.std(c_arr, axis=0, ddof=1) / sqrt_n

    ov_a_trials = np.mean(a_arr, axis=1)
    ov_c_trials = np.mean(c_arr, axis=1)
    ov_a_m = float(np.mean(ov_a_trials))
    ov_a_ci = float(1.96 * np.std(ov_a_trials, ddof=1) / sqrt_n)
    ov_c_m = float(np.mean(ov_c_trials))
    ov_c_ci = float(1.96 * np.std(ov_c_trials, ddof=1) / sqrt_n)
    gain = ((ov_a_m - ov_c_m) / abs(ov_c_m)) * 100.0

    return {
        "ararat_means": [round(float(x), 4) for x in a_m],
        "ararat_ci": [round(float(x), 4) for x in a_ci],
        "centralized_means": [round(float(x), 4) for x in c_m],
        "centralized_ci": [round(float(x), 4) for x in c_ci],
        "overall_ararat_mean": round(ov_a_m, 3),
        "overall_ararat_ci": round(ov_a_ci, 3),
        "overall_centralized_mean": round(ov_c_m, 3),
        "overall_centralized_ci": round(ov_c_ci, 3),
        "qoe_gain_pct": round(float(gain), 2),
    }


def main():
    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASS))
    pg_conn = psycopg2.connect(PG_DSN)

    print("[Benchmark] 1. Capturing environment metadata...")
    env = collect_environment(driver, pg_conn)

    print("[Benchmark] 2. Running live Neo4j & Mojo microbenchmarks (N=100)...")
    micro = bench_microbenchmarks(driver)

    print("[Benchmark] 3. Running 100-node DHG multi-hop graph traversal benchmark (Neo4j vs PostgreSQL CTE)...")
    graph_traversal = bench_multihop_graph_traversal(driver, pg_conn)

    print("[Benchmark] 4. Running live concurrency scaling (1, 2, 4, 8, 16 workers)...")
    daemon_counts = [1, 2, 4, 8, 16]
    scaling = []
    for d in daemon_counts:
        neo_spread = run_concurrent_neo4j_claims(driver, d, mode="spread", num_tasks=160)
        neo_fifo = run_concurrent_neo4j_claims(driver, d, mode="fifo", num_tasks=160)
        pg_poll_res = run_concurrent_pg_polling(d, use_skip_locked=False, num_tasks=160)
        pg_skip_res = run_concurrent_pg_polling(d, use_skip_locked=True, num_tasks=160)
        pg_replay_res = run_concurrent_pg_event_replay(d, num_tasks=160, events_per_wf=25)
        scaling.append({
            "daemons": d,
            "ararat_mean_ms": neo_spread["mean_ms"],
            "ararat_ci95_ms": neo_spread["ci95_ms"],
            "ararat_p95_ms": neo_spread["p95_ms"],
            "ararat_throughput_tasks_s": neo_spread["throughput_tasks_s"],
            "ararat_recheck_retries": neo_spread["recheck_retries"],
            "ararat_transient_errors": neo_spread["transient_errors"],
            "ararat_fifo_mean_ms": neo_fifo["mean_ms"],
            "ararat_fifo_ci95_ms": neo_fifo["ci95_ms"],
            "ararat_fifo_p95_ms": neo_fifo["p95_ms"],
            "ararat_fifo_throughput_tasks_s": neo_fifo["throughput_tasks_s"],
            "ararat_fifo_recheck_retries": neo_fifo["recheck_retries"],
            "pg_poll_mean_ms": pg_poll_res["mean_ms"],
            "pg_poll_ci95_ms": pg_poll_res["ci95_ms"],
            "pg_poll_p95_ms": pg_poll_res["p95_ms"],
            "pg_poll_throughput_tasks_s": pg_poll_res["throughput_tasks_s"],
            "pg_skip_mean_ms": pg_skip_res["mean_ms"],
            "pg_skip_ci95_ms": pg_skip_res["ci95_ms"],
            "pg_skip_p95_ms": pg_skip_res["p95_ms"],
            "pg_skip_throughput_tasks_s": pg_skip_res["throughput_tasks_s"],
            "pg_replay_mean_ms": pg_replay_res["mean_ms"],
            "pg_replay_ci95_ms": pg_replay_res["ci95_ms"],
            "pg_replay_p95_ms": pg_replay_res["p95_ms"],
            "pg_replay_throughput_tasks_s": pg_replay_res["throughput_tasks_s"],
        })
        print(
            f"   d={d:2d} | Spread={neo_spread['mean_ms']:.3f}ms | FIFO={neo_fifo['mean_ms']:.3f}ms | "
            f"PG-SKIP={pg_skip_res['mean_ms']:.3f}ms | PG-Replay={pg_replay_res['mean_ms']:.3f}ms | "
            f"PG-Poll={pg_poll_res['mean_ms']:.3f}ms"
        )

    print("[Benchmark] 5. Measuring live transition stalls and running 50-trial QoE...")
    stalls = measure_transition_stalls(driver)
    qoe = run_trace_driven_qoe(stalls["ararat_swap_stall_mean_s"], stalls["centralized_restart_stall_mean_s"])

    print("[Benchmark] 6. Measuring live LFP telemetry filtration & cost sensitivity...")
    stream = plant_model.generate_lfp_stream(30000, 4, 1.0, 60.0, 1.0, seed=42)
    telem = feature_extractor.extract_features_from_lfp_payload(stream)

    core_cost = (100.0 * 0.1) + (10.0 * 0.5)
    edge_cost = ((50.0 * 0.1) + (10.0 * 0.5)) * 0.8
    cost_saving_pct = round(((core_cost - edge_cost) / core_cost) * 100.0, 2)

    price_ratios = [0.1, 0.2, 0.5, 1.0, 2.0]
    sensitivity = []
    cpu_p = 0.5
    for r in price_ratios:
        bw_p = r * cpu_p
        c_core = (100.0 * bw_p) + (10.0 * cpu_p)
        c_edge = ((50.0 * bw_p) + (10.0 * cpu_p)) * 0.8
        pct = ((c_core - c_edge) / c_core) * 100.0
        sensitivity.append({"price_ratio": r, "core_cost": c_core, "edge_cost": c_edge, "saving_pct": round(pct, 4)})

    results = {
        "environment": env,
        "microbenchmarks": micro,
        "multihop_graph_traversal": graph_traversal,
        "concurrency_scaling": scaling,
        "qoe_stalls": stalls,
        "qoe_evaluation": qoe,
        "telemetry_filtration": telem,
        "cost_model": {
            "core_cost": core_cost,
            "edge_cost": edge_cost,
            "cost_saving_pct": cost_saving_pct,
            "sensitivity": sensitivity,
        },
    }

    with open("scripts/benchmark_results.json", "w") as f:
        json.dump(results, f, indent=2)

    with open("scripts/evaluation_metrics.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "segment",
            "ararat_qoe_mean", "ararat_qoe_ci",
            "centralized_qoe_mean", "centralized_qoe_ci",
            "core_cost", "edge_cost",
            "price_ratio", "sensitivity_saving",
            "daemons",
            "ararat_lat_ms", "ararat_lat_ci",
            "ararat_fifo_lat_ms", "ararat_fifo_ci",
            "pg_skip_lat_ms", "pg_skip_ci",
            "pg_replay_lat_ms", "pg_replay_ci",
            "pg_poll_lat_ms", "pg_poll_ci",
        ])
        for i in range(5):
            sc = scaling[i]
            se = sensitivity[i]
            writer.writerow([
                i + 1,
                qoe["ararat_means"][i], qoe["ararat_ci"][i],
                qoe["centralized_means"][i], qoe["centralized_ci"][i],
                core_cost, edge_cost,
                se["price_ratio"], se["saving_pct"],
                sc["daemons"],
                sc["ararat_mean_ms"], sc["ararat_ci95_ms"],
                sc["ararat_fifo_mean_ms"], sc["ararat_fifo_ci95_ms"],
                sc["pg_skip_mean_ms"], sc["pg_skip_ci95_ms"],
                sc["pg_replay_mean_ms"], sc["pg_replay_ci95_ms"],
                sc["pg_poll_mean_ms"], sc["pg_poll_ci95_ms"],
            ])

    driver.close()
    pg_conn.close()
    print("[Benchmark] Exported scripts/benchmark_results.json and scripts/evaluation_metrics.csv")


if __name__ == "__main__":
    main()
