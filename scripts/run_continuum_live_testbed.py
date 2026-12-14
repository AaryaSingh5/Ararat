#!/usr/bin/env python3
"""
Live Compute Continuum Testbed Benchmark Suite for Ararat.
Executes 4 live validations against containerized Neo4j 5.26 and cgroup-capped Docker workers:
  1. Full Graph-Native Placement Round-Trip (Neo4j ONLINE graph read -> scoring -> :MAPPED_TO commit, N=30)
  2. Live Dynamic Edge -> Fog -> Cloud Tier Outage Failover (N=10 failovers + 12-cycle continuous trace)
  3. Live Cgroup-Capped 3-Tier Docker Execution (Edge 0.5 CPU/256m, Fog 1.0 CPU/512m, Cloud 2.0 CPU/1024m, N=10/tier)
  4. Live Multi-Branch Fork-Join + Cyclic Feedback DHG Orchestration (6 nodes, 4 concurrent workers, 10 cycles = 60 tasks)
Exports scripts/continuum_live_results.json.
"""

import datetime
import hashlib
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

NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7697")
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


def setup_continuum_physical_graph(driver):
    """Creates the 12-node 3-tier continuum topology inside Neo4j."""
    with driver.session() as s:
        s.run("CREATE INDEX network_node_id IF NOT EXISTS FOR (n:NetworkNode) ON (n.id)")
        s.run("CREATE INDEX service_node_id IF NOT EXISTS FOR (n:ServiceNode) ON (n.id)")
        s.run("CREATE INDEX service_node_status IF NOT EXISTS FOR (n:ServiceNode) ON (n.status)")
        s.run("CREATE INDEX hyperedge_id IF NOT EXISTS FOR (e:Hyperedge) ON (e.id)")
        s.run("CREATE INDEX hyperedge_status IF NOT EXISTS FOR (e:Hyperedge) ON (e.status)")
        s.run("CREATE INDEX exec_record_ts IF NOT EXISTS FOR (r:ExecutionRecord) ON (r.timestamp_utc)")
        s.run("MATCH (n:NetworkNode) DETACH DELETE n")

        # 4 Edge nodes (IDs 0..3): 60 CPU, 512 MB, 4x 10 Gbps @ 3.0 ms
        for i in range(4):
            s.run(
                "CREATE (:NetworkNode {id: $id, name: $name, tier: 'EDGE', status: 'ONLINE', "
                "cpu_capacity: 60.0, available_cpu: 60.0, memory_capacity: 512.0, available_memory: 512.0, "
                "idle_power_w: 10.0, peak_power_w: 35.0, pue: 1.05, carbon_intensity: 85.0, unit_cpu_cost: 0.06})",
                id=i, name=f"Edge-{i}",
            )
        # 4 Fog nodes (IDs 4..7): 90 CPU, 1024 MB, 2x 10 Gbps @ 15.0 ms
        for i in range(4, 8):
            s.run(
                "CREATE (:NetworkNode {id: $id, name: $name, tier: 'FOG', status: 'ONLINE', "
                "cpu_capacity: 90.0, available_cpu: 90.0, memory_capacity: 1024.0, available_memory: 1024.0, "
                "idle_power_w: 45.0, peak_power_w: 150.0, pue: 1.15, carbon_intensity: 210.0, unit_cpu_cost: 0.03})",
                id=i, name=f"Fog-{i-4}",
            )
        # 4 Cloud nodes (IDs 8..11): 160 CPU, 1280 MB, 1x 1 Gbps @ 55.0 ms
        for i in range(8, 12):
            s.run(
                "CREATE (:NetworkNode {id: $id, name: $name, tier: 'CLOUD', status: 'ONLINE', "
                "cpu_capacity: 160.0, available_cpu: 160.0, memory_capacity: 1280.0, available_memory: 1280.0, "
                "idle_power_w: 120.0, peak_power_w: 360.0, pue: 1.40, carbon_intensity: 329.0, unit_cpu_cost: 0.015})",
                id=i, name=f"Cloud-{i-8}",
            )

        links = []
        for i in range(4):
            for k in range(4):
                links.append((i, (i + k + 1) % 8, 10000.0, 3.0))
        for i in range(4, 8):
            links.append((i, (i + 1) % 4 + 4, 10000.0, 15.0))
            links.append((i, i + 4, 10000.0, 15.0))
        for i in range(8, 12):
            links.append((i, (i + 1) % 4 + 8, 1000.0, 55.0))

        for src, dst, bw, lat in links:
            s.run(
                "MATCH (a:NetworkNode {id: $src}), (b:NetworkNode {id: $dst}) "
                "CREATE (a)-[:LINK {bandwidth: $bw, available_bandwidth: $bw, latency: $lat}]->(b)",
                src=src, dst=dst, bw=bw, lat=lat,
            )


def score_and_select_host(nodes, links, req_cpu=20.0, req_mem=160.0, lambda_w=0.5, mu_w=0.01):
    best_node = None
    best_score = -1e18
    best_lat = 0.0
    out_links = {}
    for l in links:
        out_links.setdefault(l["src"], []).append(l)
    for n in nodes:
        if n["avail_cpu"] < req_cpu or n["avail_mem"] < req_mem:
            continue
        ls = out_links.get(n["id"], [])
        if ls:
            lat_avg = sum(l["lat"] for l in ls) / len(ls)
            bw_out = sum(l["bw"] for l in ls)
        else:
            lat_avg = 0.0
            bw_out = 0.0
        score = n["avail_cpu"] + (n["avail_mem"] / 10.0) - lambda_w * lat_avg + mu_w * bw_out
        if score > best_score:
            best_score = score
            best_node = n
            best_lat = lat_avg
    return best_node, best_score, best_lat


def bench_graph_native_roundtrip(driver, n_iters=30, warmup=5):
    """Exp 1: Live Neo4j ONLINE topology read -> scoring -> atomic :MAPPED_TO + capacity commit."""
    setup_continuum_physical_graph(driver)
    with driver.session() as s:
        s.run("MATCH (s:ServiceNode) DETACH DELETE s")
        s.run("CREATE (:ServiceNode {id: 0, name: 'Sensing', status: 'PENDING', platform: 'docker', image: 'kathiravelulab/neuromod-pm:latest'})")

    read_ms_list, score_ms_list, commit_ms_list, total_ms_list = [], [], [], []
    chosen_tiers = []

    read_nodes_q = (
        "MATCH (n:NetworkNode {status: 'ONLINE'}) "
        "RETURN n.id AS id, n.tier AS tier, n.available_cpu AS avail_cpu, n.available_memory AS avail_mem"
    )
    read_links_q = (
        "MATCH (a:NetworkNode {status: 'ONLINE'})-[l:LINK]->(b:NetworkNode) "
        "RETURN a.id AS src, b.id AS dst, l.available_bandwidth AS bw, l.latency AS lat"
    )
    commit_q = (
        "MATCH (s:ServiceNode {id: 0}), (n:NetworkNode {id: $nid}) "
        "OPTIONAL MATCH (s)-[old:MAPPED_TO]->(:NetworkNode) DELETE old "
        "WITH s, n "
        "SET n.available_cpu = n.available_cpu - $cpu, n.available_memory = n.available_memory - $mem "
        "CREATE (s)-[:MAPPED_TO {tier: n.tier, link_lat_ms: $lat}]->(n)"
    )

    for idx in range(warmup + n_iters):
        with driver.session() as s:
            s.run("MATCH (n:NetworkNode) SET n.available_cpu = n.cpu_capacity, n.available_memory = n.memory_capacity")
            t0 = time.perf_counter_ns()
            nodes = [dict(r) for r in s.run(read_nodes_q)]
            links = [dict(r) for r in s.run(read_links_q)]
            t1 = time.perf_counter_ns()
            best, _, best_lat = score_and_select_host(nodes, links, req_cpu=20.0, req_mem=160.0)
            t2 = time.perf_counter_ns()
            s.run(commit_q, nid=best["id"], cpu=20.0, mem=160.0, lat=best_lat).consume()
            t3 = time.perf_counter_ns()

        if idx >= warmup:
            read_ms_list.append((t1 - t0) / 1e6)
            score_ms_list.append((t2 - t1) / 1e6)
            commit_ms_list.append((t3 - t2) / 1e6)
            total_ms_list.append((t3 - t0) / 1e6)
            chosen_tiers.append(best["tier"])

    return {
        "read_ms": summarize(read_ms_list),
        "score_ms": summarize(score_ms_list),
        "commit_ms": summarize(commit_ms_list),
        "total_roundtrip_ms": summarize(total_ms_list),
        "selected_edge_pct": round(100.0 * sum(1 for t in chosen_tiers if t == "EDGE") / len(chosen_tiers), 2),
    }


def _rebind_all_services(session, service_ids, req_cpu=20.0, req_mem=160.0):
    nodes = [dict(r) for r in session.run(
        "MATCH (n:NetworkNode {status: 'ONLINE'}) "
        "RETURN n.id AS id, n.tier AS tier, n.available_cpu AS avail_cpu, n.available_memory AS avail_mem"
    )]
    links = [dict(r) for r in session.run(
        "MATCH (a:NetworkNode {status: 'ONLINE'})-[l:LINK]->(b:NetworkNode) "
        "RETURN a.id AS src, b.id AS dst, l.available_bandwidth AS bw, l.latency AS lat"
    )]
    assignments = []
    out_links = {}
    for l in links:
        out_links.setdefault(l["src"], []).append(l)

    for sid in service_ids:
        best, _, best_lat = score_and_select_host(nodes, links, req_cpu=req_cpu, req_mem=req_mem)
        if best is None:
            raise RuntimeError(f"No ONLINE host feasible for service {sid}")
        best["avail_cpu"] -= req_cpu
        best["avail_mem"] -= req_mem
        assignments.append((sid, best["id"], best["tier"], best_lat))

    tx = session.begin_transaction()
    tx.run("MATCH (:ServiceNode)-[r:MAPPED_TO]->(:NetworkNode) DELETE r")
    for sid, nid, tier, lat in assignments:
        tx.run(
            "MATCH (s:ServiceNode {id: $sid}), (n:NetworkNode {id: $nid}) "
            "SET n.available_cpu = n.available_cpu - $cpu, n.available_memory = n.available_memory - $mem "
            "CREATE (s)-[:MAPPED_TO {tier: $tier, link_lat_ms: $lat}]->(n)",
            sid=sid, nid=nid, cpu=req_cpu, mem=req_mem, tier=tier, lat=lat,
        )
    tx.commit()
    tx.close()
    return assignments


def bench_tier_outage_failover(driver, n_trials=10):
    """Exp 2: Live Edge -> Fog -> Cloud tier outage failover trials + 12-cycle continuous provenance run."""
    e2f_latencies = []
    f2c_latencies = []

    for trial in range(n_trials + 2):
        setup_continuum_physical_graph(driver)
        with driver.session() as s:
            s.run("MATCH (s:ServiceNode) DETACH DELETE s")
            for sid in range(4):
                s.run("CREATE (:ServiceNode {id: $id, name: $name, status: 'PENDING', platform: 'local', image: 'dummy.py'})", id=sid, name=f"Svc-{sid}")
            _rebind_all_services(s, [0, 1, 2, 3])

            t0 = time.perf_counter_ns()
            s.run("MATCH (n:NetworkNode {tier: 'EDGE'}) SET n.status = 'OFFLINE'").consume()
            a_fog = _rebind_all_services(s, [0, 1, 2, 3])
            t1 = time.perf_counter_ns()

            s.run("MATCH (n:NetworkNode {tier: 'FOG'}) SET n.status = 'OFFLINE'").consume()
            a_cloud = _rebind_all_services(s, [0, 1, 2, 3])
            t2 = time.perf_counter_ns()

        assert all(row[2] == "FOG" for row in a_fog), f"Expected all FOG after Edge outage, got {a_fog}"
        assert all(row[2] == "CLOUD" for row in a_cloud), f"Expected all CLOUD after Fog outage, got {a_cloud}"
        if trial >= 2:
            e2f_latencies.append((t1 - t0) / 1e6)
            f2c_latencies.append((t2 - t1) / 1e6)

    # Continuous 12-cycle closed-loop run with live Edge outage at Cycle 5 and Fog outage at Cycle 9
    setup_continuum_physical_graph(driver)
    with driver.session() as s:
        s.run("MATCH (n:ServiceNode) DETACH DELETE n")
        s.run("MATCH (e:Hyperedge) DETACH DELETE e")
        s.run("MATCH (r:ExecutionRecord) DETACH DELETE r")
        for sid, nm in [(0, "Sensing"), (1, "FeatureExtractor"), (2, "Controller"), (3, "Stimulator")]:
            s.run("CREATE (:ServiceNode {id: $id, name: $nm, platform: 'local', image: 'agent.py', status: 'PENDING', last_output: ''})", id=sid, nm=nm)
        for eid, lbl, src, dst, fb in [
            (1, "E01", 0, 1, False),
            (2, "E12", 1, 2, False),
            (3, "E23", 2, 3, False),
            (4, "FB30", 3, 0, True),
        ]:
            st = "ACTIVE" if fb else "IDLE"
            s.run(
                "MATCH (a:ServiceNode {id: $src}), (b:ServiceNode {id: $dst}) "
                "CREATE (a)-[:OUTFLOW]->(:Hyperedge {id: $eid, label: $lbl, status: $st, is_blocking: true, is_feedback: $fb, ack_status: 'NONE'})-[:INFLOW]->(b)",
                src=src, dst=dst, eid=eid, lbl=lbl, st=st, fb=fb,
            )
        _rebind_all_services(s, [0, 1, 2, 3])

    timeline = []
    claim_q = (
        "MATCH (n:ServiceNode {status: 'PENDING'}) "
        "WHERE NOT (n)<-[:INFLOW]-(:Hyperedge {status: 'IDLE'}) "
        "WITH collect(n)[0..16] AS cands "
        "WITH cands, size(cands) AS sz WHERE sz > 0 "
        "WITH cands[0] AS n "
        "SET n._claim_lock = 'failover-worker' "
        "WITH n WHERE n.status = 'PENDING' "
        "SET n.status = 'RUNNING', n.claimed_by = 'failover-worker' "
        "REMOVE n._claim_lock "
        "RETURN n.id AS id"
    )
    total_claims = 0
    for cyc in range(1, 13):
        t_c0 = time.perf_counter_ns()
        failover_event_ms = 0.0
        with driver.session() as s:
            if cyc == 5:
                tf0 = time.perf_counter_ns()
                s.run("MATCH (n:NetworkNode {tier: 'EDGE'}) SET n.status = 'OFFLINE'").consume()
                _rebind_all_services(s, [0, 1, 2, 3])
                failover_event_ms = round((time.perf_counter_ns() - tf0) / 1e6, 3)
            elif cyc == 9:
                tf0 = time.perf_counter_ns()
                s.run("MATCH (n:NetworkNode {tier: 'FOG'}) SET n.status = 'OFFLINE'").consume()
                _rebind_all_services(s, [0, 1, 2, 3])
                failover_event_ms = round((time.perf_counter_ns() - tf0) / 1e6, 3)

            mapped = [dict(r) for r in s.run("MATCH (s:ServiceNode)-[m:MAPPED_TO]->(n:NetworkNode) RETURN s.id AS sid, n.tier AS tier, m.link_lat_ms AS lat ORDER BY sid")]
            active_tier = mapped[0]["tier"]
            mean_link_lat = round(statistics.mean(r["lat"] for r in mapped), 2)

            for step in range(4):
                rec = s.run(claim_q).single()
                assert rec is not None, f"Cycle {cyc} step {step} expected claim"
                nid = rec["id"]
                total_claims += 1
                sha = hashlib.sha256(f"cyc={cyc}:nid={nid}".encode()).hexdigest()
                ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
                outs = list(s.run(
                    "MATCH (n:ServiceNode {id: $nid}) SET n.status = 'COMPLETED' "
                    "WITH n MATCH (n)-[:OUTFLOW]->(e:Hyperedge) "
                    "SET e.status = 'ACTIVE', e.ack_status = 'CONFIRMED' "
                    "WITH n, e CREATE (n)-[:EXECUTED]->(:ExecutionRecord {node_id: n.id, worker_id: 'failover-worker', status: 'COMPLETED', timestamp_utc: $ts, output_sha256: $sha, tier: $tier}) "
                    "RETURN e.is_feedback AS fb",
                    nid=nid, ts=ts, sha=sha, tier=active_tier,
                ))
                if any(o["fb"] for o in outs):
                    s.run(
                        "MATCH (n:ServiceNode) WHERE n.status = 'COMPLETED' SET n.status = 'PENDING' "
                        "WITH count(n) AS c "
                        "MATCH (e:Hyperedge) WHERE coalesce(e.is_feedback, false) = false SET e.status = 'IDLE', e.ack_status = 'NONE'"
                    ).consume()

        cyc_ms = round((time.perf_counter_ns() - t_c0) / 1e6, 3)
        timeline.append({
            "cycle": cyc,
            "active_tier": active_tier,
            "mean_mapped_link_lat_ms": mean_link_lat,
            "failover_rebind_ms": failover_event_ms,
            "cycle_exec_ms": cyc_ms,
        })

    with driver.session() as s:
        prov_count = s.run("MATCH (r:ExecutionRecord) RETURN count(r) AS c").single()["c"]

    return {
        "edge_to_fog_failover_ms": summarize(e2f_latencies),
        "fog_to_cloud_failover_ms": summarize(f2c_latencies),
        "total_cycles": 12,
        "total_task_completions": total_claims,
        "provenance_records_retained": prov_count,
        "zero_duplicates": total_claims == 48 and prov_count == 48,
        "timeline": timeline,
    }


def bench_docker_cgroup_tiers(n_runs=10, warmup=2):
    """Exp 3: Real resource-constrained Docker containers across Edge, Fog, and Cloud cgroup specs."""
    specs = [
        ("EDGE", "0.5", "256m"),
        ("FOG", "1.0", "512m"),
        ("CLOUD", "2.0", "1024m"),
    ]
    results = {}
    total_valid = 0
    for tier, cpus, mem in specs:
        samples = []
        cmd = ["docker", "run", "--rm", f"--cpus={cpus}", f"--memory={mem}", "kathiravelulab/neuromod-pm:latest"]
        for i in range(warmup + n_runs):
            t0 = time.perf_counter_ns()
            proc = subprocess.run(cmd, shell=False, check=True, capture_output=True, text=True)
            t1 = time.perf_counter_ns()
            out_txt = proc.stdout.strip()
            assert "gamma_power=" in out_txt and "firing_rate=" in out_txt, f"Unexpected stdout: {out_txt}"
            if i >= warmup:
                samples.append((t1 - t0) / 1e6)
                total_valid += 1
        st = summarize(samples)
        st["cpus"] = float(cpus)
        st["memory_limit"] = mem
        results[tier] = st
    results["total_valid_runs"] = total_valid
    return results


def bench_fork_join_hybrid_dhg(driver, n_cycles=10, num_workers=4):
    """Exp 4: 6-node Fork-Join + Cyclic Feedback DHG with 4 concurrent stateless workers."""
    with driver.session() as s:
        s.run("MATCH (n:ServiceNode) DETACH DELETE n")
        s.run("MATCH (e:Hyperedge) DETACH DELETE e")
        s.run("MATCH (r:ExecutionRecord) DETACH DELETE r")
        names = [
            (0, "Sensing"),
            (1, "SpectralFilter"),
            (2, "SpikeDetector"),
            (3, "Aggregator"),
            (4, "Controller"),
            (5, "Stimulator"),
        ]
        for nid, nm in names:
            s.run("CREATE (:ServiceNode {id: $id, name: $nm, platform: 'local', image: 'worker.py', status: 'PENDING'})", id=nid, nm=nm)

        # Edge 1: 1-to-2 Fan-out 0 -> [1, 2]
        # Edge 2: 1 -> [3], Edge 3: 2 -> [3] (Fan-in sync before Node 3)
        # Edge 4: 3 -> [4], Edge 5: 4 -> [5], Edge 6: 5 -> [0] (feedback)
        def add_he(eid, lbl, src, dsts, fb=False):
            st = "ACTIVE" if fb else "IDLE"
            s.run(
                "MATCH (a:ServiceNode {id: $src}) "
                "CREATE (a)-[:OUTFLOW]->(e:Hyperedge {id: $eid, label: $lbl, status: $st, is_blocking: true, is_feedback: $fb, ack_status: 'NONE'})",
                src=src, eid=eid, lbl=lbl, st=st, fb=fb,
            )
            for d in dsts:
                s.run("MATCH (e:Hyperedge {id: $eid}), (b:ServiceNode {id: $d}) CREATE (e)-[:INFLOW]->(b)", eid=eid, d=d)

        add_he(1, "FANOUT_1_TO_2", 0, [1, 2], False)
        add_he(2, "BRANCH_SPECTRAL", 1, [3], False)
        add_he(3, "BRANCH_SPIKE", 2, [3], False)
        add_he(4, "AGGREGATED", 3, [4], False)
        add_he(5, "CONTROL_CMD", 4, [5], False)
        add_he(6, "FEEDBACK_5_TO_0", 5, [0], True)

    claim_q = (
        "MATCH (n:ServiceNode {status: 'PENDING'}) "
        "WHERE NOT (n)<-[:INFLOW]-(:Hyperedge {status: 'IDLE'}) "
        "WITH collect(n)[0..16] AS cands "
        "WITH cands, size(cands) AS sz WHERE sz > 0 "
        "WITH cands[$slot % sz] AS n "
        "SET n._claim_lock = $wid "
        "WITH n WHERE n.status = 'PENDING' "
        "SET n.status = 'RUNNING', n.claimed_by = $wid "
        "REMOVE n._claim_lock "
        "RETURN n.id AS id"
    )

    cycle_times = []
    fanin_ok_count = 0
    total_completions = 0
    duplicate_claims = 0
    lock = threading.Lock()

    for cyc in range(n_cycles):
        claimed_seq = []
        completed_ns = {}
        claimed_ns = {}
        done_in_cycle = 0
        stop_flag = False
        barrier = threading.Barrier(num_workers)
        t_cyc0 = time.perf_counter_ns()

        def worker(slot):
            nonlocal done_in_cycle, stop_flag, duplicate_claims, total_completions
            wid = f"fj-worker-{slot}"
            barrier.wait()
            with driver.session() as ws:
                while not stop_flag:
                    rec = None
                    for _ in range(3):
                        try:
                            rec = ws.run(claim_q, slot=slot, wid=wid).single()
                            break
                        except TransientError:
                            continue
                    if rec is None:
                        if done_in_cycle >= 6:
                            break
                        time.sleep(0.0005)
                        continue
                    nid = rec["id"]
                    t_cl = time.perf_counter_ns()
                    time.sleep(0.001)  # minimal deterministic task work
                    t_done = time.perf_counter_ns()
                    sha = hashlib.sha256(f"fj:{cyc}:{nid}:{wid}".encode()).hexdigest()
                    ts = datetime.datetime.now(datetime.timezone.utc).isoformat()
                    outs = list(ws.run(
                        "MATCH (n:ServiceNode {id: $nid}) SET n.status = 'COMPLETED' "
                        "WITH n MATCH (n)-[:OUTFLOW]->(e:Hyperedge) "
                        "SET e.status = 'ACTIVE', e.ack_status = 'CONFIRMED' "
                        "WITH n, e CREATE (n)-[:EXECUTED]->(:ExecutionRecord {node_id: n.id, worker_id: $wid, status: 'COMPLETED', timestamp_utc: $ts, output_sha256: $sha}) "
                        "RETURN e.is_feedback AS fb",
                        nid=nid, wid=wid, ts=ts, sha=sha,
                    ))
                    with lock:
                        if nid in claimed_seq:
                            duplicate_claims += 1
                        claimed_seq.append(nid)
                        claimed_ns[nid] = t_cl
                        completed_ns[nid] = t_done
                        done_in_cycle += 1
                        total_completions += 1
                    if any(o["fb"] for o in outs):
                        ws.run(
                            "MATCH (n:ServiceNode) WHERE n.status = 'COMPLETED' SET n.status = 'PENDING' "
                            "WITH count(n) AS c "
                            "MATCH (e:Hyperedge) WHERE coalesce(e.is_feedback, false) = false SET e.status = 'IDLE', e.ack_status = 'NONE'"
                        ).consume()
                        stop_flag = True

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(num_workers)]
        for th in threads:
            th.start()
        for th in threads:
            th.join()
        cycle_times.append((time.perf_counter_ns() - t_cyc0) / 1e6)

        # Verify Fan-Out & Fan-In ordering: Aggregator (3) claimed strictly after BOTH Node 1 & Node 2 finished
        if 1 in completed_ns and 2 in completed_ns and 3 in claimed_ns:
            if claimed_ns[3] >= completed_ns[1] and claimed_ns[3] >= completed_ns[2] and len(claimed_seq) == 6:
                fanin_ok_count += 1

    with driver.session() as s:
        prov_cnt = s.run("MATCH (r:ExecutionRecord) RETURN count(r) AS c").single()["c"]

    return {
        "cycles": n_cycles,
        "workers": num_workers,
        "nodes_per_cycle": 6,
        "total_completions": total_completions,
        "duplicate_claims": duplicate_claims,
        "fanin_ordering_verified": fanin_ok_count,
        "provenance_records": prov_cnt,
        "cycle_latency_ms": summarize(cycle_times),
    }


def main():
    driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASS))
    try:
        print("[1/4] Benchmarking live Neo4j physical-graph placement round-trip...")
        rt = bench_graph_native_roundtrip(driver)
        print(f"      Total round-trip = {rt['total_roundtrip_ms']['mean_ms']:.2f} ms "
              f"(read={rt['read_ms']['mean_ms']:.2f}, score={rt['score_ms']['mean_ms']:.4f}, commit={rt['commit_ms']['mean_ms']:.2f})")

        print("[2/4] Benchmarking live Edge -> Fog -> Cloud tier outage failover & 12-cycle trace...")
        fo = bench_tier_outage_failover(driver)
        print(f"      Edge->Fog={fo['edge_to_fog_failover_ms']['mean_ms']:.2f} ms, "
              f"Fog->Cloud={fo['fog_to_cloud_failover_ms']['mean_ms']:.2f} ms, completions={fo['total_task_completions']}/48")

        print("[3/4] Benchmarking cgroup-capped 3-tier Docker containerized execution...")
        cg = bench_docker_cgroup_tiers()
        print(f"      Edge={cg['EDGE']['mean_ms']:.2f} ms, Fog={cg['FOG']['mean_ms']:.2f} ms, Cloud={cg['CLOUD']['mean_ms']:.2f} ms (valid={cg['total_valid_runs']}/30)")

        print("[4/4] Benchmarking 6-node Fork-Join + Cyclic Feedback DHG (4 concurrent workers x 10 cycles)...")
        fj = bench_fork_join_hybrid_dhg(driver)
        print(f"      Completions={fj['total_completions']}/60, dupes={fj['duplicate_claims']}, "
              f"fan-in_ok={fj['fanin_ordering_verified']}/10, cycle_mean={fj['cycle_latency_ms']['mean_ms']:.2f} ms")

        out = {
            "graph_native_roundtrip": rt,
            "tier_outage_failover": fo,
            "docker_cgroup_tiers": cg,
            "fork_join_hybrid_dhg": fj,
        }
        out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "continuum_live_results.json")
        with open(out_path, "w") as f:
            json.dump(out, f, indent=2)
        print(f"Saved live continuum testbed results to {out_path}")
    finally:
        driver.close()


if __name__ == "__main__":
    main()
