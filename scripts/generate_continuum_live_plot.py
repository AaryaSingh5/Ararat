#!/usr/bin/env python3
"""
Generates Fig. 8 (scripts/continuum_live_testbed.pdf & _paper/continuum_live_testbed.pdf)
from scripts/continuum_live_results.json:
  (a) Live Neo4j physical-graph placement round-trip & 4-service tier failover latencies
  (b) Live cgroup-capped Docker container execution latency across Edge, Fog, and Cloud specs
  (c) Continuous 12-cycle Edge -> Fog -> Cloud tier outage failover timeline
"""

import json
import os
import shutil
import matplotlib.pyplot as plt
import numpy as np

plt.rcParams.update({
    "font.family": "serif",
    "font.size": 9.5,
    "axes.labelsize": 9.5,
    "axes.titlesize": 10.0,
    "xtick.labelsize": 8.0,
    "ytick.labelsize": 8.2,
    "legend.fontsize": 7.6,
    "grid.alpha": 0.3,
    "grid.linestyle": "--",
})


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(script_dir, "continuum_live_results.json"), "r") as f:
        data = json.load(f)

    rt = data["graph_native_roundtrip"]
    fo = data["tier_outage_failover"]
    cg = data["docker_cgroup_tiers"]

    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(10.5, 2.55))

    # (a) Graph-Native Placement Round-Trip & Tier Outage Failover
    labels_a = [
        "Graph\nRead",
        "Graph\nCommit",
        "Full\nRound-Trip",
        "Edge->\nFog\n(4 Svc)",
        "Fog->\nCloud\n(4 Svc)",
    ]
    means_a = [
        rt["read_ms"]["mean_ms"],
        rt["commit_ms"]["mean_ms"],
        rt["total_roundtrip_ms"]["mean_ms"],
        fo["edge_to_fog_failover_ms"]["mean_ms"],
        fo["fog_to_cloud_failover_ms"]["mean_ms"],
    ]
    ci95_a = [
        rt["read_ms"]["ci95_ms"],
        rt["commit_ms"]["ci95_ms"],
        rt["total_roundtrip_ms"]["ci95_ms"],
        fo["edge_to_fog_failover_ms"]["ci95_ms"],
        fo["fog_to_cloud_failover_ms"]["ci95_ms"],
    ]
    colors_a = ["#4c72b0", "#55a868", "#1f77b4", "#dd8452", "#c44e52"]
    xa = np.arange(len(labels_a))
    ax1.bar(xa, means_a, width=0.58, yerr=ci95_a, capsize=3, color=colors_a, edgecolor="black", linewidth=0.5)
    for i, (m, c) in enumerate(zip(means_a, ci95_a)):
        ax1.annotate(
            f"{m:.1f}",
            xy=(xa[i], m + c),
            xytext=(0, 3),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=7.6,
            fontweight="bold",
        )
    ax1.set_xticks(xa)
    ax1.set_xticklabels(labels_a, fontsize=7.3)
    ax1.set_ylabel("Control-Plane Latency (ms)", labelpad=2.0)
    ax1.set_title("(a) Live Graph Read, Commit, & Failover")
    ax1.set_ylim(0, max(m + c for m, c in zip(means_a, ci95_a)) * 1.26)
    ax1.grid(True, axis="y")

    # (b) Live Cgroup-Capped Docker Execution Across Continuum Tiers
    tiers_b = ["EDGE", "FOG", "CLOUD"]
    labels_b = ["Edge\n(0.5 vCPU,\n256 MB)", "Fog\n(1.0 vCPU,\n512 MB)", "Cloud\n(2.0 vCPU,\n1024 MB)"]
    means_b = [cg[t]["mean_ms"] for t in tiers_b]
    ci95_b = [cg[t]["ci95_ms"] for t in tiers_b]
    p95_b = [cg[t]["p95_ms"] for t in tiers_b]
    xb = np.arange(len(tiers_b))
    w = 0.35
    ax2.bar(xb - w / 2, means_b, width=w, yerr=ci95_b, capsize=3, color="#2b8cbe", edgecolor="black", linewidth=0.5, label="Mean +/- 95% CI")
    ax2.bar(xb + w / 2, p95_b, width=w, color="#fdae6b", edgecolor="black", linewidth=0.5, label="p95 Latency")
    for i in range(len(tiers_b)):
        ax2.annotate(f"{means_b[i]:.0f}", xy=(xb[i] - w / 2, means_b[i] + ci95_b[i]),
                     xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=7.5)
        ax2.annotate(f"{p95_b[i]:.0f}", xy=(xb[i] + w / 2, p95_b[i]),
                     xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=7.5)
    ax2.set_xticks(xb)
    ax2.set_xticklabels(labels_b, fontsize=7.8)
    ax2.set_ylabel("Container Exec. Time (ms)", labelpad=2.0)
    ax2.set_title("(b) Cgroup-Capped Container Execution")
    ax2.set_ylim(0, max(p95_b) * 1.26)
    ax2.grid(True, axis="y")
    ax2.legend(loc="upper right", fontsize=7.4, framealpha=0.95)

    # (c) 12-Cycle Edge -> Fog -> Cloud Failover Timeline
    tl = fo["timeline"]
    cycles = [r["cycle"] for r in tl]
    lats = [r["mean_mapped_link_lat_ms"] for r in tl]
    execs = [r["cycle_exec_ms"] for r in tl]

    ax3_r = ax3.twinx()
    l1 = ax3.step(cycles, lats, where="mid", color="#1b9e77", linewidth=2.3, label="Active Link Lat. (ms)")
    l2 = ax3_r.plot(cycles, execs, marker="o", markersize=4.4, color="#7570b3", linewidth=1.6, linestyle="-.", label="Cycle Time (ms)")

    ax3.axvline(4.5, color="#d95f02", linestyle="--", linewidth=1.3)
    ax3.axvline(8.5, color="#d62728", linestyle="--", linewidth=1.3)
    ax3.text(2.5, 58.0, "Edge", ha="center", fontsize=8.2, fontweight="bold", color="#1b9e77")
    ax3.text(6.5, 58.0, "Fog", ha="center", fontsize=8.2, fontweight="bold", color="#d95f02")
    ax3.text(10.5, 58.0, "Cloud", ha="center", fontsize=8.2, fontweight="bold", color="#d62728")

    ax3.set_xticks(cycles)
    ax3.set_xlabel("Closed-Loop Workflow Cycle")
    ax3.set_ylabel("Mapped Link Latency (ms)", color="#1b9e77")
    ax3_r.set_ylabel("Cycle Orchestration Time (ms)", color="#7570b3")
    ax3.set_ylim(0, 68)
    ax3_r.set_ylim(0, max(execs) * 1.18)
    ax3.set_title("(c) Live Tier Failover Timeline (48/48 Tx)")
    ax3.grid(True, axis="x")

    lines = l1 + l2
    labels = [l.get_label() for l in lines]
    ax3.legend(
        lines,
        labels,
        loc="center",
        bbox_to_anchor=(0.50, 0.58),
        fontsize=5.5,
        handlelength=1.2,
        borderpad=0.25,
        framealpha=0.95,
    )

    plt.tight_layout(pad=0.18, w_pad=0.65)
    out_path = os.path.join(script_dir, "continuum_live_testbed.pdf")
    plt.savefig(out_path, bbox_inches="tight")
    plt.close(fig)

    repo_root = os.path.dirname(script_dir)
    paper_dir = os.path.join(repo_root, "_paper")
    if os.path.isdir(paper_dir):
        dst = os.path.join(paper_dir, "continuum_live_testbed.pdf")
        shutil.copyfile(out_path, dst)
        print(f"Copied {out_path} to {dst}")


if __name__ == "__main__":
    main()
