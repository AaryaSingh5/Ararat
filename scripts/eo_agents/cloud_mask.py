#!/usr/bin/env python3
"""
Cloud-mask screening branch for the federated EO analytics pipeline.
Computes deterministic synthetic cloud-pixel fraction and clear-sky mask ratio.
"""

import json
import math


def main():
    n_px = 64 * 64
    cloudy = 0
    for i in range(n_px):
        reflectance = 1100 + int(950.0 * (0.5 + 0.5 * math.sin(0.037 * i)))
        if reflectance > 1920:
            cloudy += 1
    cloud_frac = round(cloudy / n_px, 4)
    out = {
        "agent": "eo_cloud_mask",
        "pixels_screened": n_px,
        "cloud_fraction": cloud_frac,
        "clear_sky_ratio": round(1.0 - cloud_frac, 4),
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
