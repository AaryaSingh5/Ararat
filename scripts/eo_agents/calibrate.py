#!/usr/bin/env python3
"""
Radiometric calibration feedback node: computes closed-loop gain adjustment
prior to resetting the cyclic Earth-Observation pipeline for the next tile pass.
"""

import json


def main():
    target_reflectance = 0.4800
    observed = 0.4635
    gain_correction = round(target_reflectance / observed, 4)
    out = {
        "agent": "eo_calibrate",
        "gain_factor": gain_correction,
        "feedback_status": "CYCLE_READY",
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
