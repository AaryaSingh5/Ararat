#!/usr/bin/env python3
"""
Generates Fig. 6 (scripts/energy_cost_policies.pdf & _paper/energy_cost_policies.pdf)
from scripts/policy_results.json:
  (a) 3-tier Compute Continuum multi-objective policy comparison (16 tasks: cluster power + active hosts + cost)
  (b) 12-city EuropeanCoreTopology carbon emissions across policies (EEA 2023 grid intensities)
  (c) Multi-objective (eta_w, kappa_w) Pareto frontier (cluster power vs hourly cost)
"""

import json
import os
import shutil
import matplotlib.pyplot as plt
import numpy as np

plt.rcParams.update({
    "font.family": "serif",
    "font.size": 8.5,
    "axes.labelsize": 8.5,
    "axes.titlesize": 9.2,
    "xtick.labelsize": 7.5,
    "ytick.labelsize": 7.5,
    "legend.fontsize": 7,
    "grid.alpha": 0.3,
    "grid.linestyle": "--",
})

SHORT_NAMES = {
    "CoarseGrained": "Greedy\nCPU",
    "LATENCY_FIRST": "Latency\nFirst",
    "ENERGY_AWARE": "Energy\nAware",
    "CARBON_AWARE": "Carbon\nAware",
    "COST_AWARE": "Cost\nAware",
    "BALANCED_GREEN": "Balanced\nGreen",
}


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    res_path = os.path.join(script_dir, "policy_results.json")
    with open(res_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    s16 = data["continuum_policy_comparison"]["services_16"]
    eu = data["european_carbon"]
    pareto = data["pareto_sweep"]

    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(12.6, 3.45))

    # --- Panel (a): 3-Tier Compute Continuum (16 Tasks) ---
    labels_a = [SHORT_NAMES[r["policy"]] for r in s16]
    powers_a = [r["total_power_w"] for r in s16]
    costs_a = [r["total_cost_hr"] for r in s16]
    hosts_a = [r["active_hosts"] for r in s16]
    colors_a = ["#7f7f7f", "#1f77b4", "#2ca02c", "#17becf", "#ff7f0e", "#9467bd"]

    x_a = np.arange(len(s16))
    bars_a = ax1.bar(x_a, powers_a, width=0.58, color=colors_a, alpha=0.90)
    ax1.set_xticks(x_a)
    ax1.set_xticklabels(labels_a, fontsize=7.0)
    ax1.set_ylabel("Total Cluster Power (W)")
    ax1.set_title("(a) 3-Tier Continuum Consolidation (16 Tasks)")
    ax1.set_ylim(0, max(powers_a) * 1.28)
    ax1.grid(True, axis="y")

    for i, b in enumerate(bars_a):
        ax1.annotate(
            f"{powers_a[i]:.0f}W\n{hosts_a[i]}/12h\n${costs_a[i]:.1f}/h",
            xy=(b.get_x() + b.get_width() / 2.0, b.get_height()),
            xytext=(0, 3),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=6.4,
        )

    # --- Panel (b): EuropeanCoreTopology Carbon Emissions (20 Tasks) ---
    labels_b = [SHORT_NAMES[r["policy"]] for r in eu]
    co2_b = [r["total_carbon_g_hr"] for r in eu]
    int_b = [r["mean_grid_carbon_g_kwh"] for r in eu]
    cities_b = [r["active_cities"] for r in eu]
    colors_b = ["#1f77b4", "#2ca02c", "#17becf", "#ff7f0e", "#9467bd"]

    x_b = np.arange(len(eu))
    bars_b = ax2.bar(x_b, co2_b, width=0.56, color=colors_b, alpha=0.90)
    ax2.set_xticks(x_b)
    ax2.set_xticklabels(labels_b, fontsize=7.2)
    ax2.set_ylabel(r"Emission Rate ($\mathrm{gCO_2e/h}$)")
    ax2.set_title("(b) European Backbone Carbon (20 Tasks)")
    ax2.set_ylim(0, max(co2_b) * 1.28)
    ax2.grid(True, axis="y")

    for i, b in enumerate(bars_b):
        ax2.annotate(
            f"{co2_b[i]:.1f}g/h\n{int_b[i]:.0f}g/kWh\n({cities_b[i]} PoPs)",
            xy=(b.get_x() + b.get_width() / 2.0, b.get_height()),
            xytext=(0, 3),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=6.4,
        )

    # --- Panel (c): Pareto Tradeoff (Power vs Hourly Cost across (eta_w, kappa_w)) ---
    p_costs = np.array([r["total_cost_hr"] for r in pareto])
    p_powers = np.array([r["total_power_w"] for r in pareto])
    p_hosts = np.array([r["active_hosts"] for r in pareto])

    # Identify Pareto-optimal points minimizing (total_cost_hr, total_power_w)
    pts = sorted(set(zip(p_costs, p_powers)))
    frontier = []
    best_y = float("inf")
    for cx, py in pts:
        if py < best_y - 1e-6:
            frontier.append((cx, py))
            best_y = py

    sc = ax3.scatter(
        p_costs, p_powers, c=p_hosts, cmap="viridis_r", s=45, alpha=0.72,
        edgecolors="black", linewidths=0.4, label=r"$(\eta, \kappa)$ grid"
    )
    if len(frontier) >= 2:
        fx, fy = zip(*frontier)
        ax3.plot(fx, fy, color="#d62728", linestyle="--", linewidth=1.6, label="Pareto frontier")

    # Highlight key named presets from s16 (except CoarseGrained which is off-scale in cost/power if far away)
    markers = {
        "LATENCY_FIRST": ("Latency-First", "#1f77b4", "s", (6, -12)),
        "ENERGY_AWARE": ("Energy-Aware", "#2ca02c", "^", (8, -4)),
        "COST_AWARE": ("Cost-Aware", "#ff7f0e", "D", (8, 5)),
        "BALANCED_GREEN": ("Balanced-Green", "#9467bd", "*", (-12, -16)),
    }
    for row in s16:
        pol = row["policy"]
        if pol in markers:
            lbl, col, mk, offset = markers[pol]
            ax3.scatter(
                [row["total_cost_hr"]], [row["total_power_w"]],
                color=col, marker=mk, s=95 if mk == "*" else 65,
                edgecolors="black", linewidths=0.7, zorder=5,
            )
            ax3.annotate(
                lbl,
                xy=(row["total_cost_hr"], row["total_power_w"]),
                xytext=offset,
                textcoords="offset points",
                fontsize=6.8,
                fontweight="bold",
                color=col,
            )

    cbar = fig.colorbar(sc, ax=ax3, fraction=0.046, pad=0.03)
    cbar.set_label("Active Hosts", fontsize=7.5)
    cbar.ax.tick_params(labelsize=7.0)

    ax3.set_xlabel("Total Hourly Cost (Cost Units/h)")
    ax3.set_ylabel("Total Cluster Power (W)")
    ax3.set_title(r"(c) Cost-Power Frontier ($\eta, \kappa$ Sweep)")
    x_pad = max(0.8, (float(np.max(p_costs)) - float(np.min(p_costs))) * 0.25)
    y_pad = max(25.0, (float(np.max(p_powers)) - float(np.min(p_powers))) * 0.22)
    ax3.set_xlim(float(np.min(p_costs)) - x_pad * 0.6, float(np.max(p_costs)) + x_pad)
    ax3.set_ylim(float(np.min(p_powers)) - y_pad * 0.7, float(np.max(p_powers)) + y_pad)
    ax3.grid(True)
    ax3.legend(loc="upper right", fontsize=6.8, framealpha=0.95)

    plt.tight_layout()
    out_path = os.path.join(script_dir, "energy_cost_policies.pdf")
    plt.savefig(out_path, bbox_inches="tight")
    plt.close(fig)

    repo_root = os.path.dirname(script_dir)
    paper_dir = os.path.join(repo_root, "_paper")
    if os.path.isdir(paper_dir):
        dst = os.path.join(paper_dir, "energy_cost_policies.pdf")
        shutil.copyfile(out_path, dst)
        print(f"Copied {out_path} to {dst}")


if __name__ == "__main__":
    main()
