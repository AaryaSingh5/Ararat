from std.collections import List
from std.python import Python, PythonObject
from src.core.service import Service
from src.sim.topology import EuropeanCoreTopology
from src.optimization.heuristics import FineGrainedHeuristic, reserve_resources
from src.optimization.bandwidth_allocation import BandwidthAllocator


def main() raises:
    """
    Evaluates the 6-service Federated Earth-Observation Analytics workflow
    across all 5 Ararat scheduling policies on the 12-city European optical topology
    using the compiled Mojo FineGrainedHeuristic and resource/bandwidth reservations.
    Prints structured JSON to stdout.
    """
    var json = Python.import_module("json")
    var py_time = Python.import_module("time")
    var fg = FineGrainedHeuristic()
    var bw_alloc = BandwidthAllocator()

    var policies = List[String]()
    policies.append("LATENCY_FIRST")
    policies.append("ENERGY_AWARE")
    policies.append("CARBON_AWARE")
    policies.append("COST_AWARE")
    policies.append("BALANCED_GREEN")

    var cpus = List[Float64]()
    cpus.append(25.0)
    cpus.append(30.0)
    cpus.append(30.0)
    cpus.append(15.0)
    cpus.append(35.0)
    cpus.append(20.0)

    var mems = List[Float64]()
    mems.append(256.0)
    mems.append(384.0)
    mems.append(384.0)
    mems.append(128.0)
    mems.append(512.0)
    mems.append(256.0)

    var bws = List[Float64]()
    bws.append(200.0)
    bws.append(150.0)
    bws.append(150.0)
    bws.append(100.0)
    bws.append(180.0)
    bws.append(80.0)

    var names = List[String]()
    names.append("Satellite Tile Ingest")
    names.append("Cloud Masking Branch")
    names.append("Spectral NDVI Branch")
    names.append("Metadata Archive")
    names.append("Multi-Band Fusion Join")
    names.append("Radiometric Calibration")

    var summary = Python.dict()

    for pi in range(len(policies)):
        var pol = policies[pi]
        var topo = EuropeanCoreTopology()
        var nodes = topo.nodes.copy()
        var links = topo.links.copy()

        var placements = Python.list()
        var city_counts = Python.dict()
        var net_power_w: Float64 = 0.0
        var net_carbon_g_hr: Float64 = 0.0
        var weighted_carbon_sum: Float64 = 0.0
        var svc_cost_hr: Float64 = 0.0

        var t0 = py_time.perf_counter_ns()
        for si in range(len(cpus)):
            var svc = Service(si, names[si], cpus[si], mems[si], bws[si])
            var p = fg.allocate_service_by_policy(nodes, links, svc, pol)
            _ = reserve_resources(nodes, p, svc)

            for li in range(len(links)):
                if links[li].source_id == p and links[li].available_bandwidth >= svc.bandwidth_required:
                    _ = bw_alloc.allocate_bandwidth(links, p, links[li].dest_id, svc.bandwidth_required)
                    break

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

            for ni in range(len(nodes)):
                if nodes[ni].id == p:
                    var cname = nodes[ni].node_type
                    net_carbon_g_hr += (step_net_w / 1000.0) * nodes[ni].carbon_intensity
                    weighted_carbon_sum += nodes[ni].carbon_intensity
                    svc_cost_hr += (svc.cpu_required * nodes[ni].unit_cpu_cost) + (svc.bandwidth_required * avg_bw_c)
                    var item = Python.dict()
                    item["service_id"] = si
                    item["service_name"] = names[si]
                    item["node_id"] = p
                    item["city"] = cname
                    item["grid_carbon_g_kwh"] = nodes[ni].carbon_intensity
                    placements.append(item)
                    if cname in city_counts:
                        city_counts[cname] = city_counts[cname] + 1
                    else:
                        city_counts[cname] = 1
                    break
        var t1 = py_time.perf_counter_ns()
        var solve_us = atof(String(t1 - t0)) / 1000.0

        var compute_power_w: Float64 = 0.0
        var compute_carbon_g_hr: Float64 = 0.0
        var active_cities: Int = 0
        for ni in range(len(nodes)):
            if nodes[ni].is_active():
                active_cities += 1
                compute_power_w += nodes[ni].current_power_w()
                compute_carbon_g_hr += nodes[ni].carbon_rate_g_per_hr()

        var entry = Python.dict()
        entry["policy"] = pol
        entry["total_services"] = len(cpus)
        entry["solve_us"] = solve_us
        entry["active_cities"] = active_cities
        entry["total_power_w"] = compute_power_w + net_power_w
        entry["total_carbon_g_hr"] = compute_carbon_g_hr + net_carbon_g_hr
        entry["mean_grid_carbon_g_kwh"] = weighted_carbon_sum / Float64(len(cpus))
        entry["total_cost_hr"] = svc_cost_hr
        entry["city_counts"] = city_counts
        entry["placements"] = placements
        summary[pol] = entry

    print(json.dumps(summary))
