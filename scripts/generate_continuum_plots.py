#!/usr/bin/env python3
"""
Generates the merged 6-panel (2x3) Compute Continuum & Northbound Control-Plane figure:
  - scripts/continuum_control_plane.pdf & _paper/continuum_control_plane.pdf
from scripts/continuum_results.json and scripts/resilience_results.json:
  (a) DHG Traversal & Hot-Swap Scaling across 10..250 nodes
  (b) Contention-Spread Window Ablation (W=1..64, d=16)
  (c) Sync vs. Async Thin-Edge Loops across injected RTT tiers
  (d) Multi-Stream 30 kHz LFP Telemetry Uplink Scaling
  (e) 4x4 Placement Sensitivity heatmap across (lambda, mu) weights
  (f) Live Northbound HTTP API end-to-end latencies (N=50)
"""

import json
import os
import shutil
import matplotlib.patches as patches
import matplotlib.pyplot as plt
import numpy as np

plt.rcParams.update({
    "font.family": "serif",
    "font.size": 9.4,
    "axes.labelsize": 9.3,
    "axes.titlesize": 9.7,
    "xtick.labelsize": 8.2,
    "ytick.labelsize": 8.2,
    "legend.fontsize": 6.6,
    "grid.alpha": 0.3,
    "grid.linestyle": "--",
})


def load_results():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(script_dir, "continuum_results.json"), "r") as f:
        cont = json.load(f)
    with open(os.path.join(script_dir, "resilience_results.json"), "r") as f:
        res_data = json.load(f)
    return cont, res_data, script_dir


def copy_to_paper(src_path, filename):
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    paper_dir = os.path.join(repo_root, "_paper")
    if os.path.isdir(paper_dir):
        dst = os.path.join(paper_dir, filename)
        shutil.copyfile(src_path, dst)
        print(f"Copied {src_path} to {dst}")


def make_control_plane_figure(cont, res_data, out_dir):
    dhg = cont["dhg_scaling"]
    ablation = cont["window_ablation"]
    sync_async = cont["sync_async_continuum_rtt"]
    tel = cont["telemetry_uplink_scaling"]
    ws = res_data["weight_sensitivity"]
    http = res_data["northbound_http_api"]

    fig = plt.figure(figsize=(9.85, 4.65))
    # Explicit asymmetric column spacing: tight left gap (0.068) vs. twin/cbar middle gap (0.105)
    w_col = 0.250
    h_row = 0.335
    x_cols = [0.062, 0.380, 0.735]
    y_rows = [0.605, 0.095]
    ax1 = fig.add_axes([x_cols[0], y_rows[0], w_col, h_row])
    ax2 = fig.add_axes([x_cols[1], y_rows[0], w_col, h_row])
    ax3 = fig.add_axes([x_cols[2], y_rows[0], w_col, h_row])
    ax4 = fig.add_axes([x_cols[0], y_rows[1], w_col, h_row])
    ax5 = fig.add_axes([x_cols[1], y_rows[1], w_col, h_row])
    ax6 = fig.add_axes([x_cols[2], y_rows[1], w_col, h_row])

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
    ax1.errorbar(n_nodes, neo_hs, yerr=neo_hs_ci, marker="D", markersize=3.6, capsize=2, linewidth=1.4, linestyle="--",
                 color="#9467bd", label="Neo4j Hot-Swap")
    ax1.errorbar(n_nodes, neo_cyc, yerr=neo_cyc_ci, marker="o", markersize=4, capsize=2, linewidth=1.5, color="#2ca02c",
                 label="Neo4j Dicycle")
    ax1.errorbar(n_nodes, pg_prn, yerr=pg_prn_ci, marker="^", markersize=4, capsize=2, linewidth=1.3, linestyle=":",
                 color="#d62728", label="PG CTE Prune")
    ax1.errorbar(n_nodes, pg_cyc, yerr=pg_cyc_ci, marker="v", markersize=4, capsize=2, linewidth=1.3, linestyle="-.",
                 color="#ff7f0e", label="PG CTE Dicycle")

    max_y1 = float(np.max(neo_prn + neo_prn_ci))
    ax1.set_ylim(0, max(19.0, max_y1 * 1.48))
    ax1.set_xticks([10, 50, 100, 150, 200, 250])
    ax1.set_xlabel("DHG Size ($|N|$ Service Nodes)")
    ax1.set_ylabel("Mean Latency (ms)", labelpad=2.0)
    ax1.set_title("(a) DHG Traversal & Hot-Swap (95% CI)")
    ax1.grid(True)
    ax1.legend(loc="upper right", ncol=2, fontsize=6.0, framealpha=0.95, columnspacing=0.6, handlelength=1.4)

    # (b) Contention-Spread Window Ablation (d=16 workers)
    wins = [r["window"] for r in ablation]
    tput = np.array([r["throughput_tasks_s"] for r in ablation])
    retries = np.array([r["recheck_retries"] for r in ablation])
    x_pos = np.arange(len(wins))

    ax2.bar(x_pos, tput, width=0.52, color="#1f77b4", alpha=0.85, label="Throughput (tasks/s)")
    ax2.set_ylabel("Throughput (tasks/s)", color="#1f77b4", labelpad=2.0)
    ax2.tick_params(axis="y", labelcolor="#1f77b4")
    ax2.set_ylim(0, float(np.max(tput)) * 1.42)
    ax2.set_xticks(x_pos)
    ax2.set_xticklabels([str(w) for w in wins])
    ax2.set_xlabel("Candidate Window Size ($W$, $d=16$)")
    ax2.set_title("(b) Contention-Spread Window Ablation")
    ax2.grid(True, axis="y")

    ax2_r = ax2.twinx()
    ax2_r.plot(x_pos, retries, color="#d62728", marker="o", markersize=4.2, linewidth=1.6,
               label="Recheck Retries")
    ax2_r.set_ylabel("Retries", color="#d62728", labelpad=2.0)
    ax2_r.tick_params(axis="y", labelcolor="#d62728")
    ax2_r.set_ylim(0, float(np.max(retries)) * 1.32)

    handles1, labels1 = ax2.get_legend_handles_labels()
    handles2, labels2 = ax2_r.get_legend_handles_labels()
    ax2.legend(handles1 + handles2, labels1 + labels2, loc="upper center", ncol=2,
               fontsize=6.1, framealpha=0.95, columnspacing=0.6, handlelength=1.3)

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
    ax3.set_xlabel("Injected Control-Plane RTT")
    ax3.set_ylabel("Cycle Time (ms)", labelpad=2.0)
    ax3.set_title("(c) Sync vs. Async Thin-Edge Loops")
    ax3.set_ylim(0, float(np.max(sync_m + sync_ci)) * 1.28)
    ax3.grid(True, axis="y")
    ax3.legend(loc="upper left", fontsize=6.1, framealpha=0.95)

    # (d) Real Multi-Stream 30 kHz LFP Telemetry Uplink Scaling
    streams = np.array([r["streams"] for r in tel])
    raw_mbps = np.array([r["raw_mbps"] for r in tel])
    edge_mbps = np.array([r["edge_mbps"] for r in tel])

    ax4.plot(streams, raw_mbps, marker="s", markersize=4.2, linewidth=1.6, linestyle="--", color="#d62728",
             label="Raw LFP Cloud Offload")
    ax4.plot(streams, edge_mbps, marker="o", markersize=4.2, linewidth=1.7, color="#2ca02c",
             label="Edge-Filtered Biomarkers (99.97%)")
    ax4.axhline(10.0, color="0.35", linestyle=":", linewidth=1.3, label="10 Mbps Edge Uplink Ceiling")

    ax4.set_yscale("log")
    ax4.set_xticks(streams)
    ax4.set_ylim(2e-4, 220.0)
    ax4.set_xlabel("Concurrent 30 kHz 4-Ch LFP Streams")
    ax4.set_ylabel("Uplink (Mbps, log)", labelpad=2.0)
    ax4.set_title("(d) Multi-Stream LFP Uplink Scaling")
    ax4.grid(True, which="both", axis="y")
    ax4.grid(True, axis="x")
    ax4.legend(loc="center right", bbox_to_anchor=(0.98, 0.50), fontsize=6.2, framealpha=0.95)

    # (e) 4x4 (lambda, mu) Placement Sensitivity Heatmap
    lambdas = sorted(list({float(r["lambda"]) for r in ws}))
    mus = sorted(list({float(r["mu"]) for r in ws}))
    mat = np.zeros((len(lambdas), len(mus)), dtype=float)
    lookup = {(float(r["lambda"]), float(r["mu"])): r for r in ws}

    for i, lw in enumerate(lambdas):
        for j, mw in enumerate(mus):
            mat[i, j] = float(lookup[(lw, mw)]["mean_lat_ms"])

    im = ax5.imshow(mat, cmap="YlGnBu_r", aspect="auto", vmin=14.0, vmax=42.0)
    cax = ax5.inset_axes([1.03, 0.0, 0.045, 1.0])
    cbar = fig.colorbar(im, cax=cax)
    cbar.set_label("Latency (ms)", fontsize=8.0, labelpad=2.0)
    cbar.ax.tick_params(labelsize=7.5)

    ax5.set_xticks(np.arange(len(mus)))
    ax5.set_xticklabels([f"{m:g}" for m in mus])
    ax5.set_yticks(np.arange(len(lambdas)))
    ax5.set_yticklabels([f"{l:g}" for l in lambdas])
    ax5.set_xlabel(r"Bandwidth Bonus Weight ($\mu$)")
    ax5.set_ylabel(r"Latency Weight ($\lambda$)", labelpad=2.0)
    ax5.set_title(r"(e) Placement Sensitivity ($\lambda, \mu$)")

    for i, lw in enumerate(lambdas):
        for j, mw in enumerate(mus):
            val = mat[i, j]
            row = lookup[(lw, mw)]
            tier_txt = f"E{row['edge']}/F{row['fog']}"
            txt_color = "white" if val < 26.0 else "black"
            ax5.text(
                j, i, f"{val:.1f} ms\n({tier_txt})",
                ha="center", va="center", color=txt_color, fontsize=6.4, fontweight="bold"
            )
            if abs(lw - 0.5) < 1e-9 and abs(mw - 0.01) < 1e-9:
                rect = patches.Rectangle(
                    (j - 0.48, i - 0.48), 0.96, 0.96,
                    linewidth=2.0, edgecolor="#d62728", facecolor="none"
                )
                ax5.add_patch(rect)

    # (f) Live Northbound HTTP API End-to-End Latency (N=50)
    keys = ["get_health", "post_hotswap_invalid", "get_topology", "post_hotswap_valid"]
    labels = ["GET\n/health", "POST\n/hotswap\n(400)", "GET\n/topology", "POST\n/hotswap\n(200)"]
    means = np.array([http[k]["mean_ms"] for k in keys])
    ci95s = np.array([http[k]["ci95_ms"] for k in keys])
    p95s = np.array([http[k]["p95_ms"] for k in keys])

    x6 = np.arange(len(keys))
    w6 = 0.36
    ax6.bar(x6 - w6 / 2, means, width=w6, yerr=ci95s, capsize=2.2, color="#1f77b4", alpha=0.90, label="Mean +/- 95% CI")
    ax6.bar(x6 + w6 / 2, p95s, width=w6, color="#ff7f0e", alpha=0.88, label="p95 Latency")

    for i in range(len(keys)):
        ax6.annotate(f"{means[i]:.2f}", xy=(x6[i] - w6 / 2, means[i] + ci95s[i]),
                     xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=6.6)
        ax6.annotate(f"{p95s[i]:.2f}", xy=(x6[i] + w6 / 2, p95s[i]),
                     xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=6.6)

    ax6.set_xticks(x6)
    ax6.set_xticklabels(labels, fontsize=7.6)
    ax6.set_ylabel("HTTP Latency (ms)", labelpad=2.0)
    ax6.set_title("(f) Northbound HTTP API Latency (N=50)")
    ax6.set_ylim(0, float(np.max(p95s)) * 1.28)
    ax6.grid(True, axis="y")
    ax6.legend(loc="upper left", fontsize=6.6, framealpha=0.95)

    out_path = os.path.join(out_dir, "continuum_control_plane.pdf")
    plt.savefig(out_path, bbox_inches="tight", pad_inches=0.04)
    plt.close(fig)
    copy_to_paper(out_path, "continuum_control_plane.pdf")


def main():
    cont, res_data, script_dir = load_results()
    make_control_plane_figure(cont, res_data, script_dir)


if __name__ == "__main__":
    main()
