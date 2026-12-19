"""Entry point exclusively inside the disposable compute namespace."""

import base64
import ctypes as ct
import json
import math
import sys
from pathlib import Path


def lua(code):
    lib = ct.CDLL("liblua5.1.so.5.1")
    lib.luaL_newstate.restype = ct.c_void_p
    state = ct.c_void_p(lib.luaL_newstate())
    lib.luaL_openlibs(state)
    lib.lua_tonumber.restype = ct.c_double
    lib.lua_tolstring.restype = ct.c_char_p

    def run(script, outputs):
        if lib.luaL_loadstring(state, script.encode()) or lib.lua_pcall(
            state, 0, outputs, 0
        ):
            raise ValueError(lib.lua_tolstring(state, -1, None))

    run(code, 0)

    def literal(v):
        if v is None:
            return "nil"
        if isinstance(v, dict):
            return (
                "{"
                + ",".join(
                    "[" + literal(str(k)) + "]=" + literal(x) for k, x in v.items()
                )
                + "}"
            )
        if isinstance(v, list):
            return "{" + ",".join(map(literal, v)) + "}"
        if isinstance(v, str):
            return '"' + "".join(f"\\{b:03}" for b in v.encode()) + '"'
        return json.dumps(v, allow_nan=False)

    def decide(*args):
        run("return decide(" + ",".join(map(literal, args)) + ")", 1)
        if lib.lua_type(state, -1) != 3:
            raise ValueError("expected number")
        result = lib.lua_tonumber(state, -1)
        lib.lua_settop(state, 0)
        if not result.is_integer():
            raise ValueError("expected integer")
        return int(result)

    def value(*args):
        run("return value(" + ",".join(map(literal, args)) + ")", 1)
        if lib.lua_type(state, -1) != 3:
            raise ValueError("expected numeric value")
        result = lib.lua_tonumber(state, -1)
        lib.lua_settop(state, 0)
        if not math.isfinite(result) or abs(result) > 1_000_000:
            raise ValueError("value estimate is outside bounds")
        return result

    return {"decide": decide, "value": value}


def serve():
    header = json.loads(sys.stdin.buffer.readline())
    if header["wheel"]:
        path = Path("/tmp/package.whl")
        path.write_bytes(base64.b64decode(header["wheel"], validate=True))
        sys.path.insert(0, str(path))
    if header["language"] == "lua":
        functions = lua(header["source"])
    else:
        functions = {"__name__": "candidate"}
        exec(compile(header["source"], "candidate.py", "exec"), functions)  # noqa: S102 - disposable seccomp child only
    print("true", flush=True)
    for line in sys.stdin.buffer:
        name, args = json.loads(line)
        value = functions[name](*args)
        print(json.dumps(value, allow_nan=False, separators=(",", ":")), flush=True)
