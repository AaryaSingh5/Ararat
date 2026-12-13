#!/usr/bin/env python3
import argparse
import base64
import json
import math
import random
import struct


def simulate_tissue_response(stimulation_freq=60.0, stimulation_amp=1.0):
    baseline_power = 0.05
    suppression = min(0.04, 0.0005 * stimulation_freq * stimulation_amp)
    responsive_power = max(0.005, baseline_power - suppression + random.normalvariate(0, 0.002))
    return {"gamma_band_power": round(responsive_power, 4), "firing_rate_hz": round(120.0 - suppression * 1000, 1)}


def generate_lfp_stream(
    sample_rate_hz=30000,
    channels=4,
    duration_s=1.0,
    stimulation_freq=60.0,
    stimulation_amp=1.0,
    seed=None,
):
    """
    Generates a realistic 16-bit multi-channel LFP byte payload.
    At 30 kHz across 4 channels with 2 bytes per sample, 1.0 s produces 240,000 bytes (240.0 KB/s).
    """
    rng = random.Random(seed)
    resp = simulate_tissue_response(stimulation_freq, stimulation_amp)
    target_rms = math.sqrt(resp["gamma_band_power"])
    total_samples = int(sample_rate_hz * duration_s) * channels

    samples = []
    # Synthesize 55 Hz gamma carrier modulated by tissue response amplitude + noise
    for idx in range(total_samples):
        t = (idx // channels) / float(sample_rate_hz)
        val = target_rms * math.sin(2.0 * math.pi * 55.0 * t) + rng.gauss(0.0, 0.05)
        scaled = max(-32767, min(32767, int(val * 4000.0)))
        samples.append(scaled)

    raw_bytes = struct.pack(f"<{len(samples)}h", *samples)
    return {
        "sample_rate_hz": sample_rate_hz,
        "channels": channels,
        "duration_s": duration_s,
        "raw_payload_bytes": len(raw_bytes),
        "expected_gamma_power": resp["gamma_band_power"],
        "firing_rate_hz": resp["firing_rate_hz"],
        "raw_lfp_b64": base64.b64encode(raw_bytes).decode("ascii"),
    }


def main():
    parser = argparse.ArgumentParser(description="Closed-loop neuromodulation plant model")
    parser.add_argument("--json-in", type=str, default=None, help="Optional JSON input file with stimulation parameters")
    parser.add_argument("--json-out", type=str, default=None, help="Optional JSON output file for generated LFP payload")
    parser.add_argument("--duration", type=float, default=1.0, help="Recording window duration in seconds")
    args = parser.parse_args()

    freq = 60.0
    amp = 1.0
    if args.json_in:
        with open(args.json_in, "r") as f:
            in_data = json.load(f)
            freq = float(in_data.get("delivered_frequency_hz", in_data.get("stimulation_frequency_hz", 60.0)))
            amp = float(in_data.get("stimulation_amplitude_ma", 1.0))

    if args.json_out:
        stream = generate_lfp_stream(duration_s=args.duration, stimulation_freq=freq, stimulation_amp=amp)
        with open(args.json_out, "w") as f:
            json.dump(stream, f)
        print(
            f"   [Plant Model] Emitted {stream['raw_payload_bytes']} B raw LFP payload "
            f"({stream['sample_rate_hz']} Hz x {stream['channels']} ch)",
            flush=True,
        )
    else:
        resp = simulate_tissue_response(freq, amp)
        print(
            f"   [Plant Model] Simulating neural tissue response: "
            f"gamma_power={resp['gamma_band_power']}, firing_rate={resp['firing_rate_hz']}Hz",
            flush=True,
        )


if __name__ == "__main__":
    main()
