#!/usr/bin/env python3
"""Start the offline classroom dashboard: python app.py"""
from __future__ import annotations

import argparse
from pathlib import Path

from toolrex.dataset import Dataset
from toolrex.engine import Engine
from toolrex.server import create_server

ROOT = Path(__file__).resolve().parent


def default_dataset() -> Path:
    official = ROOT / "data" / "official"
    return official if all((official / name).is_file() for name in ("manifest.json", "tools.json", "queries.json")) else ROOT / "data"


def main():
    parser = argparse.ArgumentParser(description="Tool-REX Lab · offline Chinese classroom dashboard")
    parser.add_argument("--host", default="127.0.0.1", help="default: localhost only; do not expose untrusted datasets on a public network")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--dataset", type=Path, default=default_dataset(), help="directory containing manifest/tools/queries JSON")
    args = parser.parse_args()
    try:
        dataset = Dataset(args.dataset)
        server = create_server(Engine(dataset), ROOT / "static", args.host, args.port)
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"Unable to start: {exc}\n")
    print(f"Tool-REX Lab → http://{args.host}:{server.server_port}", flush=True)
    print(f"Dataset: {dataset.manifest.get('label', dataset.manifest.get('id'))} | {len(dataset.tools)} tools | {len(dataset.queries)} queries", flush=True)
    print(f"Data directory: {dataset.directory}\nFingerprint: {dataset.fingerprint}\nCtrl+C to stop", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
