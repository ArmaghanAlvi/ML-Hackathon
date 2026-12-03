"""train_head.py

Owner: Stream A · Roadmap: Stage 3d
Purpose: Train an MLP projection head (InfoNCE or triplet loss) on frozen embeddings; grid search on VALIDATION only.

Inputs:  ml/data/embeddings/, ml/data/pairs/{train,val}.parquet
Outputs: head weights (pushed to HF Hub repo in docs/decisions.md, never git), ml/artifacts/metrics/train_head.json

STUB: catalog-backed training and validation are pending.
"""
from __future__ import annotations

import argparse
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from torch import nn


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--loss", choices=['infonce','triplet'], default='infonce', help="Loss")
    parser.add_argument("--epochs", type=int, default=10, help="Epochs")
    parser.add_argument("--out-dir", default='ml/data/weights', help="Local weights dir (gitignored)")
    parser.add_argument(
        "--smoke-test", action="store_true", help="Run one synthetic triplet training step"
    )
    return parser.parse_args(argv)


def build_projection_head(input_dim: int = 768) -> nn.Sequential:
    """Build the MLP that maps a frozen image embedding to 128 features."""
    from torch import nn

    return nn.Sequential(nn.Linear(input_dim, 256), nn.ReLU(), nn.Linear(256, 128))


def smoke_test() -> None:
    """Verify that a synthetic triplet gives a loss and updates the head."""
    import torch
    from torch import nn
    from torch.nn import functional as F

    torch.manual_seed(0)
    head = build_projection_head()
    optimizer = torch.optim.Adam(head.parameters(), lr=1e-3)
    loss_fn = nn.TripletMarginLoss(margin=0.2)

    # Start with a close negative and a distant positive to exercise the loss.
    anchor = F.normalize(torch.randn(4, 768), dim=1)
    positive = -anchor
    negative = F.normalize(anchor + 0.001 * torch.randn_like(anchor), dim=1)
    before = [parameter.detach().clone() for parameter in head.parameters()]

    optimizer.zero_grad()
    anchor_out = F.normalize(head(anchor), dim=1)
    positive_out = F.normalize(head(positive), dim=1)
    negative_out = F.normalize(head(negative), dim=1)
    loss = loss_fn(anchor_out, positive_out, negative_out)
    if not torch.isfinite(loss) or loss.item() <= 0:
        raise RuntimeError("Expected a finite, positive triplet loss")

    loss.backward()
    optimizer.step()
    if all(torch.equal(old, new) for old, new in zip(before, head.parameters())):
        raise RuntimeError("Expected the optimizer to update the head")

    print(f"Projection shape: {tuple(anchor_out.shape)}")
    print(f"Triplet loss: {loss.item():.4f}")
    print("Verified that the optimizer updated the head.")


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    if args.smoke_test:
        smoke_test()
        return

    raise NotImplementedError("TODO: Stage 3d (train_head)")


if __name__ == "__main__":
    main()
