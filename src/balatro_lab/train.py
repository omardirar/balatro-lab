"""Host-controlled inputs and publication. Deserialization and fitting run in the sandbox."""

import base64
import hashlib
import io
import json
import math
import time
from functools import lru_cache
from pathlib import Path

from .artifacts import MAX_DATA, MAX_MODEL, publish, read_verified, sha
from .containment import GPU_NODES, invoke
from .context import DECKS, FEATURES
from .evaluate import batch, seeds
from .store import HOME, events, log, read, record_once


def network(width=10, architecture="shared", representation="full"):
    from torch import nn

    if width == 10:
        return nn.Sequential(
            nn.Linear(10, 48), nn.SiLU(), nn.Linear(48, 32), nn.SiLU(), nn.Linear(32, 2)
        )

    class ContextualNetwork(nn.Module):
        def __init__(self):
            super().__init__()
            self.deck = nn.Embedding(len(DECKS), 8)
            self.stake = nn.Embedding(8, 4)
            self.adapters = (
                nn.Embedding(len(DECKS), 24) if architecture == "adapters" else None
            )
            if self.adapters is not None:
                nn.init.zeros_(self.adapters.weight)
            self.layers = nn.Sequential(
                nn.Linear(width + 10, 64),
                nn.SiLU(),
                nn.Linear(64, 32),
                nn.SiLU(),
                nn.Linear(32, 2),
            )

        def forward(self, rows):
            import torch

            if representation == "mechanics":
                rows = rows.clone()
                rows[..., 31:] = 0
            deck = self.deck(rows[..., 10].long())
            stake = self.stake(rows[..., 11].long())
            combined = torch.cat((rows[..., :10], deck, stake, rows[..., 12:]), dim=-1)
            output = self.layers(combined)
            if self.adapters is not None:
                import math

                residual = self.adapters(rows[..., 10].long()).reshape(
                    *rows.shape[:-1], 12, 2
                )
                output = output + (residual * combined[..., :12, None]).sum(
                    -2
                ) / math.sqrt(12)
            return output

    return ContextualNetwork()


def validate_rows(rows):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 230400:
        raise ValueError("Invalid training rows")
    width = None
    for xs, label, target in rows:
        if (
            not isinstance(xs, list)
            or not 1 <= len(xs) <= 9
            or type(label) is not int
            or not 0 <= label < len(xs)
        ):
            raise ValueError("Invalid training choices")
        if type(target) not in (int, float) or not 0 <= target <= 1:
            raise ValueError("Invalid value label")
        for x in xs:
            if width is None and isinstance(x, list):
                width = len(x)
            if (
                not isinstance(x, list)
                or len(x) != width
                or width not in (10, FEATURES)
                or any(
                    type(v) not in (float, int) or not math.isfinite(v) or abs(v) > 1e12
                    for v in x
                )
            ):
                raise ValueError("Invalid training features")
            if width == FEATURES and (
                x[10] not in range(len(DECKS)) or x[11] not in range(8)
            ):
                raise ValueError("Invalid configuration features")
    return rows


def training_roster(job, spec):
    if not spec.universal:
        return [(spec.deck, spec.stake, seed) for seed in seeds("training", spec.games)]
    previous = events(job, "training_roster", 1)
    if previous:
        return previous[0]["payload"]["games"]

    from .records import completed

    with read() as db:
        latest = {}
        for row in completed(db, spec.objective, development_only=True):
            latest.setdefault((row["deck"], row["stake"]), row)

    cells = [(deck, stake) for deck in DECKS for stake in range(1, 9)]

    def priority(cell):
        row = latest.get(cell)
        if row is None:
            return (0, 0.0, cell)
        strength = (
            row["win_rate"] if spec.objective == "gold" else row["mean_ante"] / 16
        )
        width = row["ci95"][1] - row["ci95"][0]
        return (1, strength - width, cell)

    seedset = [
        "T"
        + hashlib.sha256(f"universal-selfplay-v1/{job}/{i}".encode())
        .hexdigest()[:7]
        .upper()
        for i in range(3)
    ]
    games = [(deck, stake, seed) for deck, stake in cells for seed in seedset[:2]]
    games.extend(
        (deck, stake, seedset[2]) for deck, stake in sorted(cells, key=priority)[:30]
    )
    record_once(job, "training_roster", games=games)
    return games


def dataset(job, spec, teacher):
    path = HOME / f"train-{job}.json"
    previous = events(job, "dataset", 1)
    if previous:
        return validate_rows(
            json.loads(read_verified(HOME, job, previous[0]["payload"], model=False))
        )
    # Reproduce interrupted data generation, but never re-append completed games.
    recorded = {
        (game["deck"], game["stake"], game["seed"]): game
        for e in events(job, "selfplay", 512)
        for game in (e["payload"]["game"],)
    }
    items = [
        (
            spec.model_copy(update={"deck": deck, "stake": stake}),
            seed,
            teacher,
            None,
            True,
        )
        for deck, stake, seed in training_roster(job, spec)
    ]
    rows = []
    for i, (game, choices) in enumerate(batch(spec, items)):
        target = (
            float(game["won"])
            if spec.objective == "gold"
            else min(1, game["ante"] / 16)
        )
        if spec.training.target == "progress":
            auxiliary = (
                min(1, max(0, game["ante"] - 1) / 8)
                if spec.objective == "gold"
                else min(1, math.log1p(game["total"]) / 30)
            )
            target = 0.75 * target + 0.25 * auxiliary
        if spec.universal and len(choices) > 12:
            choices = [choices[j * (len(choices) - 1) // 11] for j in range(12)]
        rows.extend((xs, label, target) for xs, label in choices)
        key = (game["deck"], game["stake"], game["seed"])
        if key not in recorded:
            log(job, "selfplay", game=game, progress=(i + 1) / len(items))
        elif json.loads(json.dumps(game)) != recorded[key]:
            raise ValueError("Interrupted self-play changed during recovery")
    validate_rows(rows)
    content = json.dumps(rows, allow_nan=False, separators=(",", ":")).encode()
    if len(content) > MAX_DATA:
        raise ValueError("Dataset exceeds budget")
    if path.exists():
        read_verified(
            HOME, job, {"name": path.name, "sha256": sha(content)}, model=False
        )
    else:
        publish(path, content)
    log(
        job,
        "dataset",
        name=path.name,
        sha256=sha(content),
        decisions=len(rows),
        games=len(items),
        configurations=len({(sp.deck, sp.stake) for sp, *_ in items}),
    )
    return rows


def model_input(job):
    record = events(job, "model", 1)[0]["payload"]
    return base64.b64encode(read_verified(HOME, job, record)).decode()


def train(job, spec, teacher):
    rows = dataset(job, spec, teacher)
    checkpoints = events(job, "checkpoint", 1)
    start = 0
    saved = None
    if checkpoints:
        row = checkpoints[0]["payload"]
        saved = base64.b64encode(read_verified(HOME, job, row)).decode()
        start = row["epoch"]
        if start < spec.epochs:
            log(job, "resumed", epoch=start)
    request = {"rows": rows, "spec": spec.model_dump(), "saved": saved, "start": start}
    if start < spec.epochs:
        gpu = spec.device == "cuda" or (
            spec.device == "auto"
            and all((Path("/dev") / p).exists() for p in GPU_NODES)
        )
        for entry in invoke("fit", request, gpu=gpu):
            epoch = entry["epoch"]
            if type(epoch) is not int or epoch != start + 1 or epoch > spec.epochs:
                raise ValueError("Bad epoch sequence")
            device = entry["device"]
            if device not in ("cpu", "cuda") or spec.device not in ("auto", device):
                raise ValueError("Unexpected device")
            losses = [entry["policy"], entry["value"]]
            if not all(
                type(x) is float and math.isfinite(x) and x >= 0 for x in losses
            ):
                raise ValueError("Invalid losses")
            raw = base64.b64decode(entry["weights"], validate=True)
            if not 0 < len(raw) <= MAX_MODEL:
                raise ValueError("Invalid checkpoint size")
            path = HOME / f"model-{job}-{epoch}-{time.time_ns()}.pt"
            publish(path, raw)
            log(
                job,
                "checkpoint",
                name=path.name,
                sha256=sha(raw),
                device=device,
                epoch=epoch,
                policy=losses[0],
                value=losses[1],
                progress=epoch / spec.epochs,
            )
            start = epoch
    if start != spec.epochs:
        raise RuntimeError("Incomplete training run")
    if not events(job, "model", 1):
        log(
            job,
            "model",
            objective=spec.objective,
            architecture=spec.architecture,
            training=spec.training.model_dump(),
            teacher=teacher.model_dump(),
            **events(job, "checkpoint", 1)[0]["payload"],
        )
    return job


def load_checkpoint(raw, device):
    import torch

    return torch.load(
        io.BytesIO(base64.b64decode(raw, validate=True)),
        map_location=device,
        weights_only=True,
    )


def fit(spec, rows, start, saved):
    """Executed by compute.py only. The host does not load a candidate checkpoint."""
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
    validate_rows(rows)
    features = len(rows[0][0][0])
    net = network(features, spec.architecture, spec.training.representation).to(device)
    opt = torch.optim.AdamW(net.parameters(), lr=spec.lr)
    if saved:
        checkpoint = load_checkpoint(saved, device)
        if checkpoint["epoch"] != start:
            raise ValueError("Mismatched checkpoint epoch")
        net.load_state_dict(checkpoint["weights"])
        opt.load_state_dict(checkpoint["optimizer"])
    lengths = torch.tensor([len(x) for x, _, _ in rows], device=device)
    width = int(lengths.max())
    x = torch.tensor(
        [xs + [[0.0] * features] * (width - len(xs)) for xs, _, _ in rows],
        device=device,
    )
    y = torch.tensor([choice for _, choice, _ in rows], device=device)
    z = torch.tensor([target for _, _, target in rows], device=device)
    valid = torch.arange(width, device=device)[None, :] < lengths[:, None]
    for epoch in range(start + 1, spec.epochs + 1):
        output = net(x)
        logits = output[:, :, 0].masked_fill(~valid, -1e9)
        values = output[:, :, 1][torch.arange(len(rows), device=device), y]
        if spec.training.loss == "ranking":
            chosen = logits.gather(1, y[:, None])
            competitors = valid & (
                torch.arange(width, device=device)[None, :] != y[:, None]
            )
            policy = F.softplus(logits - chosen).masked_fill(
                ~competitors, 0
            ).sum() / competitors.sum().clamp_min(1)
        else:
            policy = F.cross_entropy(logits, y)
        value = F.binary_cross_entropy_with_logits(values, z)
        opt.zero_grad()
        (policy + value).backward()
        opt.step()
        tmp = io.BytesIO()
        torch.save(
            {
                "weights": net.state_dict(),
                "optimizer": opt.state_dict(),
                "epoch": epoch,
                "features": features,
                "architecture": spec.architecture,
                "training": spec.training.model_dump(),
            },
            tmp,
        )
        yield {
            "weights": base64.b64encode(tmp.getvalue()).decode(),
            "device": device,
            "epoch": epoch,
            "policy": policy.item(),
            "value": value.item(),
        }


# Populated only within the disposable compute process, before its CPU pool forks.
INPUT_MODELS = {}


@lru_cache(4)
def predictor(job):
    import torch

    torch.set_num_threads(1)
    checkpoint = load_checkpoint(INPUT_MODELS[job], "cpu")
    width = checkpoint.get("features", 10)
    net = network(
        width,
        checkpoint.get("architecture", "shared"),
        checkpoint.get("training", {}).get("representation", "full"),
    )
    net.load_state_dict(checkpoint["weights"])
    net.eval()

    @torch.inference_mode()
    def score(rows):
        if any(len(row) not in (10, width, FEATURES) for row in rows):
            raise ValueError("Unexpected prediction feature width")
        features = [(row + [0] * width)[:width] for row in rows]
        output = net(torch.tensor(features, dtype=torch.float32))
        return (output[:, 0].softmax(0) + output[:, 1].sigmoid()).tolist()

    return score


def score_model(job, rows):
    from .containment import single

    return single("score", {"weights": model_input(job), "rows": rows})
