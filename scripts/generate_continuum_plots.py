#!/usr/bin/env python3
"""
Generates Compute Continuum publication figures from scripts/continuum_results.json:
  - scripts/continuum_placement.pdf & _paper/continuum_placement.pdf (Fig. 3)
  - scripts/continuum_control_plane.pdf & _paper/continuum_control_plane.pdf (Fig. 4)
"""

import json
import os
import shutil
import matplotlib.pyplot as plt
import numpy as np

plt.rcParams.update({
    "font.family": "serif",
    "font.size": 9,
    "axes.labelsize": 9,
    "axes.titlesize": 9.5,
    "xtick.labelsize": 8,
    "ytick.labelsize": 8,
    "legend.fontsize": 7,
    "grid.alpha": 0.3,
    "grid.linestyle": "--",
})


def load_results():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    cont_path = os.path.join(script_dir, "continuum_results.json")
    with open(cont_path, "r") as f:
        cont = json.load(f)
    return cont, script_dir


def copy_to_paper(src_path, filename):
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    paper_dir = os.path.join(repo_root, "_paper")
    if os.path.isdir(paper_dir):
        dst = os.path.join(paper_dir, filename)
        shutil.copyfile(src_path, dst)
        print(f"Copied {src_path} to {dst}")


def make_placement_figure(cont, out_dir):
    mojo = cont["mojo_continuum"]
    spill = mojo["continuum_spillover"]
    steps = spill["steps"]
    sweep = mojo["scaling_sweep"]
    neo4j_map_ms = mojo["neo4j_mapping_write"]["mean_ms"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(8.2, 3.05))

    # (a) 3-Tier Compute Continuum Sequential Placement & Spillover
    x = np.array([s["service_idx"] for s in steps])
    y_fg = np.array([s["fg_cum_mean_ms"] for s in steps])
    y_cg = np.array([s["cg_cum_mean_ms"] for s in steps])
    y_cl = np.array([s["cloud_only_cum_mean_ms"] for s in steps])

    ax1.axvspan(1, 12.5, color="#1f77b4", alpha=0.06)
    ax1.axvspan(12.5, 28.5, color="#ff7f0e", alpha=0.06)
    ax1.axvspan(28.5, 32, color="#d62728", alpha=0.06)
    ax1.axvline(12.5, color="0.45", linestyle=":", linewidth=1.0)
    ax1.axvline(28.5, color="0.45", linestyle=":", linewidth=1.0)

    ax1.plot(x, y_cl, color="#7f7f7f", linestyle=":", linewidth=1.5, label="Cloud-Only (55.0 ms)")
    ax1.plot(x, y_cg, color="#d62728", linestyle="--", marker="s", markevery=4, markersize=4.5, linewidth=1.5,
             label=f"Coarse-Grained ({spill['cg_final_mean_lat_ms']:.1f} ms)")
    ax1.plot(x, y_fg, color="#1f77b4", linestyle="-", marker="o", markevery=4, markersize=4.5, linewidth=1.8,
             label=f"Fine-Grained ({spill['fg_final_mean_lat_ms']:.1f} ms)")

    ax1.text(6.8, 69.5, "Edge Tier\n(12/12)", ha="center", va="top", fontsize=6.8, color="#1f77b4")
    ax1.text(20.5, 69.5, "Fog Spillover\n(16/16)", ha="center", va="top", fontsize=6.8, color="#b25900")
    ax1.text(30.2, 69.5, "Cloud\n(4)", ha="center", va="top", fontsize=6.8, color="#b02020")

    ax1.set_xlabel("Sequential Service Request Index ($k$)")
    ax1.set_ylabel("Cumulative Mean Link Latency (ms)")
    ax1.set_title("(a) 3-Tier Continuum Placement & Spillover")
    ax1.set_xlim(0.5, 32.5)
    ax1.set_ylim(0, 73)
    ax1.set_xticks([1, 8, 12, 20, 28, 32])
    ax1.grid(True)
    ax1.legend(loc="center right", bbox_to_anchor=(0.98, 0.45), framealpha=0.95, fontsize=6.8)

    # (b) Compiled Mojo Placement Scaling vs Neo4j Commit Reference
    v_nodes = np.array([row["nodes"] for row in sweep])
    fg_ms = np.array([row["fg_mean_ms"] for row in sweep])
    cg_ms = np.array([row["cg_mean_ms"] for row in sweep])

    ax2.plot(v_nodes, fg_ms, marker="o", markersize=4.5, linewidth=1.7, color="#1f77b4",
             label=r"Mojo Fine-Grained $O(|V|\cdot|E|)$")
    ax2.plot(v_nodes, cg_ms, marker="^", markersize=4.5, linewidth=1.4, linestyle="-.", color="#2ca02c",
             label=r"Mojo Coarse-Grained $O(|V|)$")
    ax2.axhline(neo4j_map_ms, color="#9467bd", linestyle="--", linewidth=1.4,
                label=f"Neo4j :MAPPED_TO Commit ({neo4j_map_ms:.2f} ms)")

    ax2.set_yscale("log")
    ax2.set_xlabel("Physical Network Size ($|V|$ Nodes)")
    ax2.set_ylabel("Execution Latency (ms, log scale)")
    ax2.set_title("(b) Compiled Mojo Heuristic Scaling")
    ax2.set_xticks([12, 100, 250, 500])
    ax2.set_ylim(2e-5, 450.0)
    ax2.grid(True, which="both", axis="y")
    ax2.grid(True, axis="x")
    ax2.legend(loc="upper left", framealpha=0.95, fontsize=6.6)

    plt.tight_layout()
    out_path = os.path.join(out_dir, "continuum_placement.pdf")
    plt.savefig(out_path, bbox_inches="tight")
    plt.close(fig)
    copy_to_paper(out_path, "continuum_placement.pdf")


def make_control_plane_figure(cont, out_dir):
    dhg = cont["dhg_scaling"]
    ablation = cont["window_ablation"]
    sync_async = cont["sync_async_continuum_rtt"]
    tel = cont["telemetry_uplink_scaling"]

    fig, ((ax1, ax2), (ax3, ax4)) = plt.subplots(2, 2, figsize=(8.2, 4.9))

    # (a) Multi-Hop DHG Graph-Size Scaling (10..250 nodes)
    n_nodes = np.array([r["nodes"] for r in dhg])
    neo_cyc = np.array([r["neo4j_dicycle"]["mean_ms"] for r in dhg])
    neo_cyc_ci = np.array([r["neo4j_dicycle"]["ci95_ms"] for r in dhg])
    neo_prn = np.array([r["neo4j_prune"]["mean_ms"] for r in dhg])
    neo_prn_ci = np.array([r["neo4j_prune"]["ci95_ms"] for r in dhg])
    neo_hs = np.array([r["neo4j_hotswap"]["mean_ms"] for r in dhg])
    neo_hs_ci = np.array([r["neo4j_hotswap"]["ci95_ms"] for r in dhg])
    pg_cyc = np.array([r["postgres_dicycle"]["mean_ms"] for r in dhg])
    pg_cyc_ci = np.array([r["postgres_dicycle"]["ci95_ms"] for r in dhg])
    pg_prn = np.array([r["postgres_prune"]["mean_ms"] for r in dhg])
    pg_prn_ci = np.array([r["postgres_prune"]["ci95_ms"] for r in dhg])

    ax1.errorbar(n_nodes, neo_prn, yerr=neo_prn_ci, marker="s", markersize=4, capsize=2, linewidth=1.5, color="#1f77b4",
                 label="Neo4j Prune")
    ax1.errorbar(n_nodes, neo_hs, yerr=neo_hs_ci, marker="D", markersize=3.8, capsize=2, linewidth=1.4, linestyle="--",
                 color="#9467bd", label="Neo4j Hot-Swap")
    ax1.errorbar(n_nodes, neo_cyc, yerr=neo_cyc_ci, marker="o", markersize=4, capsize=2, linewidth=1.5, color="#2ca02c",
                 label="Neo4j Dicycle")
    ax1.errorbar(n_nodes, pg_prn, yerr=pg_prn_ci, marker="^", markersize=4, capsize=2, linewidth=1.3, linestyle=":",
                 color="#d62728", label="PG CTE Prune")
    ax1.errorbar(n_nodes, pg_cyc, yerr=pg_cyc_ci, marker="v", markersize=4, capsize=2, linewidth=1.3, linestyle="-.",
                 color="#ff7f0e", label="PG CTE Dicycle")

    max_y1 = float(np.max(neo_prn + neo_prn_ci))
    ax1.set_ylim(0, max(19.0, max_y1 * 1.45))
    ax1.set_xticks([10, 50, 100, 150, 200, 250])
    ax1.set_xlabel("DHG Size ($|N|$ Service Nodes)")
    ax1.set_ylabel("Mean Latency (ms)")
    ax1.set_title("(a) DHG Traversal & Hot-Swap Scaling (95% CI)")
    ax1.grid(True)
    ax1.legend(loc="upper right", ncol=2, fontsize=6.2, framealpha=0.95, columnspacing=0.8, handlelength=1.6)

    # (b) Contention-Spread Window Ablation (d=16 workers)
    wins = [r["window"] for r in ablation]
    tput = np.array([r["throughput_tasks_s"] for r in ablation])
    retries = np.array([r["recheck_retries"] for r in ablation])
    x_pos = np.arange(len(wins))

    bars = ax2.bar(x_pos, tput, width=0.52, color="#1f77b4", alpha=0.85, label="Throughput (tasks/s)")
    ax2.set_ylabel("Throughput (tasks/s)", color="#1f77b4")
    ax2.tick_params(axis="y", labelcolor="#1f77b4")
    ax2.set_ylim(0, float(np.max(tput)) * 1.42)
    ax2.set_xticks(x_pos)
    ax2.set_xticklabels([str(w) for w in wins])
    ax2.set_xlabel("Candidate Window Size ($W$, $d=16$ Workers)")
    ax2.set_title("(b) Contention-Spread Window Ablation")
    ax2.grid(True, axis="y")

    ax2_r = ax2.twinx()
    line_ret = ax2_r.plot(x_pos, retries, color="#d62728", marker="o", markersize=4.5, linewidth=1.6,
                          label="Recheck Retries")
    ax2_r.set_ylabel("Recheck Retries", color="#d62728")
    ax2_r.tick_params(axis="y", labelcolor="#d62728")
    ax2_r.set_ylim(0, float(np.max(retries)) * 1.32)

    handles1, labels1 = ax2.get_legend_handles_labels()
    handles2, labels2 = ax2_r.get_legend_handles_labels()
    ax2.legend(handles1 + handles2, labels1 + labels2, loc="upper center", ncol=2, fontsize=6.4, framealpha=0.95)

    # (c) Sync vs Async Thin-Edge Closed-Loop across Injected Continuum RTT Tiers
    rtts = [r["injected_rtt_ms"] for r in sync_async]
    tier_labels = ["0 ms\n(Local)", "5 ms\n(Edge)", "20 ms\n(Fog)", "50 ms\n(Cloud)"]
    sync_m = np.array([r["sync"]["mean_ms"] for r in sync_async])
    sync_ci = np.array([r["sync"]["ci95_ms"] for r in sync_async])
    async_m = np.array([r["async"]["mean_ms"] for r in sync_async])
    async_ci = np.array([r["async"]["ci95_ms"] for r in sync_async])
    reds = [r["async_reduction_pct"] for r in sync_async]

    x3 = np.arange(len(rtts))
    w3 = 0.34
    ax3.bar(x3 - w3 / 2, sync_m, width=w3, yerr=sync_ci, capsize=2, color="#d62728", alpha=0.88,
            label="Sync Blocking (CONFIRMED)")
    ax3.bar(x3 + w3 / 2, async_m, width=w3, yerr=async_ci, capsize=2, color="#1f77b4", alpha=0.90,
            label="Async Thin Edge (ASYNC_EMITTED)")

    for i in range(len(rtts)):
        top_y = max(sync_m[i] + sync_ci[i], async_m[i] + async_ci[i])
        ax3.annotate(f"-{reds[i]:.1f}%", xy=(x3[i], top_y), xytext=(0, 3), textcoords="offset points",
                     ha="center", va="bottom", fontsize=6.8, fontweight="bold", color="#1f77b4")

    ax3.set_xticks(x3)
    ax3.set_xticklabels(tier_labels)
    ax3.set_xlabel("Injected Continuum Control-Plane RTT")
    ax3.set_ylabel("Closed-Loop Cycle Time (ms)")
    ax3.set_title("(c) Sync vs. Async Thin-Edge Loops (95% CI)")
    ax3.set_ylim(0, float(np.max(sync_m + sync_ci)) * 1.24)
    ax3.grid(True, axis="y")
    ax3.legend(loc="upper left", fontsize=6.4, framealpha=0.95)

    # (d) Real Multi-Stream 30 kHz LFP Telemetry Uplink Scaling
    streams = np.array([r["streams"] for r in tel])
    raw_mbps = np.array([r["raw_mbps"] for r in tel])
    edge_mbps = np.array([r["edge_mbps"] for r in tel])

    ax4.plot(streams, raw_mbps, marker="s", markersize=4.5, linewidth=1.6, linestyle="--", color="#d62728",
             label="Raw LFP Cloud Offload")
    ax4.plot(streams, edge_mbps, marker="o", markersize=4.5, linewidth=1.7, color="#2ca02c",
             label="Edge-Filtered Biomarkers (99.97% red.)")
    ax4.axhline(10.0, color="0.35", linestyle=":", linewidth=1.3, label="10 Mbps Edge Uplink Ceiling")

    ax4.set_yscale("log")
    ax4.set_xticks(streams)
    ax4.set_ylim(2e-4, 220.0)
    ax4.set_xlabel("Concurrent 30 kHz 4-Ch LFP Streams")
    ax4.set_ylabel("Uplink Bandwidth (Mbps, log)")
    ax4.set_title("(d) Multi-Stream LFP Uplink Scaling")
    ax4.grid(True, which="both", axis="y")
    ax4.grid(True, axis="x")
    ax4.legend(loc="center right", bbox_to_anchor=(0.98, 0.50), fontsize=6.3, framealpha=0.95)

    plt.tight_layout()
    out_path = os.path.join(out_dir, "continuum_control_plane.pdf")
    plt.savefig(out_path, bbox_inches="tight")
    plt.close(fig)
    copy_to_paper(out_path, "continuum_control_plane.pdf")


def main():
    cont, script_dir = load_results()
    make_placement_figure(cont, script_dir)
    make_control_plane_figure(cont, script_dir)


if __name__ == "__main__":
    main()
