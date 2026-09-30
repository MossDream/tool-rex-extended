#!/usr/bin/env python3
"""Create a clean source ZIP from a strict directory/file allowlist."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ROOT_FILES = {"README.md", "app.py", "evaluate.py", "LICENSE", "NOTICE", "Makefile", "pyproject.toml", "requirements.txt", ".gitignore"}
DIRECTORIES = {"toolrex", "static", "tests", "scripts", "docs", "vendor"}
DATA_FILES = {"tools.json", "queries.json", "manifest.json", "import_official.py", "test_import_official.py", "README.md", ".gitignore"}
EXCLUDED = {"__pycache__", ".git", ".source_cache", "official", "official_full", "outputs", "node_modules", ".venv", ".pytest_cache"}


def source_files(root=ROOT):
    result = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        relative = path.relative_to(root)
        if any(part in EXCLUDED for part in relative.parts) or path.suffix in {".pyc", ".pyo", ".log", ".zip", ".pdf", ".parquet"}:
            continue
        if any(part.startswith(".") and part != ".gitignore" for part in relative.parts):
            continue
        if (len(relative.parts) == 1 and path.name in ROOT_FILES) or (relative.parts[0] in DIRECTORIES) or (len(relative.parts) == 2 and relative.parts[0] == "data" and path.name in DATA_FILES):
            result.append(path)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT.parent / "tool-rex-extended-source.zip")
    args = parser.parse_args()
    files = source_files()
    manifest = {"project": "tool-rex-extended", "files": [{"path": str(path.relative_to(ROOT)), "bytes": path.stat().st_size, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()} for path in files]}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, Path("tool-rex-extended") / path.relative_to(ROOT))
        archive.writestr("tool-rex-extended/SOURCE_MANIFEST.json", json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    with zipfile.ZipFile(args.output) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("ZIP validation failed")
        for item in manifest["files"]:
            data = archive.read("tool-rex-extended/" + item["path"])
            if hashlib.sha256(data).hexdigest() != item["sha256"]:
                raise RuntimeError("ZIP checksum mismatch")
    print(f"Created {args.output.resolve()}")
    print(f"{len(files)} source files + manifest; {args.output.stat().st_size:,} bytes; SHA256 {hashlib.sha256(args.output.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
