#!/usr/bin/env python3
"""Multi-cohort hazard fusion and alert broadcast agent for Use Case 4."""

import json
import sys


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "fusion_and_alert"
    payload = {
        "agent": "multisource_fusion_alert",
        "mode": mode,
        "hazard_level": "HIGH",
        "decision_bytes": 128,
        "dispatched": True,
    }
    print(json.dumps(payload, separators=(",", ":")))


if __name__ == "__main__":
    main()
