#!/usr/bin/env python3
import argparse
import base64
import json
import math
import random
import struct


def extract_features(raw_signal=None):
    if raw_signal is None:
        raw_signal = [math.sin(i * 0.1) + random.normalvariate(0, 0.05) for i in range(100)]
    power = sum(x ** 2 for x in raw_signal) / max(1, len(raw_signal))
    snr_db = 10.0 * math.log10(max(power, 1e-9) / 0.0025)
    return {"gamma_band_power": round(power, 4), "snr_db": round(snr_db, 2)}


def extract_features_from_lfp_payload(payload):
    """
    Decodes a 16-bit PCM multi-channel LFP payload and extracts low-dimensional biomarker summary.
    Returns both the compact biomarker dictionary and its serialized byte length.
    """
    raw_bytes = base64.b64decode(payload["raw_lfp_b64"])
    n_samples = len(raw_bytes) // 2
    samples = struct.unpack(f"<{n_samples}h", raw_bytes)
    # Normalize back to floating-point mV scale
    scaled = [s / 4000.0 for s in samples]
    feats = extract_features(scaled)
    feats["raw_payload_bytes"] = len(raw_bytes)
    biomarker_json = json.dumps(feats)
    feats["biomarker_payload_bytes"] = len(biomarker_json.encode("utf-8"))
    feats["filtration_pct"] = round(
        (1.0 - (feats["biomarker_payload_bytes"] / float(max(1, len(raw_bytes))))) * 100.0,
        4,
    )
    return feats


def main():
    parser = argparse.ArgumentParser(description="Edge LFP biomarker feature extractor")
    parser.add_argument("--json-in", type=str, default=None, help="Optional JSON input payload from plant_model.py")
    parser.add_argument("--json-out", type=str, default=None, help="Optional JSON output file for extracted biomarkers")
    args = parser.parse_args()

    if args.json_in:
        with open(args.json_in, "r") as f:
            payload = json.load(f)
        feats = extract_features_from_lfp_payload(payload)
        if args.json_out:
            with open(args.json_out, "w") as f:
                json.dump(feats, f)
        print(
            f"   [Feature Extractor] Filtered {feats['raw_payload_bytes']} B -> "
            f"{feats['biomarker_payload_bytes']} B ({feats['filtration_pct']}% reduction): "
            f"gamma_band_power={feats['gamma_band_power']}, SNR={feats['snr_db']}dB",
            flush=True,
        )
    else:
        feats = extract_features()
        if args.json_out:
            with open(args.json_out, "w") as f:
                json.dump(feats, f)
        print(
            f"   [Feature Extractor] Biomarkers extracted: "
            f"gamma_band_power={feats['gamma_band_power']}, SNR={feats['snr_db']}dB",
            flush=True,
        )


if __name__ == "__main__":
    main()
