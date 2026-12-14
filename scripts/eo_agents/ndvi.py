#!/usr/bin/env python3
"""
Spectral Normalized Difference Vegetation Index (NDVI) branch:
computes mean and peak NDVI = (NIR - Red) / (NIR + Red) across 64x64 pixels.
"""

import json
import math


def main():
    ndvi_vals = []
    for y in range(64):
        for x in range(64):
            red = 980.0 + 220.0 * (0.5 + 0.5 * math.sin(0.15 * x))
            nir = 3400.0 + 900.0 * (0.5 + 0.5 * math.cos(0.12 * y))
            ndvi_vals.append((nir - red) / (nir + red))
    out = {
        "agent": "eo_ndvi",
        "mean_ndvi": round(sum(ndvi_vals) / len(ndvi_vals), 4),
        "max_ndvi": round(max(ndvi_vals), 4),
        "min_ndvi": round(min(ndvi_vals), 4),
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
