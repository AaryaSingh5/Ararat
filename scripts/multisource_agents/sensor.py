#!/usr/bin/env python3
"""Simulated multi-modal hazard sensor stream agent for Use Case 4."""

import json
import sys


def main():
    role = sys.argv[1] if len(sys.argv) > 1 else "sensor_stream"
    payload = {
        "agent": "multisource_sensor",
        "role": role,
        "confidence": 0.94,
        "anomaly_score": 0.78,
        "payload_bytes": 4096,
    }
    print(json.dumps(payload, separators=(",", ":")))


if __name__ == "__main__":
    main()
