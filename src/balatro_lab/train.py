"""Distil search choices and estimate terminal outcomes. Never train on evaluation traces."""

import hashlib
import json
import time
from functools import lru_cache

from .evaluate import batch, seeds
from .store import HOME, events, log


def network():
    from torch import nn

    return nn.Sequential(
        nn.Linear(10, 48), nn.SiLU(), nn.Linear(48, 32), nn.SiLU(), nn.Linear(32, 2)
    )


def dataset(job, spec, teacher):
    path = HOME / f"train-{job}.json"
    if not path.exists():
        seedset = seeds("training", spec.games)
        items = [(spec, s, teacher, None, True) for s in seedset]
        rows = []
        for i, (game, choices) in enumerate(batch(spec, items)):
            target = (
                float(game["won"])
                if spec.objective == "gold"
                else min(1, game["ante"] / 16)
            )
            rows.extend((xs, label, target) for xs, label in choices)
            log(job, "selfplay", game=game, progress=(i + 1) / spec.games)
        tmp = path.with_suffix(".part")
        tmp.write_text(json.dumps(rows))
        tmp.replace(path)
    content = path.read_bytes()
    rows = json.loads(content)
    log(
        job,
        "dataset",
        name=path.name,
        sha256=hashlib.sha256(content).hexdigest(),
        decisions=len(rows),
    )
    return rows


def load_checkpoint(row, device):
    import torch

    path = HOME / row["name"]
    if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
        raise ValueError("Damaged checkpoint")
    return torch.load(path, map_location=device, weights_only=True)


def train(job, spec, teacher):
    rows = dataset(job, spec, teacher)
    import torch
    from torch.nn import functional as F

    torch.set_num_threads(2)
    torch.manual_seed(17)
    device = spec.device
    if device == "auto":
        device = (
            "cuda"
            if torch.cuda.is_available() and torch.cuda.mem_get_info()[0] > 2**30 * 3
            else "cpu"
        )
    if device == "cuda":
        torch.cuda.set_per_process_memory_fraction(0.20)
    net = network().to(device)
    opt = torch.optim.AdamW(net.parameters(), lr=spec.lr)
    start = 0
    checkpoints = events(job, "checkpoint", 1)
    if checkpoints:
        saved = load_checkpoint(checkpoints[0]["payload"], device)
        net.load_state_dict(saved["weights"])
        opt.load_state_dict(saved["optimizer"])
        start = saved["epoch"]
        log(job, "resumed", epoch=start)
    lengths = torch.tensor([len(x) for x, _, _ in rows], device=device)
    width = int(lengths.max())
    x = torch.tensor(
        [xs + [[0.0] * 10] * (width - len(xs)) for xs, _, _ in rows], device=device
    )
    y = torch.tensor([choice for _, choice, _ in rows], device=device)
    z = torch.tensor([target for _, _, target in rows], device=device)
    valid = torch.arange(width, device=device)[None, :] < lengths[:, None]
    for epoch in range(start + 1, spec.epochs + 1):
        output = net(x)
        logits = output[:, :, 0].masked_fill(~valid, -1e9)
        values = output[:, :, 1][torch.arange(len(rows), device=device), y]
        policy = F.cross_entropy(logits, y)
        value = F.binary_cross_entropy_with_logits(values, z)
        opt.zero_grad()
        (policy + value).backward()
        opt.step()
        path = HOME / f"model-{job}-{epoch}-{time.time_ns()}.pt"
        tmp = path.with_suffix(".part")
        torch.save(
            {
                "weights": net.state_dict(),
                "optimizer": opt.state_dict(),
                "epoch": epoch,
            },
            tmp,
        )
        tmp.replace(path)
        log(
            job,
            "checkpoint",
            name=path.name,
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            device=device,
            epoch=epoch,
            policy=policy.item(),
            value=value.item(),
            progress=epoch / spec.epochs,
        )
    if not events(job, "model", 1):
        log(
            job,
            "model",
            objective=spec.objective,
            teacher=teacher.model_dump(),
            **events(job, "checkpoint", 1)[0]["payload"],
        )
    return job


@lru_cache(4)
def predictor(job):
    import torch

    torch.set_num_threads(1)
    net = network()
    net.load_state_dict(
        load_checkpoint(events(job, "model", 1)[0]["payload"], "cpu")["weights"]
    )
    net.eval()

    @torch.inference_mode()
    def score(rows):
        output = net(torch.tensor(rows, dtype=torch.float32))
        return (output[:, 0].softmax(0) + output[:, 1].sigmoid()).tolist()

    return score
