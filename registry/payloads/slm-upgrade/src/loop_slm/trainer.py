"""Resumable, mixed-precision training and evaluation loop for Loop SLM."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

import torch
from torch import nn

from loop_slm.checkpointing import load_checkpoint, save_checkpoint


@dataclass(frozen=True)
class TrainConfig:
    """Configuration for memory-efficient, resumable SLM training."""

    max_steps: int = 100
    grad_accum_steps: int = 1
    max_grad_norm: float = 1.0
    learning_rate: float = 3e-4
    use_amp: bool = True
    amp_dtype: str = "bf16"
    compile_model: bool = False
    checkpoint_every: int = 25


def resolve_amp_dtype(dtype_name: str, device: torch.device) -> torch.dtype | None:
    """Return a supported autocast dtype for the target device, or None."""
    if device.type != "cuda":
        return None
    if dtype_name == "bf16" and torch.cuda.is_bf16_supported():
        return torch.bfloat16
    if dtype_name in ("fp16", "bf16"):
        return torch.float16
    return None


def maybe_compile(model: nn.Module, enabled: bool) -> nn.Module:
    """Compile model with torch.compile when requested and supported."""
    if not enabled or not hasattr(torch, "compile"):
        return model
    try:
        return torch.compile(model)  # type: ignore[return-value]
    except Exception:
        return model


@torch.inference_mode()
def evaluate_epoch(
    model: nn.Module,
    batches: Iterable[dict[str, torch.Tensor]],
    loss_fn: Callable[[Any, dict[str, torch.Tensor]], torch.Tensor],
    device: torch.device,
) -> dict[str, float]:
    """Evaluate model over batches in inference_mode and return loss/perplexity."""
    was_training = model.training
    model.eval()
    total_loss = 0.0
    count = 0
    for batch in batches:
        moved = {k: v.to(device, non_blocking=True) for k, v in batch.items()}
        outputs = model(**moved) if "input_ids" in moved else model(moved["x"])
        loss = loss_fn(outputs, moved)
        total_loss += float(loss.detach().item())
        count += 1
    if was_training:
        model.train()
    mean_loss = total_loss / max(1, count)
    perplexity = float(torch.exp(torch.tensor(min(mean_loss, 20.0))).item())
    return {"eval_loss": mean_loss, "perplexity": perplexity, "batches": float(count)}


def train_loop(
    model: nn.Module,
    batches: Iterable[dict[str, torch.Tensor]],
    loss_fn: Callable[[Any, dict[str, torch.Tensor]], torch.Tensor],
    config: TrainConfig,
    checkpoint_dir: str | Path | None = None,
    device: torch.device | None = None,
    optimizer: torch.optim.Optimizer | None = None,
) -> dict[str, Any]:
    """Run a resumable, AMP-capable training loop with gradient accumulation."""
    target_device = device or torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = maybe_compile(model.to(target_device), config.compile_model)
    model.train()

    optimizer = optimizer or torch.optim.AdamW(model.parameters(), lr=config.learning_rate)
    amp_dtype = resolve_amp_dtype(config.amp_dtype, target_device) if config.use_amp else None
    use_scaler = amp_dtype == torch.float16
    scaler = torch.amp.GradScaler("cuda", enabled=use_scaler) if target_device.type == "cuda" else None

    start_step = 0
    ckpt_path = Path(checkpoint_dir) / "latest.pt" if checkpoint_dir else None
    if ckpt_path and ckpt_path.exists():
        state = load_checkpoint(ckpt_path, model=model, optimizer=optimizer)
        start_step = int(state.get("global_step", 0))

    step = start_step
    last_loss = 0.0
    optimizer.zero_grad(set_to_none=True)

    for idx, batch in enumerate(batches):
        if step >= config.max_steps:
            break
        moved = {k: v.to(target_device, non_blocking=True) for k, v in batch.items()}
        with torch.amp.autocast(
            device_type=target_device.type,
            dtype=amp_dtype,
            enabled=amp_dtype is not None,
        ):
            outputs = model(**moved) if "input_ids" in moved else model(moved["x"])
            loss = loss_fn(outputs, moved) / max(1, config.grad_accum_steps)

        if scaler is not None and use_scaler:
            scaler.scale(loss).backward()
        else:
            loss.backward()

        last_loss = float(loss.detach().item()) * max(1, config.grad_accum_steps)

        if (idx + 1) % max(1, config.grad_accum_steps) == 0:
            if scaler is not None and use_scaler:
                scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(model.parameters(), config.max_grad_norm)
            if scaler is not None and use_scaler:
                scaler.step(optimizer)
                scaler.update()
            else:
                optimizer.step()
            optimizer.zero_grad(set_to_none=True)
            step += 1

            if ckpt_path and config.checkpoint_every > 0 and step % config.checkpoint_every == 0:
                save_checkpoint(ckpt_path, model=model, optimizer=optimizer, global_step=step)

    if ckpt_path and step > start_step:
        save_checkpoint(ckpt_path, model=model, optimizer=optimizer, global_step=step)

    return {"steps_completed": step, "resumed_from": start_step, "last_loss": last_loss}


def iterative_train_until_plateau(
    model: nn.Module,
    train_batches: Iterable[dict[str, torch.Tensor]],
    val_batches: Iterable[dict[str, torch.Tensor]],
    loss_fn: Callable[[Any, dict[str, torch.Tensor]], torch.Tensor],
    config: TrainConfig,
    max_rounds: int = 5,
    patience: int = 2,
    checkpoint_dir: str | Path | None = None,
    device: torch.device | None = None,
) -> dict[str, Any]:
    """Train in rounds, evaluating on held-out validation and stopping on plateau."""
    target_device = device or torch.device("cuda" if torch.cuda.is_available() else "cpu")
    best_val_loss = float("inf")
    stale_rounds = 0
    history: list[dict[str, float]] = []
    best_model_state: dict[str, torch.Tensor] | None = None
    optimizer = torch.optim.AdamW(model.parameters(), lr=config.learning_rate)

    for round_idx in range(1, max_rounds + 1):
        round_cfg = TrainConfig(
            max_steps=config.max_steps * round_idx,
            grad_accum_steps=config.grad_accum_steps,
            max_grad_norm=config.max_grad_norm,
            learning_rate=config.learning_rate,
            use_amp=config.use_amp,
            amp_dtype=config.amp_dtype,
            compile_model=config.compile_model,
            checkpoint_every=config.checkpoint_every,
        )
        train_result = train_loop(
            model,
            train_batches,
            loss_fn,
            round_cfg,
            checkpoint_dir=checkpoint_dir,
            device=target_device,
            optimizer=optimizer,
        )
        val_metrics = evaluate_epoch(model, val_batches, loss_fn, device=target_device)
        val_loss = val_metrics["eval_loss"]
        history.append({"round": float(round_idx), "eval_loss": val_loss, "perplexity": val_metrics["perplexity"]})

        if val_loss < best_val_loss:
            best_val_loss = val_loss
            stale_rounds = 0
            best_model_state = {name: tensor.detach().clone() for name, tensor in model.state_dict().items()}
            if checkpoint_dir:
                save_checkpoint(
                    Path(checkpoint_dir) / "best.pt",
                    model=model,
                    optimizer=optimizer,
                    global_step=int(train_result["steps_completed"]),
                )
        else:
            stale_rounds += 1
            if stale_rounds >= patience:
                break

    if best_model_state is not None:
        model.load_state_dict(best_model_state)

    return {
        "rounds_run": len(history),
        "best_val_loss": best_val_loss,
        "stopped_early": stale_rounds >= patience,
        "history": history,
    }
