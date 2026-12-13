#!/usr/bin/env python3
"""
Generates Fig. 5 (scripts/placement_sensitivity.pdf & _paper/placement_sensitivity.pdf)
from scripts/resilience_results.json:
  (a) 4x4 heatmap of mean link latency (ms) across (lambda, mu) weights
  (b) Live Northbound HTTP API end-to-end latencies (Mean +/- 95% CI and p95, N=50)
"""

import json
import os
import shutil
import matplotlib.pyplot as plt
import matplotlib.patches as patches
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


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    res_path = os.path.join(script_dir, "resilience_results.json")
    with open(res_path, "r") as f:
        data = json.load(f)

    ws = data["weight_sensitivity"]
    http = data["northbound_http_api"]

    lambdas = sorted(list({float(r["lambda"]) for r in ws}))
    mus = sorted(list({float(r["mu"]) for r in ws}))
    mat = np.zeros((len(lambdas), len(mus)), dtype=float)
    lookup = {(float(r["lambda"]), float(r["mu"])): r for r in ws}

    for i, lw in enumerate(lambdas):
        for j, mw in enumerate(mus):
            mat[i, j] = float(lookup[(lw, mw)]["mean_lat_ms"])

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(8.2, 2.9))

    # (a) 4x4 (lambda, mu) Placement Sensitivity Heatmap
    im = ax1.imshow(mat, cmap="YlGnBu_r", aspect="auto", vmin=14.0, vmax=42.0)
    cbar = fig.colorbar(im, ax=ax1, fraction=0.046, pad=0.04)
    cbar.set_label("Mean Link Latency (ms)", fontsize=8)
    cbar.ax.tick_params(labelsize=7.5)

    ax1.set_xticks(np.arange(len(mus)))
    ax1.set_xticklabels([f"{m:g}" for m in mus])
    ax1.set_yticks(np.arange(len(lambdas)))
    ax1.set_yticklabels([f"{l:g}" for l in lambdas])
    ax1.set_xlabel(r"Bandwidth Bonus Weight ($\mu$)")
    ax1.set_ylabel(r"Latency Penalty Weight ($\lambda$)")
    ax1.set_title(r"(a) Placement Sensitivity ($\lambda, \mu$)")

    for i, lw in enumerate(lambdas):
        for j, mw in enumerate(mus):
            val = mat[i, j]
            row = lookup[(lw, mw)]
            tier_txt = f"E{row['edge']}/F{row['fog']}"
            txt_color = "white" if val < 26.0 else "black"
            ax1.text(
                j, i, f"{val:.1f} ms\n({tier_txt})",
                ha="center", va="center", color=txt_color, fontsize=6.6, fontweight="bold"
            )
            if abs(lw - 0.5) < 1e-9 and abs(mw - 0.01) < 1e-9:
                rect = patches.Rectangle(
                    (j - 0.48, i - 0.48), 0.96, 0.96,
                    linewidth=2.0, edgecolor="#d62728", facecolor="none"
                )
                ax1.add_patch(rect)

    # (b) Live Northbound HTTP API End-to-End Latency (N=50)
    keys = ["get_health", "post_hotswap_invalid", "get_topology", "post_hotswap_valid"]
    labels = ["GET\n/health", "POST /hotswap\n(400 Invalid)", "GET\n/topology", "POST /hotswap\n(200 Valid)"]
    means = np.array([http[k]["mean_ms"] for k in keys])
    ci95s = np.array([http[k]["ci95_ms"] for k in keys])
    p95s = np.array([http[k]["p95_ms"] for k in keys])

    x = np.arange(len(keys))
    w = 0.36
    bars1 = ax2.bar(x - w / 2, means, width=w, yerr=ci95s, capsize=2.5, color="#1f77b4", alpha=0.90, label="Mean +/- 95% CI")
    bars2 = ax2.bar(x + w / 2, p95s, width=w, color="#ff7f0e", alpha=0.88, label="p95 Latency")

    for i in range(len(keys)):
        ax2.annotate(f"{means[i]:.2f}", xy=(x[i] - w / 2, means[i] + ci95s[i]),
                     xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=6.5)
        ax2.annotate(f"{p95s[i]:.2f}", xy=(x[i] + w / 2, p95s[i]),
                     xytext=(0, 3), textcoords="offset points", ha="center", va="bottom", fontsize=6.5)

    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, fontsize=7.5)
    ax2.set_ylabel("End-to-End HTTP Latency (ms)")
    ax2.set_title("(b) Live Northbound HTTP API Latency (N=50)")
    ax2.set_ylim(0, float(np.max(p95s)) * 1.28)
    ax2.grid(True, axis="y")
    ax2.legend(loc="upper left", fontsize=7, framealpha=0.95)

    plt.tight_layout()
    out_path = os.path.join(script_dir, "placement_sensitivity.pdf")
    plt.savefig(out_path, bbox_inches="tight")
    plt.close(fig)

    repo_root = os.path.dirname(script_dir)
    paper_dir = os.path.join(repo_root, "_paper")
    if os.path.isdir(paper_dir):
        dst = os.path.join(paper_dir, "placement_sensitivity.pdf")
        shutil.copyfile(out_path, dst)
        print(f"Copied {out_path} to {dst}")


if __name__ == "__main__":
    main()
