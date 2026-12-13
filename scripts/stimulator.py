#!/usr/bin/env python3
import argparse
import json


def generate_pulses(freq=60.0, amp=1.0, width_us=100.0):
    total_energy_uJ = (amp ** 2) * (width_us * 1e-6) * freq * 1e6
    return {
        "delivered_frequency_hz": round(float(freq), 2),
        "stimulation_amplitude_ma": round(float(amp), 2),
        "pulse_width_us": float(width_us),
        "energy_uJ": round(total_energy_uJ, 2),
    }


def main():
    parser = argparse.ArgumentParser(description="Closed-loop neurostimulation pulse generator")
    parser.add_argument("--json-in", type=str, default=None, help="Optional JSON input file from bayesian_optimizer.py")
    parser.add_argument("--json-out", type=str, default=None, help="Optional JSON output file for delivered pulses")
    args = parser.parse_args()

    freq = 60.0
    amp = 1.0
    if args.json_in:
        with open(args.json_in, "r") as f:
            in_data = json.load(f)
            freq = float(in_data.get("stimulation_frequency_hz", 60.0))
            amp = float(in_data.get("stimulation_amplitude_ma", 1.0))

    pulses = generate_pulses(freq=freq, amp=amp)
    if args.json_out:
        with open(args.json_out, "w") as f:
            json.dump(pulses, f)

    print(
        f"   [Stimulator Agent] Emitting stimulation pulses: "
        f"freq={pulses['delivered_frequency_hz']}Hz, pulse_width={pulses['pulse_width_us']}us, "
        f"energy={pulses['energy_uJ']}uJ",
        flush=True,
    )


if __name__ == "__main__":
    main()
