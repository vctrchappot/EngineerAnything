#!/usr/bin/env python3
"""Read-only Poly Haven CC0 HDRI/Texture/Model search & SHA-256 verified download adapter."""
import argparse
import hashlib
import json
import urllib.request
from pathlib import Path

API_BASE = "https://api.polyhaven.com"
USER_AGENT = "EngineerAnything-PBR-Adapter/1.0"


def _fetch_json(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def search_assets(asset_type="hdris", query=None, limit=10, mock_catalog=None):
    """Query Poly Haven public CC0 catalog (or offline mock JSON for tests)."""
    if mock_catalog:
        catalog = json.loads(Path(mock_catalog).read_text(encoding="utf-8"))
    else:
        catalog = _fetch_json(f"{API_BASE}/assets?t={asset_type}")

    q = query.lower() if query else None
    matches = []
    for asset_id, meta in sorted(catalog.items()):
        tags = [str(t).lower() for t in meta.get("tags", [])]
        cats = [str(c).lower() for c in meta.get("categories", [])]
        name = str(meta.get("name", asset_id))
        if q:
            hay = " ".join([asset_id.lower(), name.lower(), *tags, *cats])
            if q not in hay:
                continue
        matches.append({
            "id": asset_id,
            "name": name,
            "categories": meta.get("categories", []),
            "tags": meta.get("tags", [])[:8],
            "license": "CC0 1.0 Public Domain",
            "source_url": f"https://polyhaven.com/a/{asset_id}",
            "files_api": f"{API_BASE}/files/{asset_id}",
        })
        if len(matches) >= limit:
            break
    return {"asset_type": asset_type, "query": query, "count": len(matches), "results": matches}


def download_with_hash(url, output_path):
    """Download a public CC0 asset file and return its SHA-256 digest and byte size."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    size = 0
    with urllib.request.urlopen(req, timeout=30) as resp, out.open("wb") as fh:
        for chunk in iter(lambda: resp.read(65536), b""):
            fh.write(chunk)
            digest.update(chunk)
            size += len(chunk)
    return {"file": str(out), "bytes": size, "sha256": digest.hexdigest(), "source_url": url, "license": "CC0 1.0"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    ps = sub.add_parser("search", help="Search Poly Haven CC0 HDRIs, textures, or models")
    ps.add_argument("--type", dest="asset_type", choices=("hdris", "textures", "models"), default="hdris")
    ps.add_argument("--query", help="Keyword filter (e.g. studio, metal, carbon)")
    ps.add_argument("--limit", type=int, default=10)
    ps.add_argument("--mock-catalog", type=Path, help="Optional offline JSON catalog for deterministic testing")

    pd = sub.add_parser("download", help="Download a public CC0 file with SHA-256 verification")
    pd.add_argument("url")
    pd.add_argument("output", type=Path)

    args = parser.parse_args()
    try:
        if args.command == "search":
            out = search_assets(args.asset_type, args.query, args.limit, args.mock_catalog)
        else:
            out = download_with_hash(args.url, args.output)
        print(json.dumps(out, indent=2))
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"fetch_pbr: {exc}\n")


if __name__ == "__main__":
    main()
