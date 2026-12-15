#!/usr/bin/env python3
"""
Generates section-aligned plots from live benchmark JSON artifacts:
  1. scripts/fair_provenance_auth.pdf (& _paper/fair_provenance_auth.pdf) for Section 4.7:
     Live FAIR Neo4j provenance append, RO-Crate export, and Bearer auth (N=50)
  2. scripts/fair_eo_usecase.pdf (& _paper/fair_eo_usecase.pdf) for Section 5.3-5.4:
     (a) EO Use Case 3 multi-policy carbon vs. hourly cost comparison (compiled Mojo)
     (b) Live 6-cycle Fork-Join EO trace across mid-run authenticated POST /policy switch
     (c) Use Case 4 multi-source DHG (H=(T,D)) tail-arity scaling, barrier unlock, and /hotswap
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
    "legend.fontsize": 6.9,
    "grid.alpha": 0.3,
    "grid.linestyle": "--",
})


def copy_to_paper(script_dir, filename):
    out_path = os.path.join(script_dir, filename)
    paper_dir = os.path.abspath(os.path.join(script_dir, "..", "_paper"))
    if os.path.isdir(paper_dir):
        dst = os.path.join(paper_dir, filename)
        shutil.copy2(out_path, dst)
        print(f"Copied {out_path} to {dst}")
    print(f"Saved {out_path}")


def plot_grouped_latency_bars(ax, ops, y_lim, ylabel, title, fmt_str="{:.1f}", bar_fontsize=6.4):
    labels = [item[0] for item in ops]
    means = [item[1]["mean_ms"] for item in ops]
    ci95 = [item[1]["ci95_ms"] for item in ops]
    p95 = [item[1]["p95_ms"] for item in ops]

    x = np.arange(len(labels))
    w = 0.37
    b1 = ax.bar(
        x - w / 2, means, width=w, yerr=ci95, capsize=2.4,
        color="#1f77b4", edgecolor="black", linewidth=0.7,
        label="Mean +/- 95% CI", error_kw={"elinewidth": 1.1}
    )
    b2 = ax.bar(
        x + w / 2, p95, width=w,
        color="#ff7f0e", edgecolor="black", linewidth=0.7, alpha=0.88,
        label="p95 Latency"
    )
    y_off = y_lim * 0.015
    for bar, err, val in zip(b1, ci95, means):
        ax.text(
            bar.get_x() + bar.get_width() / 2 - 0.03, val + err + y_off, fmt_str.format(val),
            ha="center", va="bottom", fontsize=bar_fontsize, fontweight="bold"
        )
    for bar, val in zip(b2, p95):
        ax.text(
            bar.get_x() + bar.get_width() / 2 + 0.04, val + y_off, fmt_str.format(val),
            ha="center", va="bottom", fontsize=bar_fontsize
        )
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=7.3)
    ax.set_ylabel(ylabel, labelpad=2.0)
    ax.set_title(title)
    ax.set_ylim(0, y_lim)
    ax.grid(axis="y", zorder=0)
    ax.set_axisbelow(True)
    ax.legend(loc="upper left", fontsize=6.9, framealpha=0.95)


def make_fair_provenance_figure(fair, script_dir):
    fig, ax = plt.subplots(figsize=(4.6, 2.18))
    http = fair["http_provenance_and_auth"]
    ops = [
        ("SHA-256\nAppend", fair["provenance_append_neo4j"]),
        ("GET\n/prov", http["get_provenance_rocrate"]),
        ("Policy\n401", http["post_policy_401"]),
        ("Swap\n401", http["post_hotswap_401"]),
        ("Policy\n200", http["post_policy_auth_200"]),
        ("Swap\n200", http["post_hotswap_auth_200"]),
    ]
    plot_grouped_latency_bars(
        ax, ops, y_lim=70.0,
        ylabel="Neo4j / HTTP Latency (ms)",
        title="Live FAIR Provenance & Bearer Auth (N=50)",
        fmt_str="{:.1f}", bar_fontsize=6.8
    )
    plt.tight_layout(pad=0.14)
    fig.savefig(os.path.join(script_dir, "fair_provenance_auth.pdf"), bbox_inches="tight", pad_inches=0.04, dpi=300)
    plt.close(fig)
    copy_to_paper(script_dir, "fair_provenance_auth.pdf")


def make_usecases_34_figure(eo, ms, script_dir):
    fig = plt.figure(figsize=(9.65, 2.95))
    # Explicit asymmetric column spacing: twin-axis corridor between (a)-(b) and wider corridor between (b)-(c)
    w_col = 0.226
    ax1 = fig.add_axes([0.058, 0.17, w_col, 0.73])
    ax2 = fig.add_axes([0.382, 0.17, w_col, 0.73])
    ax3 = fig.add_axes([0.728, 0.17, w_col, 0.73])

    # (a) Use Case 3 EO Multi-Policy Carbon & Hourly Cost (6 Services, 155 CPU)
    pol_order = [
        ("LATENCY_FIRST", "Latency\nFirst"),
        ("ENERGY_AWARE", "Energy\nAware"),
        ("CARBON_AWARE", "Carbon\nAware"),
        ("COST_AWARE", "Cost\nAware"),
        ("BALANCED_GREEN", "Balanced\nGreen"),
    ]
    mojo_pols = eo["mojo_policy_placement"]
    labels_a = [lbl for _, lbl in pol_order]
    carbons_a = [mojo_pols[k]["total_carbon_g_hr"] for k, _ in pol_order]
    costs_a = [mojo_pols[k]["total_cost_hr"] for k, _ in pol_order]

    x_a = np.arange(len(labels_a))
    w_a = 0.33
    c_bars = ax1.bar(
        x_a - w_a / 2 - 0.03, carbons_a, width=w_a,
        color="#2ca02c", edgecolor="black", linewidth=0.7,
        label="Carbon (gCO2e/h)"
    )
    ax1_r = ax1.twinx()
    k_bars = ax1_r.bar(
        x_a + w_a / 2 + 0.03, costs_a, width=w_a,
        color="#4c72b0", edgecolor="black", linewidth=0.7, alpha=0.88,
        label="Hourly Cost ($/h)"
    )
    for bar, val in zip(c_bars, carbons_a):
        ax1.text(
            bar.get_x() + bar.get_width() / 2 - 0.09, val + 8.0, f"{val:.1f}",
            ha="center", va="bottom", fontsize=5.9, fontweight="bold", color="#1b5e20",
            bbox={"boxstyle": "square,pad=0.05", "fc": "white", "ec": "none", "alpha": 0.75}
        )
    for bar, val in zip(k_bars, costs_a):
        ax1_r.text(
            bar.get_x() + bar.get_width() / 2 + 0.08, val + 0.35, f"${val:.2f}",
            ha="center", va="bottom", fontsize=5.9, color="#1f3b70"
        )
    ax1.set_xticks(x_a)
    ax1.set_xticklabels(labels_a, fontsize=7.3)
    ax1.set_ylabel("Carbon (gCO2e/h)", color="#1b5e20", labelpad=2.0)
    ax1_r.set_ylabel("Cost ($/h)", color="#1f3b70", labelpad=2.0)
    ax1.tick_params(axis="y", colors="#1b5e20")
    ax1_r.tick_params(axis="y", colors="#1f3b70")
    ax1.set_title("(a) EO Policy Carbon & Cost (6 Svc)")
    ax1.set_ylim(0, 465)
    ax1_r.set_ylim(0, 23.5)
    ax1.grid(axis="y", zorder=0)
    ax1.set_axisbelow(True)
    ax1.legend([c_bars, k_bars], ["Carbon (gCO2e/h)", "Hourly Cost ($/h)"], loc="upper left", fontsize=6.7, framealpha=0.95)

    # (b) Live 6-Cycle Fork-Join EO Trace Across Mid-Run POST /policy Switch
    cyc_list = eo["live_execution"]["cycle_latencies_ms"]
    cycles = [c["cycle"] for c in cyc_list]
    cyc_ms = [c["elapsed_ms"] for c in cyc_list]
    lat_carb = mojo_pols["LATENCY_FIRST"]["total_carbon_g_hr"]
    carb_carb = mojo_pols["CARBON_AWARE"]["total_carbon_g_hr"]

    ax2.axvspan(0.45, 3.5, color="#e8eef7", alpha=0.6)
    ax2.axvspan(3.5, 6.55, color="#e6f5ec", alpha=0.6)
    ax2.axvline(3.5, color="#d95f02", linestyle="--", linewidth=1.35)

    l1 = ax2.plot(
        cycles, cyc_ms, color="#4c72b0", marker="o", markersize=4.8, linewidth=1.7,
        label="Live Cycle Time (ms)"
    )
    ax2.set_ylim(0, 2950)
    ax2.set_xlim(0.45, 6.55)
    ax2.set_xticks(cycles)
    ax2.set_xlabel("Closed-Loop EO Cycle (36/36 Tx)")
    ax2.set_ylabel("EO Cycle Time (ms)", color="#2f4b7c", labelpad=2.0)
    ax2.tick_params(axis="y", colors="#2f4b7c")
    ax2.set_title("(b) Live EO Policy-Switch (18/18)")
    ax2.grid(True, zorder=0)

    ax2_r = ax2.twinx()
    step_x = [0.6, 1, 2, 3, 3.5, 3.5, 4, 5, 6, 6.4]
    step_y = [lat_carb] * 5 + [carb_carb] * 5
    l2 = ax2_r.plot(
        step_x, step_y, color="#1b9e77", linewidth=2.2,
        label="Grid Carbon (gCO2e/h)"
    )
    ax2_r.set_ylabel("Carbon Rate (gCO2e/h)", color="#1b9e77", labelpad=2.0)
    ax2_r.tick_params(axis="y", colors="#1b9e77")
    ax2_r.set_ylim(0, 350)

    ax2_r.text(2.0, 304, "LATENCY_FIRST\n(18/18 RO-Crate)", ha="center", va="center",
               fontsize=6.9, fontweight="bold", color="#2f4b7c")
    ax2_r.text(5.0, 304, "CARBON_AWARE\n(-89.6% CO2)", ha="center", va="center",
               fontsize=6.9, fontweight="bold", color="#1b5e20")
    ax2_r.text(3.62, 232, "POST /policy\n401->200", ha="left", va="center",
               fontsize=6.4, fontweight="bold", color="#d95f02",
               bbox={"boxstyle": "round,pad=0.2", "fc": "white", "ec": "#d95f02", "alpha": 0.92})

    lines = l1 + l2
    labels_b = [l.get_label() for l in lines]
    ax2_r.legend(lines, labels_b, loc="lower right", bbox_to_anchor=(0.985, 0.13), fontsize=6.4, framealpha=0.95)

    # (c) Use Case 4 Multi-Source DHG (H=(T,D)) Live Scaling & Operations
    arity_map = {row["tail_arity"]: row for row in ms["tail_arity_scaling"]}
    ops_c = [
        ("|T|=1\nAct.", arity_map[1]),
        ("|T|=2\nAct.", arity_map[2]),
        ("|T|=4\nAct.", arity_map[4]),
        ("|T|=8\nAct.", arity_map[8]),
        ("Barrier\nUnlock", ms["tail_barrier"]["final_tail_activation_ms"]),
        ("Swap\n200", ms["northbound_multisource_hotswap"]["authenticated_200"]),
    ]
    plot_grouped_latency_bars(
        ax3, ops_c, y_lim=21.5,
        ylabel="Neo4j / HTTP Latency (ms)",
        title="(c) Multi-Source DHG Latency (H=(T,D))",
        fmt_str="{:.1f}", bar_fontsize=6.2
    )
    ax3.set_xlabel("Hyperedge Operation / Tail Arity")

    fig.savefig(os.path.join(script_dir, "fair_eo_usecase.pdf"), bbox_inches="tight", pad_inches=0.04, dpi=300)
    plt.close(fig)
    copy_to_paper(script_dir, "fair_eo_usecase.pdf")


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(script_dir, "fair_results.json"), "r", encoding="utf-8") as f:
        fair = json.load(f)
    with open(os.path.join(script_dir, "usecase_eo_results.json"), "r", encoding="utf-8") as f:
        eo = json.load(f)
    with open(os.path.join(script_dir, "usecase_multisource_results.json"), "r", encoding="utf-8") as f:
        ms = json.load(f)

    make_fair_provenance_figure(fair, script_dir)
    make_usecases_34_figure(eo, ms, script_dir)


if __name__ == "__main__":
    main()
