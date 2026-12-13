import csv
import os
import shutil
import matplotlib.pyplot as plt
import numpy as np

plt.rcParams.update({
    'font.family': 'serif',
    'font.size': 9,
    'axes.labelsize': 9,
    'axes.titlesize': 10,
    'xtick.labelsize': 8,
    'ytick.labelsize': 8,
    'legend.fontsize': 7.5,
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


def locate_csv():
    search_paths = [
        'scripts/evaluation_metrics.csv',
        'evaluation_metrics.csv',
        '../scripts/evaluation_metrics.csv',
        '../../scripts/evaluation_metrics.csv',
    ]
    for path in search_paths:
        if os.path.exists(path):
            return path
    raise FileNotFoundError("Could not find scripts/evaluation_metrics.csv in search paths.")


def main():
    csv_path = locate_csv()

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
            centralized_ci.append(float(row['centralized_qoe_ci']))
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

    segments = np.array(segments)
    ararat_qoe = np.array(ararat_qoe)
    ararat_ci = np.array(ararat_ci)
    centralized_qoe = np.array(centralized_qoe)
    centralized_ci = np.array(centralized_ci)

    fig, ((ax1, ax2), (ax3, ax4)) = plt.subplots(2, 2, figsize=(8.2, 4.4))

    # (a) Trace-driven QoE over segments with 95% CI of the mean
    ax1.plot(segments, ararat_qoe, marker='o', linewidth=1.5, color='#1f77b4', label='Ararat (Live Hot-Swap)')
    ax1.fill_between(segments, ararat_qoe - ararat_ci, ararat_qoe + ararat_ci, color='#1f77b4', alpha=0.18)
    ax1.plot(segments, centralized_qoe, marker='s', linewidth=1.5, color='#d62728', linestyle='--', label='Centralized (Restart)')
    ax1.fill_between(segments, centralized_qoe - centralized_ci, centralized_qoe + centralized_ci, color='#d62728', alpha=0.18)
    ax1.set_xlabel('Execution Segment')
    ax1.set_ylabel('QoE Score')
    ax1.set_title('(a) QoE Stability (50 Trials, 95% CI)')
    ax1.set_xticks(segments)
    ax1.grid(True)
    ax1.legend(loc='lower left')

    # (b) Core Network Cost Comparison
    categories = ['Centralized\nCore', 'Ararat\nEdge']
    costs = [core_cost, edge_cost]
    bars = ax2.bar(categories, costs, color=['#d62728', '#1f77b4'], width=0.45)
    ax2.set_ylabel('Cost (Units)')
    ax2.set_title('(b) Core Network Cost')
    ax2.set_ylim(0, max(costs) * 1.25)
    ax2.grid(True, axis='y')
    for bar in bars:
        height = bar.get_height()
        ax2.annotate(
            f'{height:.1f}',
            xy=(bar.get_x() + bar.get_width() / 2, height),
            xytext=(0, 3),
            textcoords="offset points",
            ha='center',
            va='bottom',
            fontsize=8,
            fontweight='bold',
        )

    # (c) Parameter Sensitivity Analysis (Exact wb/wc sweep)
    ax3.plot(price_ratios, sensitivity_savings, marker='^', color='#2ca02c', linewidth=1.5, label='Cost Savings (%)')
    ax3.set_xlabel(r'Price Ratio ($w_b / w_c$)')
    ax3.set_ylabel('Savings (%)')
    ax3.set_title(r'(c) Sensitivity to $w_b / w_c$ Ratio')
    ax3.set_xscale('log')
    ax3.set_ylim(20, 65)
    ax3.grid(True)
    ax3.legend(loc='lower right')

    # (d) Live Multi-Daemon Concurrency Scaling
    if ararat_fifo_ms:
        ax4.errorbar(
            daemons, ararat_fifo_ms, yerr=ararat_fifo_ci if any(ararat_fifo_ci) else None,
            marker='v', linewidth=1.2, capsize=2, color='#9467bd', linestyle=':', label='Neo4j (Naive FIFO)'
        )
    ax4.errorbar(
        daemons, ararat_lat_ms, yerr=ararat_lat_ci if any(ararat_lat_ci) else None,
        marker='o', linewidth=1.6, capsize=2, color='#1f77b4', label='Ararat Neo4j (Spread)'
    )
    if pg_skip_lat_ms:
        ax4.errorbar(
            daemons, pg_skip_lat_ms, yerr=pg_skip_ci if any(pg_skip_ci) else None,
            marker='d', linewidth=1.4, capsize=2, color='#2ca02c', linestyle=':', label='PostgreSQL (SKIP LOCKED)'
        )
    ax4.errorbar(
        daemons, pg_replay_lat_ms, yerr=pg_replay_ci if any(pg_replay_ci) else None,
        marker='^', linewidth=1.4, capsize=2, color='#ff7f0e', linestyle='-.', label='PostgreSQL (Event Replay)'
    )
    ax4.errorbar(
        daemons, pg_poll_lat_ms, yerr=pg_poll_ci if any(pg_poll_ci) else None,
        marker='x', linewidth=1.4, capsize=2, color='#d62728', linestyle='--', label='PostgreSQL (Row-Lock Poll)'
    )
    ax4.set_xlabel('Concurrent Worker Daemons')
    ax4.set_ylabel('Mean Claim Latency (ms)')
    ax4.set_title('(d) Live Task-Claim Concurrency Scaling')
    ax4.set_xticks(daemons)
    ax4.set_ylim(0, 82)
    ax4.grid(True)
    ax4.legend(loc='upper left', fontsize=6.5, framealpha=0.95, borderpad=0.3, labelspacing=0.25, handlelength=1.8)

    plt.tight_layout()

    plot_dir = 'scripts' if os.path.exists('scripts') else ('../scripts' if os.path.exists('../scripts') else '.')
    plot_filename = os.path.join(plot_dir, 'evaluation_results.pdf')
    plt.savefig(plot_filename, bbox_inches='tight')

    paper_plot_filename = os.path.join('_paper', 'evaluation_results.pdf')
    if os.path.exists('_paper'):
        shutil.copyfile(plot_filename, paper_plot_filename)
        print(f"Copied {plot_filename} to {paper_plot_filename}")

    print(f"Successfully generated {plot_filename} from {csv_path}")


if __name__ == "__main__":
    main()
