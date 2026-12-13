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
    """Builds a 12-node heterogeneous Compute Continuum (4 Edge, 4 Fog, 4 Cloud)
    with latency, bandwidth, PUE-scaled power, carbon intensity, and economies-of-scale pricing."""
    var nodes = List[Node]()
    var links = List[Link]()
    # Edge tier (IDs 0..3): lowest latency (3.0 ms), 4x 10 Gbps, efficient power, scarce costly footprint
    for i in range(4):
        nodes.append(Node(i, "EDGE", 60.0, 512.0, 10.0, 35.0, 1.05, 85.0, 0.06))
        for k in range(4):
            links.append(Link(i, (i + k + 1) % 8, 10000.0, 3.0, 0.0005, 0.001))
    # Fog tier (IDs 4..7): medium latency (15.0 ms), 2x 10 Gbps uplinks, moderate micro-server TDP & mid cost
    for i in range(4, 8):
        nodes.append(Node(i, "FOG", 90.0, 1024.0, 45.0, 150.0, 1.15, 210.0, 0.03))
        links.append(Link(i, (i + 1) % 4 + 4, 10000.0, 15.0, 0.002, 0.003))
        links.append(Link(i, i + 4, 10000.0, 15.0, 0.002, 0.003))
    # Cloud tier (IDs 8..11): high WAN latency (55.0 ms), 1x 1 Gbps link, high TDP/PUE, lowest economies-of-scale compute cost
    for i in range(8, 12):
        nodes.append(Node(i, "CLOUD", 160.0, 1280.0, 120.0, 360.0, 1.40, 329.0, 0.015))
        links.append(Link(i, (i + 1) % 4 + 8, 1000.0, 55.0, 0.008, 0.004))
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


def eval_continuum_strategy(strategy_name: String, total_services: Int) raises -> PythonObject:
    """Runs a full continuum placement trace under a specified policy and aggregates
    latency, PUE-scaled cluster power, carbon emissions, hourly cost, and consolidation."""
    var fg = FineGrainedHeuristic()
    var cg = CoarseGrainedHeuristic()
    var bw_alloc = BandwidthAllocator()
    var base = build_continuum_topology()
    var nodes = base[0].copy()
    var links = base[1].copy()

    var lat_sum: Float64 = 0.0
    var net_power_w: Float64 = 0.0
    var net_carbon_g_hr: Float64 = 0.0
    var svc_cost_hr: Float64 = 0.0
    var c_edge: Int = 0
    var c_fog: Int = 0
    var c_cloud: Int = 0

    for step in range(1, total_services + 1):
        var svc = Service(step, "STREAM", 20.0, 160.0, 50.0)
        var p: Int
        if strategy_name == "CoarseGrained":
            p = cg.allocate_service(nodes, svc)
        else:
            p = fg.allocate_service_by_policy(nodes, links, svc, strategy_name)
        _ = reserve_resources(nodes, p, svc)
        var dst = first_dest_for_node(p, links)
        if dst >= 0:
            _ = bw_alloc.allocate_bandwidth(links, p, dst, svc.bandwidth_required)

        lat_sum += avg_out_latency(p, links)
        # Transport energy and hourly cost from host outgoing links
        var out_cnt: Int = 0
        var sum_e: Float64 = 0.0
        var sum_bw_c: Float64 = 0.0
        for li in range(len(links)):
            if links[li].source_id == p:
                out_cnt += 1
                sum_e += links[li].energy_per_mbps_w
                sum_bw_c += links[li].unit_bw_cost
        var avg_e = (sum_e / Float64(out_cnt)) if out_cnt > 0 else 0.0
        var avg_bw_c = (sum_bw_c / Float64(out_cnt)) if out_cnt > 0 else 0.0
        var step_net_w = svc.bandwidth_required * avg_e
        net_power_w += step_net_w

        for idx in range(len(nodes)):
            if nodes[idx].id == p:
                var t = nodes[idx].node_type
                if t == "EDGE":
                    c_edge += 1
                elif t == "FOG":
                    c_fog += 1
                elif t == "CLOUD":
                    c_cloud += 1
                net_carbon_g_hr += (step_net_w / 1000.0) * nodes[idx].carbon_intensity
                svc_cost_hr += (svc.cpu_required * nodes[idx].unit_cpu_cost) + (svc.bandwidth_required * avg_bw_c)
                break

    var compute_power_w: Float64 = 0.0
    var compute_carbon_g_hr: Float64 = 0.0
    var active_hosts: Int = 0
    for idx in range(len(nodes)):
        if nodes[idx].is_active():
            active_hosts += 1
            compute_power_w += nodes[idx].current_power_w()
            compute_carbon_g_hr += nodes[idx].carbon_rate_g_per_hr()

    var total_power_w = compute_power_w + net_power_w
    var total_carbon_g_hr = compute_carbon_g_hr + net_carbon_g_hr

    var res = Python.dict()
    res["policy"] = strategy_name
    res["total_services"] = total_services
    res["mean_lat_ms"] = lat_sum / Float64(total_services)
    res["compute_power_w"] = compute_power_w
    res["net_power_w"] = net_power_w
    res["total_power_w"] = total_power_w
    res["total_carbon_g_hr"] = total_carbon_g_hr
    res["total_cost_hr"] = svc_cost_hr
    res["active_hosts"] = active_hosts
    res["idle_hosts_saved"] = len(nodes) - active_hosts
    res["edge_count"] = c_edge
    res["fog_count"] = c_fog
    res["cloud_count"] = c_cloud
    return res


def run_continuum_policy_comparison() raises -> PythonObject:
    var policies = List[String]()
    policies.append("CoarseGrained")
    policies.append("LATENCY_FIRST")
    policies.append("ENERGY_AWARE")
    policies.append("CARBON_AWARE")
    policies.append("COST_AWARE")
    policies.append("BALANCED_GREEN")

    var out = Python.dict()
    var res16 = Python.list()
    var res28 = Python.list()
    for i in range(len(policies)):
        res16.append(eval_continuum_strategy(policies[i], 16))
        res28.append(eval_continuum_strategy(policies[i], 28))
    out["services_16"] = res16
    out["services_28"] = res28
    return out


def run_european_carbon_comparison() raises -> PythonObject:
    """Places 20 scientific services across the 12-city EuropeanCoreTopology under each policy
    to evaluate host consolidation and EEA regional grid carbon reductions."""
    var fg = FineGrainedHeuristic()
    var bw_alloc = BandwidthAllocator()

    var policies = List[String]()
    policies.append("LATENCY_FIRST")
    policies.append("ENERGY_AWARE")
    policies.append("CARBON_AWARE")
    policies.append("COST_AWARE")
    policies.append("BALANCED_GREEN")

    var total_services: Int = 20
    var results = Python.list()
    for pi in range(len(policies)):
        var pol = policies[pi]
        var topo = EuropeanCoreTopology()
        var nodes = topo.nodes.copy()
        var links = topo.links.copy()

        var net_power_w: Float64 = 0.0
        var net_carbon_g_hr: Float64 = 0.0
        var weighted_carbon_sum: Float64 = 0.0
        var deg_sum: Int = 0
        var city_counts = Python.dict()

        for step in range(1, total_services + 1):
            var svc = Service(step, "SCI_TASK", 25.0, 200.0, 100.0)
            var p = fg.allocate_service_by_policy(nodes, links, svc, pol)
            _ = reserve_resources(nodes, p, svc)
            var dst = first_dest_for_node(p, links)
            if dst >= 0:
                _ = bw_alloc.allocate_bandwidth(links, p, dst, svc.bandwidth_required)

            var out_cnt: Int = 0
            var sum_e: Float64 = 0.0
            for li in range(len(links)):
                if links[li].source_id == p:
                    out_cnt += 1
                    sum_e += links[li].energy_per_mbps_w
            deg_sum += out_cnt
            var avg_e = (sum_e / Float64(out_cnt)) if out_cnt > 0 else 0.0
            var step_net_w = svc.bandwidth_required * avg_e
            net_power_w += step_net_w

            for idx in range(len(nodes)):
                if nodes[idx].id == p:
                    var cname = nodes[idx].node_type
                    weighted_carbon_sum += nodes[idx].carbon_intensity
                    net_carbon_g_hr += (step_net_w / 1000.0) * nodes[idx].carbon_intensity
                    if cname in city_counts:
                        city_counts[cname] = city_counts[cname] + 1
                    else:
                        city_counts[cname] = 1
                    break

        var compute_power_w: Float64 = 0.0
        var compute_carbon_g_hr: Float64 = 0.0
        var active_cities: Int = 0
        for idx in range(len(nodes)):
            if nodes[idx].is_active():
                active_cities += 1
                compute_power_w += nodes[idx].current_power_w()
                compute_carbon_g_hr += nodes[idx].carbon_rate_g_per_hr()

        var entry = Python.dict()
        entry["policy"] = pol
        entry["total_services"] = total_services
        entry["total_power_w"] = compute_power_w + net_power_w
        entry["total_carbon_g_hr"] = compute_carbon_g_hr + net_carbon_g_hr
        entry["mean_grid_carbon_g_kwh"] = weighted_carbon_sum / Float64(total_services)
        entry["active_cities"] = active_cities
        entry["avg_city_degree"] = Float64(deg_sum) / Float64(total_services)
        entry["city_counts"] = city_counts
        results.append(entry)
    return results


def run_pareto_sweep() raises -> PythonObject:
    """Sweeps energy (eta_w) and cost (kappa_w) penalty weights on the 16-service
    3-tier continuum workload to trace the power/cost/latency Pareto frontier."""
    var fg = FineGrainedHeuristic()
    var bw_alloc = BandwidthAllocator()

    var etas = List[Float64]()
    etas.append(0.0)
    etas.append(0.5)
    etas.append(1.5)
    etas.append(3.0)
    etas.append(6.0)

    var kappas = List[Float64]()
    kappas.append(0.0)
    kappas.append(50.0)
    kappas.append(120.0)
    kappas.append(220.0)
    kappas.append(350.0)
    kappas.append(500.0)

    var grid = Python.list()
    var total_services: Int = 16
    for ei in range(len(etas)):
        for ki in range(len(kappas)):
            var ew = etas[ei]
            var kw = kappas[ki]
            var base = build_continuum_topology()
            var nodes = base[0].copy()
            var links = base[1].copy()

            var lat_sum: Float64 = 0.0
            var net_power_w: Float64 = 0.0
            var net_carbon_g_hr: Float64 = 0.0
            var svc_cost_hr: Float64 = 0.0
            for step in range(1, total_services + 1):
                var svc = Service(step, "STREAM", 20.0, 160.0, 50.0)
                var p = fg.allocate_service(nodes, links, svc, 0.5, 0.01, ew, 0.0, kw)
                _ = reserve_resources(nodes, p, svc)
                var dst = first_dest_for_node(p, links)
                if dst >= 0:
                    _ = bw_alloc.allocate_bandwidth(links, p, dst, svc.bandwidth_required)
                lat_sum += avg_out_latency(p, links)

                var out_cnt: Int = 0
                var sum_e: Float64 = 0.0
                var sum_bw_c: Float64 = 0.0
                for li in range(len(links)):
                    if links[li].source_id == p:
                        out_cnt += 1
                        sum_e += links[li].energy_per_mbps_w
                        sum_bw_c += links[li].unit_bw_cost
                var avg_e = (sum_e / Float64(out_cnt)) if out_cnt > 0 else 0.0
                var avg_bw_c = (sum_bw_c / Float64(out_cnt)) if out_cnt > 0 else 0.0
                var step_net_w = svc.bandwidth_required * avg_e
                net_power_w += step_net_w
                for idx in range(len(nodes)):
                    if nodes[idx].id == p:
                        net_carbon_g_hr += (step_net_w / 1000.0) * nodes[idx].carbon_intensity
                        svc_cost_hr += (svc.cpu_required * nodes[idx].unit_cpu_cost) + (svc.bandwidth_required * avg_bw_c)
                        break

            var compute_power_w: Float64 = 0.0
            var compute_carbon_g_hr: Float64 = 0.0
            var active_hosts: Int = 0
            for idx in range(len(nodes)):
                if nodes[idx].is_active():
                    active_hosts += 1
                    compute_power_w += nodes[idx].current_power_w()
                    compute_carbon_g_hr += nodes[idx].carbon_rate_g_per_hr()

            var cell = Python.dict()
            cell["eta_w"] = ew
            cell["kappa_w"] = kw
            cell["mean_lat_ms"] = lat_sum / Float64(total_services)
            cell["total_power_w"] = compute_power_w + net_power_w
            cell["total_carbon_g_hr"] = compute_carbon_g_hr + net_carbon_g_hr
            cell["total_cost_hr"] = svc_cost_hr
            cell["active_hosts"] = active_hosts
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
    var policy_comparison = run_continuum_policy_comparison()
    var european_carbon = run_european_carbon_comparison()
    var pareto_sweep = run_pareto_sweep()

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
    out["policy_comparison"] = policy_comparison
    out["european_carbon"] = european_carbon
    out["pareto_sweep"] = pareto_sweep
    print(json.dumps(out))
