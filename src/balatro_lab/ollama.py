"""Only local, typed inference. The model never receives a shell or an arbitrary URL."""

import httpx
from pydantic import ValidationError

from .store import log

MODEL = "qwen3.5:9b"


def ask(job, prompt, schema, validate=None):
    with httpx.Client(
        base_url="http://127.0.0.1:11434", trust_env=False, timeout=180
    ) as client:
        tags = client.get("/api/tags").raise_for_status().json()["models"]
        digest = next(m["digest"] for m in tags if m["name"] == MODEL)
        body = {
            "model": MODEL,
            "stream": False,
            "think": False,
            "keep_alive": 0,
            "format": schema.model_json_schema(),
            "options": {
                "seed": 41,
                "temperature": 0,
                "num_ctx": 8192,
                "num_predict": 900,
            },
            "messages": [{"role": "user", "content": prompt}],
        }
        for attempt in range(3):
            log(job, "prompt", digest=digest, request=body)
            reply = client.post("/api/chat", json=body).raise_for_status().json()
            raw = reply["message"]["content"]
            log(job, "reply", text=raw)
            try:
                obj = schema.model_validate_json(raw)
                if validate:
                    validate(obj)
                return obj
            except ValueError as exc:
                if attempt == 2:
                    raise
                feedback = str(
                    exc.errors(include_url=False, include_context=False)
                    if isinstance(exc, ValidationError)
                    else exc
                )[:1000]
                body["messages"].extend(
                    [
                        {"role": "assistant", "content": raw},
                        {
                            "role": "user",
                            "content": f"Correct the response. Validation errors {feedback}. Use formula 1 as a string if unsure.",
                        },
                    ]
                )
