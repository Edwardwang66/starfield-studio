"""Build a manifest for the local iPhone 14 Pro DNG datasets.

The initial prototype uses the first 20 consecutive DNG files in each
dataset. Dataset semantics and train/validation/test splits stay unresolved
until capture metadata is checked.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path


def build_manifest(root: Path, output: Path, limit: int = 20) -> int:
    rows: list[dict[str, str]] = []
    split_map = {
        "dataset1": "train",
        "dataset2": "train",
        "dataset3": "validation",
        "dataset4": "test",
    }
    dataset_dirs = sorted(p for p in root.iterdir() if p.is_dir())
    for dataset_dir in dataset_dirs:
        files = sorted(dataset_dir.glob("*.DNG"), key=lambda p: p.name)
        for frame_index, path in enumerate(files[:limit]):
            rows.append(
                {
                    "path": path.as_posix(),
                    "dataset_id": dataset_dir.name,
                    "phone_model": "iphone14pro",
                    "capture_group": dataset_dir.name,
                    "split": split_map.get(dataset_dir.name, "pending"),
                    "format": "DNG",
                    "timestamp": "",
                    "iso": "",
                    "exposure_seconds": "",
                    "focus": "",
                    "role": "phone_input",
                    "frame_index": str(frame_index),
                }
            )

    output.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "path",
        "dataset_id",
        "phone_model",
        "capture_group",
        "split",
        "format",
        "timestamp",
        "iso",
        "exposure_seconds",
        "focus",
        "role",
        "frame_index",
    ]
    with output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("dataset_iphone14pro"))
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("research/noise_low_light/manifest.csv"),
    )
    parser.add_argument("--limit", type=int, default=20)
    args = parser.parse_args()
    count = build_manifest(args.root, args.output, args.limit)
    print(f"Wrote {count} manifest rows to {args.output}")


if __name__ == "__main__":
    main()
