#!/usr/bin/env python3
"""
Generates Fig. 9 (scripts/fair_eo_usecase.pdf & _paper/fair_eo_usecase.pdf)
from scripts/fair_results.json and scripts/usecase_eo_results.json:
  (a) Live FAIR Neo4j provenance append, RO-Crate export, and Bearer auth (N=50)
  (b) EO Use Case 3 multi-policy carbon vs. hourly cost comparison (compiled Mojo)
  (c) Live 6-cycle Fork-Join EO trace across mid-run authenticated POST /policy switch
"""

import json
import os
import shutil
import matplotlib.pyplot as plt
import numpy as np

plt.rcParams.update({
    "font.family": "serif",
    "font.size": 9.5,
    "axes.labelsize": 9.4,
    "axes.titlesize": 9.8,
    "xtick.labelsize": 7.9,
    "ytick.labelsize": 8.2,
    "legend.fontsize": 7.1,
    "grid.alpha": 0.3,
    "grid.linestyle": "--",
})


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(script_dir, "fair_results.json"), "r", encoding="utf-8") as f:
        fair = json.load(f)
    with open(os.path.join(script_dir, "usecase_eo_results.json"), "r", encoding="utf-8") as f:
        eo = json.load(f)

    fig = plt.figure(figsize=(9.55, 2.95))
    # Explicit asymmetric column spacing: tight left gap (0.066) vs. twin-axis middle gap (0.098)
    w_col = 0.2363
    ax1 = fig.add_axes([0.0620, 0.17, w_col, 0.73])
    ax2 = fig.add_axes([0.3643, 0.17, w_col, 0.73])
    ax3 = fig.add_axes([0.6986, 0.17, w_col, 0.73])

    # (a) FAIR Provenance & Bearer-Token Auth Latencies (N=50)
    http = fair["http_provenance_and_auth"]
    ops_a = [
        ("SHA-256\nAppend", fair["provenance_append_neo4j"]),
        ("GET\n/prov", http["get_provenance_rocrate"]),
        ("Policy\n401", http["post_policy_401"]),
        ("Swap\n401", http["post_hotswap_401"]),
        ("Policy\n200", http["post_policy_auth_200"]),
        ("Swap\n200", http["post_hotswap_auth_200"]),
    ]
    labels_a = [item[0] for item in ops_a]
    means_a = [item[1]["mean_ms"] for item in ops_a]
    ci95_a = [item[1]["ci95_ms"] for item in ops_a]
    p95_a = [item[1]["p95_ms"] for item in ops_a]

    x_a = np.arange(len(labels_a))
    w_a = 0.37
    b1 = ax1.bar(
        x_a - w_a / 2, means_a, width=w_a, yerr=ci95_a, capsize=2.5,
        color="#1f77b4", edgecolor="black", linewidth=0.7,
        label="Mean +/- 95% CI", error_kw={"elinewidth": 1.1}
    )
    b2 = ax1.bar(
        x_a + w_a / 2, p95_a, width=w_a,
        color="#ff7f0e", edgecolor="black", linewidth=0.7, alpha=0.88,
        label="p95 Latency"
    )
    for bar, err, val in zip(b1, ci95_a, means_a):
        fmt = f"{val:.1f}"
        ax1.text(
            bar.get_x() + bar.get_width() / 2 - 0.03, val + err + 1.0, fmt,
            ha="center", va="bottom", fontsize=6.4, fontweight="bold"
        )
    for bar, val in zip(b2, p95_a):
        fmt = f"{val:.1f}"
        ax1.text(
            bar.get_x() + bar.get_width() / 2 + 0.04, val + 1.0, fmt,
            ha="center", va="bottom", fontsize=6.4
        )
    ax1.set_xticks(x_a)
    ax1.set_xticklabels(labels_a, fontsize=7.3)
    ax1.set_ylabel("Neo4j / HTTP Latency (ms)", labelpad=2.0)
    ax1.set_title("(a) FAIR Provenance & Auth (N=50)")
    ax1.set_ylim(0, 72)
    ax1.grid(axis="y", zorder=0)
    ax1.set_axisbelow(True)
    ax1.legend(loc="upper left", fontsize=7.2, framealpha=0.95)

    # (b) Use Case 3 EO Multi-Policy Carbon & Hourly Cost (6 Services, 155 CPU)
    pol_order = [
        ("LATENCY_FIRST", "Latency\nFirst"),
        ("ENERGY_AWARE", "Energy\nAware"),
        ("CARBON_AWARE", "Carbon\nAware"),
        ("COST_AWARE", "Cost\nAware"),
        ("BALANCED_GREEN", "Balanced\nGreen"),
    ]
    mojo_pols = eo["mojo_policy_placement"]
    labels_b = [lbl for _, lbl in pol_order]
    carbons_b = [mojo_pols[k]["total_carbon_g_hr"] for k, _ in pol_order]
    costs_b = [mojo_pols[k]["total_cost_hr"] for k, _ in pol_order]

    x_b = np.arange(len(labels_b))
    w_b = 0.33
    c_bars = ax2.bar(
        x_b - w_b / 2 - 0.03, carbons_b, width=w_b,
        color="#2ca02c", edgecolor="black", linewidth=0.7,
        label="Carbon (gCO2e/h)"
    )
    ax2_r = ax2.twinx()
    k_bars = ax2_r.bar(
        x_b + w_b / 2 + 0.03, costs_b, width=w_b,
        color="#4c72b0", edgecolor="black", linewidth=0.7, alpha=0.88,
        label="Hourly Cost ($/h)"
    )
    for bar, val in zip(c_bars, carbons_b):
        ax2.text(
            bar.get_x() + bar.get_width() / 2 - 0.09, val + 8.0, f"{val:.1f}",
            ha="center", va="bottom", fontsize=5.9, fontweight="bold", color="#1b5e20",
            bbox={"boxstyle": "square,pad=0.05", "fc": "white", "ec": "none", "alpha": 0.75}
        )
    for bar, val in zip(k_bars, costs_b):
        ax2_r.text(
            bar.get_x() + bar.get_width() / 2 + 0.08, val + 0.35, f"${val:.2f}",
            ha="center", va="bottom", fontsize=5.9, color="#1f3b70"
        )
    ax2.set_xticks(x_b)
    ax2.set_xticklabels(labels_b, fontsize=7.3)
    ax2.set_ylabel("Carbon (gCO2e/h)", color="#1b5e20", labelpad=2.0)
    ax2_r.set_ylabel("Cost ($/h)", color="#1f3b70", labelpad=2.0)
    ax2.tick_params(axis="y", colors="#1b5e20")
    ax2_r.tick_params(axis="y", colors="#1f3b70")
    ax2.set_title("(b) EO Policy Carbon & Cost (6 Svc)")
    ax2.set_ylim(0, 465)
    ax2_r.set_ylim(0, 23.5)
    ax2.grid(axis="y", zorder=0)
    ax2.set_axisbelow(True)
    ax2.legend([c_bars, k_bars], ["Carbon (gCO2e/h)", "Hourly Cost ($/h)"], loc="upper left", fontsize=6.9, framealpha=0.95)

    # (c) Live 6-Cycle Fork-Join EO Trace Across Mid-Run POST /policy Switch
    cyc_list = eo["live_execution"]["cycle_latencies_ms"]
    cycles = [c["cycle"] for c in cyc_list]
    cyc_ms = [c["elapsed_ms"] for c in cyc_list]
    lat_carb = mojo_pols["LATENCY_FIRST"]["total_carbon_g_hr"]
    carb_carb = mojo_pols["CARBON_AWARE"]["total_carbon_g_hr"]

    ax3.axvspan(0.45, 3.5, color="#e8eef7", alpha=0.6)
    ax3.axvspan(3.5, 6.55, color="#e6f5ec", alpha=0.6)
    ax3.axvline(3.5, color="#d95f02", linestyle="--", linewidth=1.35)

    l1 = ax3.plot(
        cycles, cyc_ms, color="#4c72b0", marker="o", markersize=4.8, linewidth=1.7,
        label="Live Cycle Time (ms)"
    )
    ax3.set_ylim(0, 2950)
    ax3.set_xlim(0.45, 6.55)
    ax3.set_xticks(cycles)
    ax3.set_xlabel("Closed-Loop EO Cycle (36/36 Tx)")
    ax3.set_ylabel("EO Cycle Time (ms)", color="#2f4b7c", labelpad=2.0)
    ax3.tick_params(axis="y", colors="#2f4b7c")
    ax3.set_title("(c) Live EO Policy-Switch (18/18)")
    ax3.grid(True, zorder=0)

    ax3_r = ax3.twinx()
    step_x = [0.6, 1, 2, 3, 3.5, 3.5, 4, 5, 6, 6.4]
    step_y = [lat_carb] * 5 + [carb_carb] * 5
    l2 = ax3_r.plot(
        step_x, step_y, color="#1b9e77", linewidth=2.2,
        label="Grid Carbon (gCO2e/h)"
    )
    ax3_r.set_ylabel("Carbon Rate (gCO2e/h)", color="#1b9e77", labelpad=2.0)
    ax3_r.tick_params(axis="y", colors="#1b9e77")
    ax3_r.set_ylim(0, 350)

    ax3_r.text(2.0, 304, "LATENCY_FIRST\n(18/18 RO-Crate)", ha="center", va="center",
               fontsize=7.0, fontweight="bold", color="#2f4b7c")
    ax3_r.text(5.0, 304, "CARBON_AWARE\n(-89.6% CO2)", ha="center", va="center",
               fontsize=7.0, fontweight="bold", color="#1b5e20")
    ax3_r.text(3.62, 232, "POST /policy\n401->200", ha="left", va="center",
               fontsize=6.5, fontweight="bold", color="#d95f02",
               bbox={"boxstyle": "round,pad=0.2", "fc": "white", "ec": "#d95f02", "alpha": 0.92})

    lines = l1 + l2
    labels = [l.get_label() for l in lines]
    ax3_r.legend(lines, labels, loc="lower right", bbox_to_anchor=(0.985, 0.13), fontsize=6.5, framealpha=0.95)

    out_path = os.path.join(script_dir, "fair_eo_usecase.pdf")
    fig.savefig(out_path, bbox_inches="tight", pad_inches=0.04, dpi=300)
    paper_dir = os.path.abspath(os.path.join(script_dir, "..", "_paper"))
    if os.path.isdir(paper_dir):
        shutil.copy2(out_path, os.path.join(paper_dir, "fair_eo_usecase.pdf"))
        print(f"Copied {out_path} to {os.path.join(paper_dir, 'fair_eo_usecase.pdf')}")
    print(f"Saved {out_path}")


if __name__ == "__main__":
    main()
