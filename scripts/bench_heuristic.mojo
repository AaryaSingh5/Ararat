from std.collections import List
from std.python import Python, PythonObject
from src.core.node import Node
from src.core.link import Link
from src.core.service import Service
from src.sim.topology import EuropeanCoreTopology
from src.optimization.heuristics import FineGrainedHeuristic, CoarseGrainedHeuristic, reserve_resources
from src.optimization.bandwidth_allocation import BandwidthAllocator


def build_synthetic_topology(num_nodes: Int) -> Tuple[List[Node], List[Link]]:
    var nodes = List[Node]()
    var links = List[Link]()
    for i in range(num_nodes):
        nodes.append(Node(i, "EDGE", 100.0, 1024.0))
    # Connect ring + chord links
    for i in range(num_nodes):
        var nxt = (i + 1) % num_nodes
        links.append(Link(i, nxt, 10000.0, 10.0))
        links.append(Link(nxt, i, 10000.0, 10.0))
        var chord = (i + 3) % num_nodes
        if i % 4 == 0:
            links.append(Link(i, chord, 10000.0, 8.0))
            links.append(Link(chord, i, 10000.0, 8.0))
    return (nodes^, links^)


def bench_topology_ms(nodes: List[Node], links: List[Link], service: Service, iters: Int) raises -> Tuple[Float64, Int]:
    var fg = FineGrainedHeuristic()
    var py_time = Python.import_module("time")
    var chosen: Int = -1
    for _ in range(10):
        chosen = fg.allocate_service(nodes, links, service)
    var t0 = py_time.perf_counter_ns()
    for _ in range(iters):
        chosen = fg.allocate_service(nodes, links, service)
    var t1 = py_time.perf_counter_ns()
    var mean_ms = atof(String((t1 - t0))) / (Float64(iters) * 1e6)
    return (mean_ms, chosen)


def bench_cg_topology_ms(nodes: List[Node], service: Service, iters: Int) raises -> Tuple[Float64, Int]:
    var cg = CoarseGrainedHeuristic()
    var py_time = Python.import_module("time")
    var chosen: Int = -1
    for _ in range(10):
        chosen = cg.allocate_service(nodes, service)
    var t0 = py_time.perf_counter_ns()
    for _ in range(iters):
        chosen = cg.allocate_service(nodes, service)
    var t1 = py_time.perf_counter_ns()
    var mean_ms = atof(String((t1 - t0))) / (Float64(iters) * 1e6)
    return (mean_ms, chosen)


def avg_out_latency(node_id: Int, links: List[Link]) -> Float64:
    var count: Int = 0
    var total_lat: Float64 = 0.0
    for i in range(len(links)):
        if links[i].source_id == node_id:
            count += 1
            total_lat += links[i].latency
    if count == 0:
        return 0.0
    return total_lat / Float64(count)


def first_dest_for_node(node_id: Int, links: List[Link]) -> Int:
    for i in range(len(links)):
        if links[i].source_id == node_id:
            return links[i].dest_id
    return -1


def build_continuum_topology() -> Tuple[List[Node], List[Link]]:
    """Builds a 12-node heterogeneous Compute Continuum (4 Edge, 4 Fog, 4 Cloud)."""
    var nodes = List[Node]()
    var links = List[Link]()
    # Edge tier (IDs 0..3): low latency (3.0 ms), high aggregate connectivity (4x 10 Gbps), constrained CPU/RAM
    for i in range(4):
        nodes.append(Node(i, "EDGE", 60.0, 512.0))
        for k in range(4):
            links.append(Link(i, (i + k + 1) % 8, 10000.0, 3.0))
    # Fog tier (IDs 4..7): medium latency (15.0 ms), 2x 10 Gbps uplinks, moderate CPU/RAM
    for i in range(4, 8):
        nodes.append(Node(i, "FOG", 90.0, 1024.0))
        links.append(Link(i, (i + 1) % 4 + 4, 10000.0, 15.0))
        links.append(Link(i, i + 4, 10000.0, 15.0))
    # Cloud tier (IDs 8..11): high WAN latency (55.0 ms), 1x 1 Gbps link, large CPU/RAM
    for i in range(8, 12):
        nodes.append(Node(i, "CLOUD", 160.0, 1280.0))
        links.append(Link(i, (i + 1) % 4 + 8, 1000.0, 55.0))
    return (nodes^, links^)


def run_continuum_spillover() raises -> PythonObject:
    var fg = FineGrainedHeuristic()
    var cg = CoarseGrainedHeuristic()
    var bw_alloc = BandwidthAllocator()

    var base_fg = build_continuum_topology()
    var fg_nodes = base_fg[0].copy()
    var fg_links = base_fg[1].copy()

    var base_cg = build_continuum_topology()
    var cg_nodes = base_cg[0].copy()
    var cg_links = base_cg[1].copy()

    var cloud_nodes = List[Node]()
    var cloud_links = List[Link]()
    for i in range(8, 12):
        cloud_nodes.append(Node(i, "CLOUD", 160.0, 1280.0))
        cloud_links.append(Link(i, (i + 1) % 4 + 8, 1000.0, 55.0))

    var total_services: Int = 32
    var fg_sum: Float64 = 0.0
    var cg_sum: Float64 = 0.0
    var cl_sum: Float64 = 0.0

    var fg_edge: Int = 0
    var fg_fog: Int = 0
    var fg_cloud: Int = 0
    var cg_edge: Int = 0
    var cg_fog: Int = 0
    var cg_cloud: Int = 0

    var py_steps = Python.list()
    for step in range(1, total_services + 1):
        var svc = Service(step, "STREAM", 20.0, 160.0, 50.0)

        var p_fg = fg.allocate_service(fg_nodes, fg_links, svc)
        _ = reserve_resources(fg_nodes, p_fg, svc)
        var fg_dst = first_dest_for_node(p_fg, fg_links)
        if fg_dst >= 0:
            _ = bw_alloc.allocate_bandwidth(fg_links, p_fg, fg_dst, svc.bandwidth_required)
        var fg_lat = avg_out_latency(p_fg, fg_links)
        fg_sum += fg_lat
        var fg_tier = String("unknown")
        for idx in range(len(fg_nodes)):
            if fg_nodes[idx].id == p_fg:
                fg_tier = fg_nodes[idx].node_type
                break
        if fg_tier == "EDGE":
            fg_edge += 1
        elif fg_tier == "FOG":
            fg_fog += 1
        elif fg_tier == "CLOUD":
            fg_cloud += 1

        var p_cg = cg.allocate_service(cg_nodes, svc)
        _ = reserve_resources(cg_nodes, p_cg, svc)
        var cg_lat = avg_out_latency(p_cg, cg_links)
        cg_sum += cg_lat
        var cg_tier = String("unknown")
        for idx in range(len(cg_nodes)):
            if cg_nodes[idx].id == p_cg:
                cg_tier = cg_nodes[idx].node_type
                break
        if cg_tier == "EDGE":
            cg_edge += 1
        elif cg_tier == "FOG":
            cg_fog += 1
        elif cg_tier == "CLOUD":
            cg_cloud += 1

        var p_cl = cg.allocate_service(cloud_nodes, svc)
        _ = reserve_resources(cloud_nodes, p_cl, svc)
        var cl_lat = avg_out_latency(p_cl, cloud_links)
        cl_sum += cl_lat

        var row = Python.dict()
        row["service_idx"] = step
        row["fg_node_id"] = p_fg
        row["fg_tier"] = fg_tier
        row["fg_lat_ms"] = fg_lat
        row["fg_cum_mean_ms"] = fg_sum / Float64(step)
        row["cg_node_id"] = p_cg
        row["cg_tier"] = cg_tier
        row["cg_lat_ms"] = cg_lat
        row["cg_cum_mean_ms"] = cg_sum / Float64(step)
        row["cloud_only_cum_mean_ms"] = cl_sum / Float64(step)
        py_steps.append(row)

    var summary = Python.dict()
    summary["total_services"] = total_services
    summary["fg_tier_counts"] = Python.dict()
    summary["fg_tier_counts"]["EDGE"] = fg_edge
    summary["fg_tier_counts"]["FOG"] = fg_fog
    summary["fg_tier_counts"]["CLOUD"] = fg_cloud
    summary["cg_tier_counts"] = Python.dict()
    summary["cg_tier_counts"]["EDGE"] = cg_edge
    summary["cg_tier_counts"]["FOG"] = cg_fog
    summary["cg_tier_counts"]["CLOUD"] = cg_cloud
    summary["fg_final_mean_lat_ms"] = fg_sum / Float64(total_services)
    summary["cg_final_mean_lat_ms"] = cg_sum / Float64(total_services)
    summary["cloud_only_mean_lat_ms"] = cl_sum / Float64(total_services)
    summary["steps"] = py_steps
    return summary


def run_weight_sensitivity() raises -> PythonObject:
    var fg = FineGrainedHeuristic()
    var bw_alloc = BandwidthAllocator()

    var lambdas = List[Float64]()
    lambdas.append(0.0)
    lambdas.append(0.5)
    lambdas.append(1.0)
    lambdas.append(2.0)

    var mus = List[Float64]()
    mus.append(0.0)
    mus.append(0.002)
    mus.append(0.01)
    mus.append(0.05)

    var grid = Python.list()
    var total_services: Int = 32
    for li in range(len(lambdas)):
        for mi in range(len(mus)):
            var lw = lambdas[li]
            var mw = mus[mi]
            var base = build_continuum_topology()
            var nodes = base[0].copy()
            var links = base[1].copy()
            var lat_sum: Float64 = 0.0
            var c_edge: Int = 0
            var c_fog: Int = 0
            var c_cloud: Int = 0

            for step in range(1, total_services + 1):
                var svc = Service(step, "STREAM", 20.0, 160.0, 50.0)
                var p = fg.allocate_service(nodes, links, svc, lw, mw)
                _ = reserve_resources(nodes, p, svc)
                var dst = first_dest_for_node(p, links)
                if dst >= 0:
                    _ = bw_alloc.allocate_bandwidth(links, p, dst, svc.bandwidth_required)
                lat_sum += avg_out_latency(p, links)
                for idx in range(len(nodes)):
                    if nodes[idx].id == p:
                        var t = nodes[idx].node_type
                        if t == "EDGE":
                            c_edge += 1
                        elif t == "FOG":
                            c_fog += 1
                        elif t == "CLOUD":
                            c_cloud += 1
                        break

            var cell = Python.dict()
            cell["lambda"] = lw
            cell["mu"] = mw
            cell["mean_lat_ms"] = lat_sum / Float64(total_services)
            cell["edge"] = c_edge
            cell["fog"] = c_fog
            cell["cloud"] = c_cloud
            grid.append(cell)
    return grid


def main() raises:
    var json = Python.import_module("json")
    var fg = FineGrainedHeuristic()
    var cg = CoarseGrainedHeuristic()

    # 1. European Core (12 nodes, 18 spans) uniform benchmark
    var topo = EuropeanCoreTopology()
    var svc_a = Service(0, "SENSING", 15.0, 128.0, 100.0)
    var svc_b = Service(1, "CONTROL", 30.0, 256.0, 200.0)

    var res12 = bench_topology_ms(topo.nodes, topo.links, svc_a, 200)
    var fg_12_ms = res12[0]
    var paris_id = res12[1]
    var paris_score = fg.score_node(topo.nodes[1], topo.links)
    var london_score = fg.score_node(topo.nodes[0], topo.links)

    # Sequential placement with resource reservation
    var fg_nodes = topo.nodes.copy()
    var p_a = fg.allocate_service(fg_nodes, topo.links, svc_a)
    _ = reserve_resources(fg_nodes, p_a, svc_a)
    var p_b = fg.allocate_service(fg_nodes, topo.links, svc_b)
    _ = reserve_resources(fg_nodes, p_b, svc_b)

    # 2. Heterogeneous latency + CPU profile comparison (FineGrained vs CoarseGrained)
    var het_nodes = List[Node]()
    het_nodes.append(Node(0, "EDGE", 120.0, 1024.0))
    het_nodes.append(Node(1, "EDGE", 95.0, 1024.0))
    het_nodes.append(Node(2, "EDGE", 80.0, 1024.0))
    var het_links = List[Link]()
    het_links.append(Link(0, 1, 1000.0, 45.0))
    het_links.append(Link(1, 0, 1000.0, 45.0))
    het_links.append(Link(1, 2, 10000.0, 5.0))
    het_links.append(Link(2, 1, 10000.0, 5.0))
    het_links.append(Link(1, 2, 10000.0, 5.0))
    het_links.append(Link(2, 1, 10000.0, 5.0))

    var het_fg_id = fg.allocate_service(het_nodes, het_links, svc_a)
    var het_cg_id = cg.allocate_service(het_nodes, svc_a)

    # 3. Synthetic 50-node and 100-node scaling benchmarks
    var syn50 = build_synthetic_topology(50)
    var res50 = bench_topology_ms(syn50[0], syn50[1], svc_a, 200)
    var syn100 = build_synthetic_topology(100)
    var res100 = bench_topology_ms(syn100[0], syn100[1], svc_a, 200)

    # 4. Extended Compute Continuum Placement & Scaling Sweep (12..500 nodes)
    var sizes = List[Int]()
    sizes.append(12)
    sizes.append(25)
    sizes.append(50)
    sizes.append(100)
    sizes.append(250)
    sizes.append(500)
    var sweep = Python.list()
    for i in range(len(sizes)):
        var n_cnt = sizes[i]
        var syn = build_synthetic_topology(n_cnt)
        var r_fg = bench_topology_ms(syn[0], syn[1], svc_a, 200)
        var r_cg = bench_cg_topology_ms(syn[0], svc_a, 200)
        var entry = Python.dict()
        entry["nodes"] = n_cnt
        entry["links"] = len(syn[1])
        entry["fg_mean_ms"] = r_fg[0]
        entry["cg_mean_ms"] = r_cg[0]
        sweep.append(entry)

    var continuum_spillover = run_continuum_spillover()
    var weight_sensitivity = run_weight_sensitivity()

    var out = Python.dict()
    out["eu12_mean_ms"] = fg_12_ms
    out["eu12_selected_id"] = paris_id
    out["eu12_selected_city"] = topo.nodes[paris_id].node_type
    out["eu12_paris_score"] = paris_score
    out["eu12_london_score"] = london_score
    out["eu12_seq_service_a_node"] = p_a
    out["eu12_seq_service_b_node"] = p_b
    out["eu12_paris_remaining_cpu"] = fg_nodes[p_a].available_cpu
    out["het_fg_selected_id"] = het_fg_id
    out["het_cg_selected_id"] = het_cg_id
    out["syn50_mean_ms"] = res50[0]
    out["syn100_mean_ms"] = res100[0]
    out["scaling_sweep"] = sweep
    out["continuum_spillover"] = continuum_spillover
    out["weight_sensitivity"] = weight_sensitivity
    print(json.dumps(out))
