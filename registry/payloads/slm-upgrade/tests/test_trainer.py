"""Tests for the resumable mixed-precision SLM trainer."""

from __future__ import annotations

from pathlib import Path

import torch
from torch import nn

from loop_slm.trainer import TrainConfig, evaluate_epoch, iterative_train_until_plateau, train_loop


class _TinyModel(nn.Module):
    def __init__(self) -> None:
        super().__init__()
        self.linear = nn.Linear(4, 2)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.linear(x)


def _loss_fn(outputs: torch.Tensor, batch: dict[str, torch.Tensor]) -> torch.Tensor:
    return nn.functional.mse_loss(outputs, batch["y"])


def _make_batches(count: int = 6) -> list[dict[str, torch.Tensor]]:
    torch.manual_seed(0)
    return [{"x": torch.randn(2, 4), "y": torch.randn(2, 2)} for _ in range(count)]


def test_train_loop_and_resume(tmp_path: Path) -> None:
    model = _TinyModel()
    batches = _make_batches(6)
    cfg1 = TrainConfig(max_steps=2, grad_accum_steps=1, checkpoint_every=1, use_amp=False)
    res1 = train_loop(model, batches, _loss_fn, cfg1, checkpoint_dir=tmp_path, device=torch.device("cpu"))
    assert res1["steps_completed"] == 2
    assert (tmp_path / "latest.pt").exists()

    cfg2 = TrainConfig(max_steps=4, grad_accum_steps=1, checkpoint_every=2, use_amp=False)
    res2 = train_loop(model, batches, _loss_fn, cfg2, checkpoint_dir=tmp_path, device=torch.device("cpu"))
    assert res2["resumed_from"] == 2
    assert res2["steps_completed"] == 4


def test_evaluate_epoch_returns_loss_and_perplexity() -> None:
    model = _TinyModel()
    batches = _make_batches(3)
    metrics = evaluate_epoch(model, batches, _loss_fn, device=torch.device("cpu"))
    assert metrics["batches"] == 3.0
    assert metrics["eval_loss"] >= 0.0
    assert metrics["perplexity"] >= 1.0


def test_iterative_train_until_plateau_saves_best(tmp_path: Path) -> None:
    model = _TinyModel()
    train_batches = _make_batches(4)
    val_batches = _make_batches(2)
    cfg = TrainConfig(max_steps=2, grad_accum_steps=1, checkpoint_every=2, use_amp=False)
    res = iterative_train_until_plateau(
        model,
        train_batches,
        val_batches,
        _loss_fn,
        cfg,
        max_rounds=3,
        patience=2,
        checkpoint_dir=tmp_path,
        device=torch.device("cpu"),
    )
    assert res["rounds_run"] >= 1
    assert (tmp_path / "best.pt").exists()
