"""PyTorch dataset for paired low-light DNG restoration."""

from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import Dataset


def read_linear_rgb(path: str | Path, max_side: int = 1024) -> np.ndarray:
    """Decode a DNG to float32 RGB in [0, 1] without display auto-brightening."""
    import rawpy

    with rawpy.imread(str(path)) as raw:
        image = raw.postprocess(
            output_bps=16,
            output_color=rawpy.ColorSpace.sRGB,
            gamma=(1, 1),
            no_auto_bright=True,
            use_camera_wb=False,
        )
    image = image.astype(np.float32) / 65535.0
    if max(image.shape[:2]) > max_side:
        import cv2

        scale = max_side / max(image.shape[:2])
        image = cv2.resize(
            image,
            (round(image.shape[1] * scale), round(image.shape[0] * scale)),
            interpolation=cv2.INTER_AREA,
        )
    return image


def _to_chw(image: np.ndarray) -> torch.Tensor:
    return torch.from_numpy(np.ascontiguousarray(image.transpose(2, 0, 1)))


class SelfSupervisedDngDataset(Dataset[tuple[torch.Tensor, torch.Tensor]]):
    """Noise2Noise-style patches using a leave-one-out burst average target.

    This requires only input frames. Frames should be aligned before training;
    this first implementation assumes a fixed phone setup and reports the
    limitation in the research notes.
    """

    def __init__(
        self,
        manifest: str | Path,
        split: str,
        patch_size: int = 128,
        patches_per_image: int = 8,
        seed: int = 0,
        max_side: int = 1024,
    ) -> None:
        self.rows: list[dict[str, str]] = []
        manifest_path = Path(manifest)
        with manifest_path.open(newline="", encoding="utf-8") as stream:
            for row in csv.DictReader(stream):
                if row.get("split") != split:
                    continue
                self.rows.append(row)
        if not self.rows:
            raise ValueError(f"No paired rows found for split={split!r}")
        self.patch_size = patch_size
        self.patches_per_image = patches_per_image
        self.seed = seed
        self.max_side = max_side
        self.cache = {
            row["path"]: read_linear_rgb(row["path"], max_side)
            for row in self.rows
        }
        self.group_paths: dict[str, list[str]] = {}
        for row in self.rows:
            self.group_paths.setdefault(row["capture_group"], []).append(row["path"])

    def __len__(self) -> int:
        return len(self.rows) * self.patches_per_image

    def __getitem__(self, index: int) -> tuple[torch.Tensor, torch.Tensor]:
        row = self.rows[index % len(self.rows)]
        rng = np.random.default_rng(self.seed + index)
        source = self.cache[row["path"]]
        peers = [p for p in self.group_paths[row["capture_group"]] if p != row["path"]]
        if not peers:
            raise ValueError("Each capture group needs at least two frames")
        target = np.mean([self.cache[path] for path in peers], axis=0)
        if source.shape != target.shape:
            raise ValueError(f"Shape mismatch in capture group {row['capture_group']}")
        height, width, _ = source.shape
        size = self.patch_size
        if height < size or width < size:
            raise ValueError(f"Patch {size} is larger than image {source.shape}")
        top = int(rng.integers(0, height - size + 1))
        left = int(rng.integers(0, width - size + 1))
        source_patch = source[top : top + size, left : left + size]
        target_patch = target[top : top + size, left : left + size]
        return _to_chw(source_patch), _to_chw(target_patch)
