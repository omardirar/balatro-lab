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
        values = target if isinstance(target, list) else [target] * len(xs)
        if len(values) != len(xs) or any(
            type(v) not in (int, float) or not 0 <= v <= 1 for v in values
        ):
            raise ValueError("Invalid value label")
        for x in xs:
            if width is None and isinstance(x, list):
                width = len(x)
            if (
                not isinstance(x, list)
                or len(x) != width
                or width not in (10, 49, FEATURES)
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
        tie = hashlib.sha256(f"{job}/{cell}".encode()).hexdigest()
        if row is None:
            return (0, 0.0, tie)
        strength = (
            row["win_rate"] if spec.objective == "gold" else row["mean_ante"] / 16
        )
        width = row["ci95"][1] - row["ci95"][0]
        return (1, strength - width, tie)

    roster = cells * 2 + sorted(cells, key=priority)[:30]
    # Reserve a distinct training-only draw for each game, breaking cold-start ties by job.
    games = []
    seen = set()
    for index, (deck, stake) in enumerate(roster):
        salt = 0
        while True:
            seed = (
                "T"
                + hashlib.sha256(
                    f"selfplay-v2/{job}/{deck}/{stake}/{index}/{salt}".encode()
                )
                .hexdigest()[:7]
                .upper()
            )
            if seed not in seen:
                break
            salt += 1
        seen.add(seed)
        games.append((deck, stake, seed))
    record_once(job, "training_roster", games=games)
    return games


def dataset(job, spec, teacher):
    path = HOME / f"train-{job}.json"
    previous = events(job, "dataset", 1)
    if previous:
        return validate_rows(
            json.loads(read_verified(HOME, job, previous[0]["payload"], model=False))
        )
    # Commit verified examples with their game so a restart can skip completed work.
    recorded = {
        (game["deck"], game["stake"], game["seed"]): e["payload"]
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

    def lookup(item):
        sp, seed = item[:2]
        return recorded.get((sp.deck, sp.stake, seed), {})

    validation = []
    missing = [item for item in items if "choices" not in lookup(item)]
    fresh = iter(batch(spec, missing))
    for i, item in enumerate(items):
        cached = lookup(item)
        if "choices" in cached:
            game, choices = cached["game"], cached["choices"]
        else:
            game, choices = next(fresh)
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
        # The entire game is either training or validation. The first pass
        # through every configuration always remains in training.
        if spec.universal and i >= len(DECKS) * 8 and (i + job) % 5 == 0:
            validation.append([len(rows), len(choices)])
        for choice in choices:
            xs, label = choice[:2]
            # Counterfactual targets describe the chosen continuation, never
            # assign a realised win to actions the behaviour policy did not take.
            rows.append((xs, label, choice[2] if len(choice) == 3 else target))
        key = (game["deck"], game["stake"], game["seed"])
        if key not in recorded:
            log(
                job,
                "selfplay",
                game=game,
                choices=choices,
                progress=(i + 1) / len(items),
            )
        elif json.loads(json.dumps(game)) != recorded[key]["game"]:
            raise ValueError("Interrupted self-play changed during recovery")
    if next(fresh, None) is not None:
        raise ValueError("Unexpected self-play output")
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
        validation=validation,
        decisions=len(rows),
        games=len(items),
        configurations=len({(sp.deck, sp.stake) for sp, *_ in items}),
    )
    return rows


def model_input(job):
    record = events(job, "model", 1)[0]["payload"]
    return base64.b64encode(read_verified(HOME, job, record)).decode()


def grouped_split(rows, groups):
    indices = {i for start, n in groups for i in range(start, start + n)}
    if not indices:
        return rows, []
    if min(indices) < 0 or max(indices) >= len(rows) or len(indices) == len(rows):
        raise ValueError("Invalid game-level validation split")
    return (
        [row for i, row in enumerate(rows) if i not in indices],
        [row for i, row in enumerate(rows) if i in indices],
    )


def train(job, spec, teacher):
    rows = dataset(job, spec, teacher)
    meta = events(job, "dataset", 1)[0]["payload"]
    rows, validation = grouped_split(rows, meta.get("validation", []))
    checkpoints = events(job, "checkpoint", 1)
    start = 0
    saved = None
    if checkpoints:
        row = checkpoints[0]["payload"]
        saved = base64.b64encode(read_verified(HOME, job, row)).decode()
        start = row["epoch"]
        if start < spec.epochs:
            log(job, "resumed", epoch=start)
    request = {
        "rows": rows,
        "validation": validation,
        "spec": spec.model_dump(),
        "saved": saved,
        "start": start,
    }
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
            accuracy = entry.get("validation_accuracy")
            if validation and (
                type(accuracy) not in (int, float) or not 0 <= accuracy <= 1
            ):
                raise ValueError("Invalid grouped validation result")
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
                validation_accuracy=accuracy,
                validation_rows=len(validation),
                training_rows=len(rows),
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


def fit(spec, rows, start, saved, validation=None):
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
    dense = all(isinstance(row[2], list) for row in rows)
    if dense:
        z = torch.tensor(
            [values + [0.0] * (width - len(values)) for _, _, values in rows],
            dtype=torch.float32,
            device=device,
        )
    else:
        z = torch.tensor(
            [target for _, _, target in rows], dtype=torch.float32, device=device
        )
    valid = torch.arange(width, device=device)[None, :] < lengths[:, None]
    if validation:
        validate_rows(validation)
        val_width = max(len(xs) for xs, _, _ in validation)
        val_x = torch.tensor(
            [
                xs + [[0.0] * features] * (val_width - len(xs))
                for xs, _, _ in validation
            ],
            dtype=torch.float32,
            device=device,
        )
        val_y = torch.tensor([choice for _, choice, _ in validation], device=device)
        val_mask = (
            torch.arange(val_width, device=device)[None, :]
            < torch.tensor([len(xs) for xs, _, _ in validation], device=device)[:, None]
        )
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
        if dense:
            value = F.binary_cross_entropy_with_logits(output[:, :, 1][valid], z[valid])
        else:
            value = F.binary_cross_entropy_with_logits(values, z)
        opt.zero_grad()
        (policy + value).backward()
        opt.step()
        accuracy = None
        if validation:
            with torch.inference_mode():
                out = net(val_x)
                pi = out[:, :, 0].masked_fill(~val_mask, -1e9).softmax(1)
                v = out[:, :, 1].sigmoid()
                mode = spec.training.inference
                scores = pi if mode == "policy" else v if mode == "value" else pi + v
                accuracy = (
                    (scores.masked_fill(~val_mask, -1e9).argmax(1) == val_y)
                    .float()
                    .mean()
                    .item()
                )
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
            "validation_accuracy": accuracy,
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
        if any(len(row) not in (10, 49, width, FEATURES) for row in rows):
            raise ValueError("Unexpected prediction feature width")
        features = [(row + [0] * width)[:width] for row in rows]
        output = net(torch.tensor(features, dtype=torch.float32))
        mode = checkpoint.get("training", {}).get("inference", "combined")
        policy = output[:, 0].softmax(0)
        value = output[:, 1].sigmoid()
        return (
            policy if mode == "policy" else value if mode == "value" else policy + value
        ).tolist()

    score.shops = checkpoint.get("training", {}).get("target") == "continuation"
    return score


def score_model(job, rows):
    from .containment import single

    return single("score", {"weights": model_input(job), "rows": rows})
