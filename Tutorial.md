# Ararat Tutorial: Running Workflows

This tutorial walks through running the bundled workflow definitions (`workflows/neuromodulation.yaml` and `workflows/dynamic_update.yaml`) and verifying both the in-memory and Neo4j-backed orchestration modes.

---

## Prerequisites

Run the bundled setup script from the project root. It is idempotent and skips any step that is already satisfied:

```bash
bash setup.sh
```

The script handles:

| Step | What it checks |
| :--- | :--- |
| Install Pixi | `command -v pixi` |
| `pixi install` (Mojo + Python deps) | `pixi run mojo --version` |
| Build Docker image `kathiravelulab/neuromod-pm:latest` | `docker image inspect` |

Verify the data-plane scripts and container definition exist after setup:

```text
scripts/
├── bayesian_optimizer.py    # Local GP-UCB stimulation optimizer
├── feature_extractor.py     # Edge LFP gamma-band biomarker extractor
├── stimulator.py            # Stimulation pulse generator
├── northbound_api.py        # Northbound HTTP API for live topology inspection & hot-swap
└── neuromod-pm/
    ├── Dockerfile           # Python 3.12-slim image running plant_model.py
    └── plant_model.py       # 30 kHz 4-channel LFP neural plant model
```

---

## Workflow Overview

| YAML file | Purpose |
| :--- | :--- |
| `workflows/neuromodulation.yaml` | Closed-loop 4-node neuromodulation workflow with synchronous hyperedges |
| `workflows/dynamic_update.yaml` | Hot-swap update converting the neural recording edge to asynchronous (`is_blocking: 0`) |

### Node Definitions in `neuromodulation.yaml`

```yaml
nodes:
  - id: 0
    name: Plant Model (PM)
    platform: docker
    image: kathiravelulab/neuromod-pm:latest
  - id: 1
    name: Feature Extractor
    platform: local
    image: scripts/feature_extractor.py
  - id: 2
    name: Controller (CTL)
    platform: local
    image: scripts/bayesian_optimizer.py
  - id: 3
    name: Stimulator Agent
    platform: local
    image: scripts/stimulator.py
```

- **`platform: docker`**: `ServiceLauncher` executes `docker run --rm <image>`.
- **`platform: local`**: `ServiceLauncher` executes `python3 <image>`.

---

## Running via CLI (`main.mojo`)

You can execute any YAML workflow using either the in-memory orchestrator or the live Neo4j state machine:

```bash
# In-memory orchestrator
pixi run mojo main.mojo workflows/neuromodulation.yaml --iterations 4 --backend memory

# Live Neo4j-backed orchestrator (with Neo4j running via docker-compose.yml)
export NEO4J_PASSWORD=araratbench
pixi run mojo main.mojo workflows/neuromodulation.yaml --iterations 4 --backend neo4j
```

When using `--backend neo4j`, `Neo4jOrchestrator` detects cycle-closing feedback edges (`dst <= src`) and bootstraps them as `ACTIVE` (`is_feedback=true`), preventing startup deadlock so all 4 closed-loop nodes claim, execute, and loop cleanly.

---

## Running the Full Use-Case Suite (`run_use_cases.mojo`)

```bash
pixi run mojo run_use_cases.mojo
```

`run_use_cases.mojo` executes five integrated demonstrations in sequence:
1. **Programmatic Simulation (`run_neuromodulation_sim`)**: 20 closed-loop iterations defined directly with `WorkflowNode` and `Hyperedge` primitives.
2. **YAML-Driven Simulation (`run_yaml_driven_sim`)**: Loads `workflows/neuromodulation.yaml` via `WorkflowParser` and runs via `main.run_workflow`.
3. **Dynamic Hot-Swap (`run_hot_swap_sim`)**: Runs phase 1 synchronously, loads `workflows/dynamic_update.yaml`, calls `update_topology()`, and runs phase 2 with asynchronous thin-edge signaling (`THIN_EDGE_RECORDING`).
4. **Neo4j-Native Simulation (`run_neo4j_sim`)**: Connects to Neo4j, loads the 12-node European Core topology, runs `FineGrainedHeuristic` + `BandwidthAllocator`, checks dicycles (`*1..20`), executes atomic task claims, hot-swaps edges atomically, and triggers downstream fault pruning.
5. **Performance and QoE Evaluation (`run_evaluation_sim`)**: Evaluates 50-trial QoE stability, measured 30 kHz LFP filtration (`>99%`), and `w_b/w_c` cost sensitivity.

---

## Northbound HTTP Control Interface

Start the Northbound API while Neo4j is running:

```bash
NEO4J_PASSWORD=araratbench pixi run python scripts/northbound_api.py --port 8080
```

Query active nodes/edges via `GET /topology` or submit an atomic live hyperedge update via `POST /hotswap`.
