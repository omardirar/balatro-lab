"""Small arithmetic interpreter. No eval, arbitrary calls, attributes, indexing or bindings."""

import ast
import operator
from functools import lru_cache

NAMES = {"ante", "cash", "jokers", "hands", "discards"}
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul}


@lru_cache(128)
def parse(text):
    if (
        not 1 <= len(text) <= 80
        or not text.isascii()
        or "#" in text
        or not text.isprintable()
    ):
        raise ValueError("Invalid expression characters or length")
    try:
        body = ast.parse(text.strip(), mode="eval").body
    except SyntaxError as exc:
        raise ValueError("Invalid rule expression") from exc
    if sum(1 for _ in ast.walk(body)) > 32:
        raise ValueError("Rule too complex")
    compute(body, dict.fromkeys(NAMES, 0))
    return body


def compute(node, values):
    if isinstance(node, ast.Name) and node.id in NAMES:
        return values[node.id]
    if (
        isinstance(node, ast.Constant)
        and type(node.value) in (int, float)
        and abs(node.value) <= 20
    ):
        return node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -compute(node.operand, values)
    if isinstance(node, ast.BinOp) and type(node.op) in OPS:
        return OPS[type(node.op)](
            compute(node.left, values), compute(node.right, values)
        )
    if (
        isinstance(node, ast.BinOp)
        and isinstance(node.op, ast.Div)
        and isinstance(node.right, ast.Constant)
        and type(node.right.value) in (int, float)
        and 0.05 <= node.right.value <= 20
    ):
        return compute(node.left, values) / node.right.value
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in {"min", "max"}
        and len(node.args) == 2
        and not node.keywords
    ):
        op = min if node.func.id == "min" else max
        return op(compute(node.args[0], values), compute(node.args[1], values))
    raise ValueError(
        "Only ante, cash, jokers, hands, discards, constants up to 20, + - *, / by a positive numeric constant from 0.05 to 20, binary min/max"
    )


def scale(text, g):
    value = compute(
        parse(text),
        {
            "ante": g.ante,
            "cash": g.dollars,
            "jokers": len(g.jokers),
            "hands": g.hands_left,
            "discards": g.discards_left,
        },
    )
    return min(5, max(-5, value))
