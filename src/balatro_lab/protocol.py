"""Bounded JSON. Ambiguous objects and non-finite measurements are invalid."""

import json
import math


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return result


def _float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Non-finite JSON number")
    return number


def strict_loads(raw):
    try:
        return json.loads(
            raw, object_pairs_hook=_object, parse_float=_float, parse_constant=_float
        )
    except RecursionError as exc:
        raise ValueError("JSON too deeply nested") from exc
