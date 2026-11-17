"""Train and validate the residual denoiser on a paired manifest."""

from __future__ import annotations

import argparse
from pathlib import Path

import torch
from torch import nn
from torch.utils.data import DataLoader

from .model import ResidualDenoiser
from .torch_dataset import SelfSupervisedDngDataset


def run_epoch(model, loader, optimizer, device):
    training = optimizer is not None
    model.train(training)
    loss_fn = nn.MSELoss()
    total = 0.0
    batches = 0
    for source, target in loader:
        source, target = source.to(device), target.to(device)
        with torch.set_grad_enabled(training):
            prediction = model(source)
            loss = loss_fn(prediction, target)
            if training:
                optimizer.zero_grad(set_to_none=True)
                loss.backward()
                optimizer.step()
        total += float(loss.detach())
        batches += 1
    return total / max(batches, 1)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", default="research/noise_low_light/manifest.csv")
    parser.add_argument("--epochs", type=int, default=20)
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--patch-size", type=int, default=128)
    parser.add_argument("--max-side", type=int, default=1024)
    parser.add_argument("--device", choices=("cuda", "mps", "cpu", "auto"), default="cuda")
    parser.add_argument("--output", default="research/noise_low_light/checkpoints/denoiser.pt")
    args = parser.parse_args()

    if args.device == "cuda":
        if not torch.cuda.is_available():
            raise RuntimeError("CUDA requested but no CUDA device is available")
        device = torch.device("cuda")
    elif args.device == "mps":
        if getattr(torch.backends, "mps", None) is None or not torch.backends.mps.is_available():
            raise RuntimeError("MPS requested but no Apple GPU is available")
        device = torch.device("mps")
    elif args.device == "auto":
        if torch.cuda.is_available():
            device = torch.device("cuda")
        elif getattr(torch.backends, "mps", None) is not None and torch.backends.mps.is_available():
            device = torch.device("mps")
        else:
            device = torch.device("cpu")
    else:
        device = torch.device("cpu")
    train_set = SelfSupervisedDngDataset(
        args.manifest, "train", args.patch_size, max_side=args.max_side
    )
    val_set = SelfSupervisedDngDataset(
        args.manifest, "validation", args.patch_size, max_side=args.max_side
    )
    train_loader = DataLoader(train_set, batch_size=args.batch_size, shuffle=True)
    val_loader = DataLoader(val_set, batch_size=args.batch_size)
    model = ResidualDenoiser().to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=1e-4)
    best = float("inf")
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    print(f"device={device} train={len(train_set)} validation={len(val_set)}")
    for epoch in range(1, args.epochs + 1):
        train_loss = run_epoch(model, train_loader, optimizer, device)
        val_loss = run_epoch(model, val_loader, None, device)
        print(f"epoch={epoch:03d} train_mse={train_loss:.6g} val_mse={val_loss:.6g}")
        if val_loss < best:
            best = val_loss
            torch.save({"model": model.state_dict(), "val_mse": val_loss}, output)
    print(f"saved={output} best_val_mse={best:.6g}")


if __name__ == "__main__":
    main()
