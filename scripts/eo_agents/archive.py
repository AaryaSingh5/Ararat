#!/usr/bin/env python3
"""
Asynchronous STAC-style metadata archive branch triggered over an async thin edge.
Produces a compact SHA-256 catalog digest decoupled from the critical path.
"""

import hashlib
import json


def main():
    catalog_entry = "sentinel-2a|tile=T06VUN|bands=B02,B03,B04,B08|crs=EPSG:32606"
    digest = hashlib.sha256(catalog_entry.encode("utf-8")).hexdigest()[:16]
    out = {
        "agent": "eo_archive",
        "catalog_mode": "async_thin_edge",
        "stac_digest": digest,
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
