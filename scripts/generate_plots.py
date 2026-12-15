import csv
import json
import os
import shutil
import matplotlib.pyplot as plt
import numpy as np

plt.rcParams.update({
    'font.family': 'serif',
    'font.size': 9.5,
    'axes.labelsize': 9.4,
    'axes.titlesize': 9.8,
    'xtick.labelsize': 8.2,
    'ytick.labelsize': 8.2,
    'legend.fontsize': 6.7,
    'grid.alpha': 0.3,
    'grid.linestyle': '--',
})


def calculate_qoe(bitrates, stalls, alpha=1.0, beta=1.0, gamma=4.3):
    qoe_scores = []
    prev_r = 0.0
    for r, t in zip(bitrates, stalls):
        safe_r = r if r > 0 else 1.0
        val = alpha * np.log(safe_r)
        if prev_r > 0:
            safe_prev_r = prev_r if prev_r > 0 else 1.0
            val -= beta * np.abs(np.log(safe_r) - np.log(safe_prev_r))
        val -= gamma * t
        qoe_scores.append(val)
        prev_r = safe_r
    return qoe_scores


def locate_file(filename):
    search_paths = [
        os.path.join('scripts', filename),
        filename,
        os.path.join('..', 'scripts', filename),
        os.path.join('..', '..', 'scripts', filename),
    ]
    for path in search_paths:
        if os.path.exists(path):
            return path
    raise FileNotFoundError(f"Could not find scripts/{filename} in search paths.")


def save_and_copy(fig, plot_dir, filename):
    plot_path = os.path.join(plot_dir, filename)
    fig.savefig(plot_path, bbox_inches='tight', pad_inches=0.04)
    plt.close(fig)
    if os.path.exists('_paper'):
        paper_path = os.path.join('_paper', filename)
        shutil.copyfile(plot_path, paper_path)
        print(f"Copied {plot_path} to {paper_path}")
    print(f"Successfully generated {plot_path}")


def main():
    csv_path = locate_file('evaluation_metrics.csv')
    cont_path = locate_file('continuum_results.json')

    segments = []
    ararat_qoe, ararat_ci = [], []
    centralized_qoe, centralized_ci = [], []
    core_cost, edge_cost = 15.0, 8.0
    price_ratios, sensitivity_savings = [], []
    daemons = []
    ararat_lat_ms, ararat_lat_ci = [], []
    ararat_fifo_ms, ararat_fifo_ci = [], []
    pg_replay_lat_ms, pg_replay_ci = [], []
    pg_poll_lat_ms, pg_poll_ci = [], []
    pg_skip_lat_ms, pg_skip_ci = [], []

    with open(csv_path, 'r') as f:
        reader = csv.DictReader(f)
        for row in reader:
            segments.append(int(row['segment']))
            ararat_qoe.append(float(row['ararat_qoe_mean']))
            ararat_ci.append(float(row['ararat_qoe_ci']))
            centralized_qoe.append(float(row['centralized_qoe_mean']))
            centralized_ci.append(float(row['centralized_ci']) if 'centralized_ci' in row else float(row['centralized_qoe_ci']))
            core_cost = float(row['core_cost'])
            edge_cost = float(row['edge_cost'])
            price_ratios.append(float(row['price_ratio']))
            sensitivity_savings.append(float(row['sensitivity_saving']))
            daemons.append(int(row['daemons']))
            ararat_lat_ms.append(float(row['ararat_lat_ms']))
            ararat_lat_ci.append(float(row.get('ararat_lat_ci', 0.0)))
            if 'ararat_fifo_lat_ms' in row and row['ararat_fifo_lat_ms']:
                ararat_fifo_ms.append(float(row['ararat_fifo_lat_ms']))
                ararat_fifo_ci.append(float(row.get('ararat_fifo_ci', 0.0)))
            pg_replay_lat_ms.append(float(row.get('pg_replay_lat_ms', row.get('temporal_lat_ms', 0.0))))
            pg_replay_ci.append(float(row.get('pg_replay_ci', 0.0)))
            pg_poll_lat_ms.append(float(row.get('pg_poll_lat_ms', row.get('airflow_lat_ms', 0.0))))
            pg_poll_ci.append(float(row.get('pg_poll_ci', 0.0)))
            if 'pg_skip_lat_ms' in row and row['pg_skip_lat_ms']:
                pg_skip_lat_ms.append(float(row['pg_skip_lat_ms']))
                pg_skip_ci.append(float(row.get('pg_skip_ci', 0.0)))

    with open(cont_path, 'r') as f:
        cont = json.load(f)

    segments = np.array(segments)
    ararat_qoe = np.array(ararat_qoe)
    ararat_ci = np.array(ararat_ci)
    centralized_qoe = np.array(centralized_qoe)
    centralized_ci = np.array(centralized_ci)

    plot_dir = 'scripts' if os.path.exists('scripts') else ('../scripts' if os.path.exists('../scripts') else '.')

    # ------------------------------------------------------------------
    # Fig. 3 (Section 4.2-4.3): evaluation_results.pdf (1x3)
    #   (a) Live Task-Claim Concurrency
    #   (b) 3-Tier Placement & Spillover
    #   (c) Compiled Mojo Heuristic Scaling
    # ------------------------------------------------------------------
    fig1, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(9.7, 2.60))

    if ararat_fifo_ms:
        ax1.errorbar(
            daemons, ararat_fifo_ms, yerr=ararat_fifo_ci if any(ararat_fifo_ci) else None,
            marker='v', markersize=4.0, linewidth=1.2, capsize=2, color='#9467bd', linestyle=':', label='Neo4j (Naive FIFO)'
        )
    ax1.errorbar(
        daemons, ararat_lat_ms, yerr=ararat_lat_ci if any(ararat_lat_ci) else None,
        marker='o', markersize=4.2, linewidth=1.6, capsize=2, color='#1f77b4', label='Ararat Neo4j (Spread)'
    )
    if pg_skip_lat_ms:
        ax1.errorbar(
            daemons, pg_skip_lat_ms, yerr=pg_skip_ci if any(pg_skip_ci) else None,
            marker='d', markersize=4.0, linewidth=1.4, capsize=2, color='#2ca02c', linestyle=':', label='PostgreSQL (SKIP LOCKED)'
        )
    ax1.errorbar(
        daemons, pg_replay_lat_ms, yerr=pg_replay_ci if any(pg_replay_ci) else None,
        marker='^', markersize=4.0, linewidth=1.4, capsize=2, color='#ff7f0e', linestyle='-.', label='PostgreSQL (Event Replay)'
    )
    ax1.errorbar(
        daemons, pg_poll_lat_ms, yerr=pg_poll_ci if any(pg_poll_ci) else None,
        marker='x', markersize=4.0, linewidth=1.4, capsize=2, color='#d62728', linestyle='--', label='PostgreSQL (Row-Lock Poll)'
    )
    ax1.set_xlabel('Concurrent Worker Daemons')
    ax1.set_ylabel('Mean Claim Latency (ms)', labelpad=2.0)
    ax1.set_title('(a) Live Task-Claim Concurrency')
    ax1.set_xticks(daemons)
    ax1.set_ylim(0, 82)
    ax1.grid(True)
    ax1.legend(loc='upper left', fontsize=6.2, framealpha=0.95, borderpad=0.3, labelspacing=0.22, handlelength=1.6)

    mojo = cont["mojo_continuum"]
    spill = mojo["continuum_spillover"]
    steps = spill["steps"]
    sweep = mojo["scaling_sweep"]
    neo4j_map_ms = mojo["neo4j_mapping_write"]["mean_ms"]

    x_s = np.array([s["service_idx"] for s in steps])
    y_fg = np.array([s["fg_cum_mean_ms"] for s in steps])
    y_cg = np.array([s["cg_cum_mean_ms"] for s in steps])
    y_cl = np.array([s["cloud_only_cum_mean_ms"] for s in steps])

    ax2.axvspan(1, 12.5, color="#1f77b4", alpha=0.06)
    ax2.axvspan(12.5, 28.5, color="#ff7f0e", alpha=0.06)
    ax2.axvspan(28.5, 32, color="#d62728", alpha=0.06)
    ax2.axvline(12.5, color="0.45", linestyle=":", linewidth=1.0)
    ax2.axvline(28.5, color="0.45", linestyle=":", linewidth=1.0)

    ax2.plot(x_s, y_cl, color="#7f7f7f", linestyle=":", linewidth=1.5, label="Cloud-Only (55.0 ms)")
    ax2.plot(x_s, y_cg, color="#d62728", linestyle="--", marker="s", markevery=4, markersize=4.2, linewidth=1.5,
             label=f"Coarse-Grained ({spill['cg_final_mean_lat_ms']:.1f} ms)")
    ax2.plot(x_s, y_fg, color="#1f77b4", linestyle="-", marker="o", markevery=4, markersize=4.2, linewidth=1.8,
             label=f"Fine-Grained ({spill['fg_final_mean_lat_ms']:.1f} ms)")

    ax2.text(6.8, 70.0, "Edge Tier\n(12/12)", ha="center", va="top", fontsize=6.6, color="#1f77b4")
    ax2.text(20.5, 70.0, "Fog Spillover\n(16/16)", ha="center", va="top", fontsize=6.6, color="#b25900")
    ax2.text(30.25, 70.0, "Cloud\n(4)", ha="center", va="top", fontsize=6.6, color="#b02020")

    ax2.set_xlabel("Sequential Service Request ($k$)")
    ax2.set_ylabel("Cumulative Latency (ms)", labelpad=2.0)
    ax2.set_title("(b) 3-Tier Placement & Spillover")
    ax2.set_xlim(0.5, 32.5)
    ax2.set_ylim(0, 74)
    ax2.set_xticks([1, 8, 12, 20, 28, 32])
    ax2.grid(True)
    ax2.legend(loc="center right", bbox_to_anchor=(0.98, 0.44), framealpha=0.95, fontsize=6.4)

    v_nodes = np.array([row["nodes"] for row in sweep])
    fg_ms = np.array([row["fg_mean_ms"] for row in sweep])
    cg_ms = np.array([row["cg_mean_ms"] for row in sweep])

    ax3.plot(v_nodes, fg_ms, marker="o", markersize=4.2, linewidth=1.7, color="#1f77b4",
             label=r"Mojo Fine-Grained $O(|V|\cdot|E|)$")
    ax3.plot(v_nodes, cg_ms, marker="^", markersize=4.2, linewidth=1.4, linestyle="-.", color="#2ca02c",
             label=r"Mojo Coarse-Grained $O(|V|)$")
    ax3.axhline(neo4j_map_ms, color="#9467bd", linestyle="--", linewidth=1.4,
                label=f"Neo4j :MAPPED_TO ({neo4j_map_ms:.2f} ms)")

    ax3.set_yscale("log")
    ax3.set_xlabel("Physical Network Size ($|V|$ Nodes)")
    ax3.set_ylabel("Exec. Latency (ms, log)", labelpad=2.0)
    ax3.set_title("(c) Compiled Mojo Heuristic Scaling")
    ax3.set_xticks([12, 100, 250, 500])
    ax3.set_ylim(2e-5, 450.0)
    ax3.grid(True, which="both", axis="y")
    ax3.grid(True, axis="x")
    ax3.legend(loc="upper left", framealpha=0.95, fontsize=6.4)

    plt.tight_layout(pad=0.14, w_pad=0.45)
    save_and_copy(fig1, plot_dir, 'evaluation_results.pdf')

    # ------------------------------------------------------------------
    # Fig. 8 (Section 5.1-5.2): usecase_neuromod_placement.pdf (1x3)
    #   (a) QoE Stability (50 Trials, 95% CI)
    #   (b) Core Network Cost
    #   (c) Sensitivity to wb/wc Ratio
    # ------------------------------------------------------------------
    fig2, (ux1, ux2, ux3) = plt.subplots(1, 3, figsize=(9.6, 2.85))

    ux1.plot(segments, ararat_qoe, marker='o', markersize=4.2, linewidth=1.6, color='#1f77b4', label='Ararat (Live Hot-Swap)')
    ux1.fill_between(segments, ararat_qoe - ararat_ci, ararat_qoe + ararat_ci, color='#1f77b4', alpha=0.18)
    ux1.plot(segments, centralized_qoe, marker='s', markersize=4.2, linewidth=1.6, color='#d62728', linestyle='--', label='Centralized (Restart)')
    ux1.fill_between(segments, centralized_qoe - centralized_ci, centralized_qoe + centralized_ci, color='#d62728', alpha=0.18)
    ux1.set_xlabel('Execution Segment')
    ux1.set_ylabel('QoE Score', labelpad=2.0)
    ux1.set_title('(a) QoE Stability (50 Trials, 95% CI)')
    ux1.set_xticks(segments)
    ux1.grid(True)
    ux1.legend(loc='lower left', framealpha=0.95)

    categories = ['Centralized\nCore', 'Ararat\nEdge']
    costs = [core_cost, edge_cost]
    bars = ux2.bar(categories, costs, color=['#d62728', '#1f77b4'], width=0.42)
    ux2.set_ylabel('Cost (Units)', labelpad=2.0)
    ux2.set_title('(b) Core Network Cost')
    ux2.set_ylim(0, max(costs) * 1.25)
    ux2.grid(True, axis='y')
    for bar in bars:
        height = bar.get_height()
        ux2.annotate(
            f'{height:.1f}',
            xy=(bar.get_x() + bar.get_width() / 2, height),
            xytext=(0, 3),
            textcoords="offset points",
            ha='center',
            va='bottom',
            fontsize=8.2,
            fontweight='bold',
        )

    ux3.plot(price_ratios, sensitivity_savings, marker='^', markersize=4.5, color='#2ca02c', linewidth=1.6, label='Cost Savings (%)')
    ux3.set_xlabel(r'Price Ratio ($w_b / w_c$)')
    ux3.set_ylabel('Savings (%)', labelpad=2.0)
    ux3.set_title(r'(c) Sensitivity to $w_b / w_c$ Ratio')
    ux3.set_xscale('log')
    ux3.set_ylim(20, 65)
    ux3.grid(True)
    ux3.legend(loc='lower right', framealpha=0.95)

    plt.tight_layout(pad=0.14, w_pad=0.45)
    save_and_copy(fig2, plot_dir, 'usecase_neuromod_placement.pdf')


if __name__ == "__main__":
    main()
