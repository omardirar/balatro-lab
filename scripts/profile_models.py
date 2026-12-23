"""Replay the same bounded development requests on local allowlisted models.

Only the response schema is graded. Replies are never executed or written into
research evidence. Use the real study ledger to measure subsequent playing gains.
"""

import argparse
import collections
import json
import statistics
import time

import httpx

from balatro_lab import ollama, records, store
from balatro_lab.autonomy import Direction
from balatro_lab.competition import digest
from balatro_lab.protocol import strict_loads
from balatro_lab.relay import Inference
from balatro_lab.scientist import Proposal, Review
from balatro_lab.studies import SCHEMAS


def freeze(limit):
    schemas = {s.__name__: s for s in (Direction, Proposal, Review, *SCHEMAS)}
    groups = collections.defaultdict(list)
    with store.read() as c:
        for row in c.execute(
            """select e.id,e.payload from events e left join jobs j on e.job=j.id
            where e.kind='prompt' and (e.job is null or (j.status in ('done','failed') and """
            + records.DEVELOPMENT
            + ")) order by e.id desc limit 2000"
        ):
            payload = json.loads(row["payload"])
            req = payload.get("request", {})
            title = (req.get("format") or {}).get("title")
            if title not in schemas or (row["id"] and not req.get("messages")):
                continue
            if req["format"] != schemas[title].model_json_schema():
                continue
            checked = Inference.model_validate(req).allowed()
            bucket = title + ("-repair" if payload.get("attempt") else "")
            if len(groups[bucket]) < limit:
                groups[bucket].append((row["id"], schemas[title], checked))
    frozen = []
    while groups and len(frozen) < limit:
        for k in sorted(groups):
            frozen.append(groups[k].pop(0))
            if not groups[k]:
                del groups[k]
            if len(frozen) == limit:
                break
    if not frozen:
        raise ValueError("No compatible development prompts in this ledger")
    return frozen


def run(models, limit, warm):
    requests = freeze(limit)
    print(
        json.dumps(
            {
                "request_ids": [i for i, _, _ in requests],
                "suite": digest([r for _, _, r in requests]),
                "warm": warm,
            }
        ),
        flush=True,
    )
    for model in models:
        by_role = collections.defaultdict(list)
        with ollama.local_client(180) as client:
            version = ollama.model_digest(client, model)
            for index, (event, schema, request) in enumerate(requests):
                role = ollama.role_for(schema)
                body = request | {
                    "model": model,
                    "keep_alive": 45 if warm and index + 1 < len(requests) else 0,
                }
                start = time.monotonic()
                try:
                    raw = ollama.complete(client, body)
                    parsed = schema.model_validate(strict_loads(raw))
                    result = {
                        "valid": True,
                        "output_digest": digest(parsed.model_dump()),
                    }
                except (ValueError, TypeError, KeyError, httpx.HTTPError) as exc:
                    result = {"valid": False, "failure": type(exc).__name__}
                by_role[role].append(
                    result | {"seconds": time.monotonic() - start, "id": event}
                )
        for role, rows in by_role.items():
            fingerprints = [r["output_digest"] for r in rows if r["valid"]]
            print(
                json.dumps(
                    {
                        "model": model,
                        "digest": version,
                        "role": role,
                        "attempts": len(rows),
                        "schema_valid": len(fingerprints),
                        "duplicate_outputs": len(fingerprints) - len(set(fingerprints)),
                        "median_seconds": statistics.median(r["seconds"] for r in rows),
                        "requests": rows,
                    }
                ),
                flush=True,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", action="append", choices=ollama.MODELS)
    parser.add_argument(
        "--limit", type=int, choices=range(1, 51), metavar="COUNT", default=40
    )
    parser.add_argument("--warm", action="store_true")
    args = parser.parse_args()
    run(args.model or [ollama.MODEL], args.limit, args.warm)
