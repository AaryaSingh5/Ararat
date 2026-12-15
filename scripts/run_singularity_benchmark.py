#!/usr/bin/env python3
"""
Reproducible live Singularity/Apptainer runtime benchmark for Ararat.
Builds an immutable .sif image from scripts/neuromod-pm/neuromod-pm.def,
measures N=10 ephemeral container launches via singularity/apptainer run,
and verifies live compiled Mojo ServiceLauncher execution of the .sif payload.
Exports scripts/singularity_results.json.
"""

import json
import math
import os
import shutil
import statistics
import subprocess
import tempfile
import time


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
DEF_DIR = os.path.join(SCRIPT_DIR, "neuromod-pm")
DEF_FILE = os.path.join(DEF_DIR, "neuromod-pm.def")
DEFAULT_SIF_PATH = "/tmp/neuromod-pm.sif"
OUT_JSON = os.path.join(SCRIPT_DIR, "singularity_results.json")


def resolve_runtime():
    """Return path to singularity or apptainer executable."""
    for name in ("singularity", "apptainer"):
        path = shutil.which(name)
        if path:
            return name, path
    raise RuntimeError("Neither 'singularity' nor 'apptainer' binary found on PATH")


def summarize(samples_ms):
    """Compute latency summary statistics matching scripts/run_benchmarks.py."""
    arr = sorted(samples_ms)
    n = len(arr)
    mean = statistics.mean(arr)
    std = statistics.stdev(arr) if n > 1 else 0.0
    p95_idx = min(n - 1, int(math.ceil(0.95 * n)) - 1)
    ci95 = (1.96 * std / math.sqrt(n)) if n > 1 else 0.0
    return {
        "n_runs": n,
        "mean_ms": round(mean, 4),
        "sd_ms": round(std, 4),
        "ci95_ms": round(ci95, 4),
        "median_ms": round(statistics.median(arr), 4),
        "p95_ms": round(arr[p95_idx], 4),
        "min_ms": round(arr[0], 4),
        "max_ms": round(arr[-1], 4),
        "raw_ms": [round(v, 4) for v in samples_ms],
    }


def ensure_sif(runtime_bin, sif_path):
    """Build .sif image from local Docker daemon kathiravelulab/neuromod-pm:latest."""
    if os.path.exists(sif_path):
        os.remove(sif_path)
    t0 = time.perf_counter()
    subprocess.run(
        [runtime_bin, "build", sif_path, "docker-daemon://kathiravelulab/neuromod-pm:latest"],
        cwd=DEF_DIR,
        shell=False,
        check=True,
    )
    build_ms = (time.perf_counter() - t0) * 1000.0
    return round(build_ms, 4), os.path.getsize(sif_path)


def verify_mojo_launcher(sif_path):
    """Run compiled Mojo ServiceLauncher against the live .sif container."""
    mojo_bin = shutil.which("mojo") or os.path.expanduser("~/.pixi/bin/pixi")
    fd, probe_path = tempfile.mkstemp(prefix="ararat_sing_probe_", suffix=".mojo", dir="/tmp")
    os.close(fd)
    probe_src = (
        "from src.infra.launcher import ServiceLauncher\n"
        "def main() raises:\n"
        "    var launcher = ServiceLauncher()\n"
        f'    var out = launcher.launch_container("singularity", "{sif_path}", "")\n'
        '    print("MOJO_SINGULARITY_OUT:" + out)\n'
    )
    try:
        with open(probe_path, "w", encoding="utf-8") as f:
            f.write(probe_src)
        if os.path.basename(mojo_bin) == "pixi":
            cmd = [mojo_bin, "run", "mojo", "-I", ".", probe_path]
        else:
            cmd = [mojo_bin, "-I", ".", probe_path]
        t0 = time.perf_counter()
        proc = subprocess.run(
            cmd,
            cwd=REPO_ROOT,
            shell=False,
            check=True,
            capture_output=True,
            text=True,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
        captured = ""
        for ln in lines:
            if ln.startswith("MOJO_SINGULARITY_OUT:"):
                captured = ln.split("MOJO_SINGULARITY_OUT:", 1)[1].strip()
        if "gamma_power" not in proc.stdout or "firing_rate" not in proc.stdout:
            raise RuntimeError(f"Expected plant_model metrics in Mojo stdout, got: {proc.stdout}")
        return True, round(elapsed_ms, 4), captured
    finally:
        if os.path.exists(probe_path):
            os.remove(probe_path)


def main():
    runtime_name, runtime_bin = resolve_runtime()
    ver_proc = subprocess.run(
        [runtime_bin, "--version"],
        shell=False,
        check=True,
        capture_output=True,
        text=True,
    )
    runtime_version = ver_proc.stdout.strip()

    sif_path = os.getenv("ARARAT_SIF_PATH", DEFAULT_SIF_PATH)
    build_ms, sif_size_bytes = ensure_sif(runtime_bin, sif_path)

    # Warmup (2 runs)
    for _ in range(2):
        w_proc = subprocess.run(
            [runtime_bin, "run", sif_path],
            cwd=REPO_ROOT,
            shell=False,
            check=True,
            capture_output=True,
            text=True,
        )
        w_out = w_proc.stdout.strip()
        if "gamma_power=" not in w_out or "firing_rate=" not in w_out:
            raise RuntimeError(f"Unexpected warmup payload: {w_proc.stdout}")

    # Timed benchmark (N=10 ephemeral runs)
    samples_ms = []
    success_count = 0
    sample_stdout = ""
    for _ in range(10):
        t0 = time.perf_counter()
        proc = subprocess.run(
            [runtime_bin, "run", sif_path],
            cwd=REPO_ROOT,
            shell=False,
            check=True,
            capture_output=True,
            text=True,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        out_txt = proc.stdout.strip()
        if "gamma_power=" in out_txt and "firing_rate=" in out_txt:
            success_count += 1
            sample_stdout = out_txt
        samples_ms.append(elapsed_ms)

    mojo_ok, mojo_elapsed_ms, mojo_stdout = verify_mojo_launcher(sif_path)

    stats = summarize(samples_ms)
    results = {
        "runtime_bin": runtime_name,
        "runtime_path": runtime_bin,
        "runtime_version": runtime_version,
        "def_file": os.path.relpath(DEF_FILE, REPO_ROOT).replace("\\", "/"),
        "sif_path": sif_path,
        "sif_size_bytes": sif_size_bytes,
        "build_ms": build_ms,
        "success_count": success_count,
        "sample_stdout": sample_stdout,
        "mojo_launcher_verified": mojo_ok,
        "mojo_probe_elapsed_ms": mojo_elapsed_ms,
        "mojo_captured_stdout": mojo_stdout,
        **stats,
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"Saved live Singularity benchmark results to {OUT_JSON}")
    print(
        f"Runtime={runtime_version} | SIF={sif_size_bytes/1e6:.1f} MB | "
        f"{success_count}/10 OK | mean={stats['mean_ms']} ms +/- {stats['sd_ms']} ms (p95={stats['p95_ms']} ms) | "
        f"mojo_verified={mojo_ok}"
    )


if __name__ == "__main__":
    main()
