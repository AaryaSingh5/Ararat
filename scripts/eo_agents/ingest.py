#!/usr/bin/env python3
"""
Synthetic 4-band 16-bit multispectral Earth-Observation tile ingest agent.
Generates a 64x64x4 uint16 tile (32,768 raw bytes) and prints summary telemetry.
"""

import json
import math
import struct


def main():
    width, height = 64, 64
    num_bands = 4  # Blue, Green, Red, NIR
    buf = bytearray()
    sums = [0, 0, 0, 0]
    for y in range(height):
        for x in range(width):
            blue = 1100 + ((x * 7 + y * 5) % 400)
            green = 1450 + ((x * 5 + y * 9) % 500)
            red = 980 + int(220.0 * (0.5 + 0.5 * math.sin(0.15 * x)))
            nir = 3400 + int(900.0 * (0.5 + 0.5 * math.cos(0.12 * y)))
            vals = (blue, green, red, nir)
            for idx, v in enumerate(vals):
                sums[idx] += v
            buf.extend(struct.pack("<4H", *vals))

    n_px = width * height
    out = {
        "agent": "eo_ingest",
        "tile_dims": [width, height, num_bands],
        "raw_bytes": len(buf),
        "band_means_dn": [round(s / n_px, 2) for s in sums],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
