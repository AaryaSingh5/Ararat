from std.collections import List
from std.python import Python
from src.core.node import Node
from src.core.link import Link
from src.core.service import Service
from src.sim.topology import EuropeanCoreTopology
from src.optimization.heuristics import FineGrainedHeuristic, CoarseGrainedHeuristic, reserve_resources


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
    # Warmup
    var chosen: Int = -1
    for _ in range(10):
        chosen = fg.allocate_service(nodes, links, service)
    var t0 = py_time.perf_counter_ns()
    for _ in range(iters):
        chosen = fg.allocate_service(nodes, links, service)
    var t1 = py_time.perf_counter_ns()
    var mean_ms = atof(String((t1 - t0))) / (Float64(iters) * 1e6)
    return (mean_ms, chosen)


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
    het_nodes.append(Node(0, "EDGE", 120.0, 1024.0))  # Peripheral high-CPU node (high latency)
    het_nodes.append(Node(1, "EDGE", 95.0, 1024.0))   # Central well-connected low-latency hub
    het_nodes.append(Node(2, "EDGE", 80.0, 1024.0))   # Moderate node
    var het_links = List[Link]()
    # Node 0 has 1 high-latency link (45 ms, 1 Gbps)
    het_links.append(Link(0, 1, 1000.0, 45.0))
    het_links.append(Link(1, 0, 1000.0, 45.0))
    # Node 1 has 3 low-latency high-bw links (5 ms, 10 Gbps)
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
    print(json.dumps(out))
