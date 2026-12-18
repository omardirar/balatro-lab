def main():
    import argparse

    from .store import Spec, init, submit
    from .worker import main as worker

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command", choices=["serve", "worker", "train", "benchmark", "cycle", "final"]
    )
    parser.add_argument("--config", default="{}")
    args = parser.parse_args()
    if args.command == "serve":
        import sys

        import uvicorn

        from .store import ROOT

        sys.path.insert(0, str(ROOT))

        uvicorn.run("backend.app:app", host="127.0.0.1", port=8765)
    elif args.command == "worker":
        worker()
    else:
        import json

        init()
        print(submit(Spec(kind=args.command, **json.loads(args.config))))
