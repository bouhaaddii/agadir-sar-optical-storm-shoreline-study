"""Create a SHA-256 inventory of files intended for the public project repository."""

from __future__ import annotations

import csv
import hashlib
import os
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "Data" / "Manifests" / "repository_payload_sha256.csv"
EXCLUDED_DIRS = {
    ".git",
    ".venv",
    "References",
    "Submission",
    "QA",
    "tmp",
    "__pycache__",
}
CHUNK_SIZE = 8 * 1024 * 1024


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(CHUNK_SIZE), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> None:
    records = []
    total_bytes = 0
    for current, directories, filenames in os.walk(ROOT):
        directories[:] = sorted(name for name in directories if name not in EXCLUDED_DIRS)
        for filename in sorted(filenames):
            path = Path(current) / filename
            if path == OUTPUT:
                continue
            relative = path.relative_to(ROOT)
            size = path.stat().st_size
            records.append((relative.as_posix(), size, sha256(path)))
            total_bytes += size

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("relative_path", "size_bytes", "sha256"))
        writer.writerows(records)

    print(f"Payload files hashed: {len(records)}")
    print(f"Payload size: {total_bytes / (1024**3):.3f} GiB")
    print(f"SHA-256 inventory: {OUTPUT}")
    print("References, submission files, local caches and this inventory are excluded from the hash list.")


if __name__ == "__main__":
    main()
