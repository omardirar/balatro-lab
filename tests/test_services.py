import importlib.util
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from balatro_lab import health, relay, store
from balatro_lab.autonomy import Direction
from balatro_lab.ollama import MODEL

SERVICE_SPEC = importlib.util.spec_from_file_location(
    "balatro_lab_services", Path(__file__).resolve().parents[1] / "scripts/services.py"
)
services = importlib.util.module_from_spec(SERVICE_SPEC)
SERVICE_SPEC.loader.exec_module(services)

OPTIONS = {"seed": 41, "temperature": 0, "num_ctx": 32768, "num_predict": 900}


def test_relay(monkeypatch):
    called = []

    def fake(path, payload=None):
        called.append(path)
        return {"model": MODEL}

    monkeypatch.setattr(relay, "local", fake)
    body = {
        "model": MODEL,
        "keep_alive": 0,
        "stream": False,
        "think": False,
        "options": OPTIONS,
        "messages": [{"role": "user", "content": "Review the last experiment"}],
    }
    with TestClient(relay.app) as client:
        for path in (
            "pull",
            "push",
            "show",
            "generate",
            "create",
            "delete",
            "embeddings",
        ):
            assert client.post("/api/" + path, json={}).status_code == 404
        for patch in (
            {"model": "cloud"},
            {"keep_alive": -1},
            {"tools": []},
            {"options": {**OPTIONS, "num_ctx": 999999}},
            {"format": {}},
            {"url": "https://example.com"},
            {"stream": True},
        ):
            assert client.post("/api/chat", json={**body, **patch}).status_code == 422
        assert client.post("/api/chat", content=b" " * 65537).status_code == 413
        assert client.post("/api/chat", json=body).status_code == 200
        assert (
            client.post(
                "/api/chat",
                json={**body, "format": Direction.model_json_schema()},
            ).status_code
            == 200
        )
        assert called == ["/api/chat", "/api/chat"]


def test_local_only_client(monkeypatch):
    from balatro_lab import ollama

    monkeypatch.setenv("HTTP_PROXY", "http://example.com")
    monkeypatch.setenv("OLLAMA_HOST", "https://example.com")

    def handler(request):
        assert request.url.host == "127.0.0.1" and request.url.port == 11434
        return httpx.Response(302, headers={"location": "https://example.com"})

    real = httpx.Client

    def construct(**kwargs):
        assert kwargs["trust_env"] is False
        return real(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(httpx, "Client", construct)
    with ollama.local_client() as client, pytest.raises(httpx.HTTPStatusError):
        ollama.model_digest(client)


def test_monitor(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "HOME", tmp_path)
    store.init()
    assert health.check_sqlite(tmp_path / "research.db") is True
    assert health.check_sqlite(tmp_path / "missing.db") is None
    invalid = tmp_path / "invalid.db"
    invalid.write_bytes(b"invalid sqlite data")
    assert health.check_sqlite(invalid) is False
    monkeypatch.setattr("balatro_lab.diagnostics.probe", lambda gpu: {"cuda": "local"})
    monkeypatch.setattr(health, "gpu_status", lambda: {"gpu": 0})
    health.Monitor()
    assert health.latest()["gpu"] == 0
    assert health.latest()["integrity"]["research"]
    (tmp_path / "worker-health.json").write_text('{"sampled_at":1}')
    assert health.latest() == {}


def test_unit_layout():
    templates = Path("deploy/user")
    worker = (templates / "balatro-lab-worker.service").read_text()
    lan = (templates / "balatro-lab-lan.service").read_text()
    assert "PrivateNetwork=yes" in worker and "AF_INET" not in worker
    assert "@ROOT@/docs/RESEARCH_PORTFOLIO.md" in worker
    assert all(x not in lan for x in ("inference.sock", "/data", "nvidia", "0.0.0.0"))
    assert "ProtectHome=tmpfs" in (templates / "base.conf").read_text()
    assert "127.0.0.1:8765" in (templates / "balatro-lab-serve.socket").read_text()


def test_install_restarts_private_relays_for_code_deploy(monkeypatch, tmp_path):
    monkeypatch.setattr(services, "DATA", tmp_path)
    (tmp_path / "research.db").touch()
    units = tmp_path / "units"
    units.mkdir()
    monkeypatch.setattr(services, "UNITS", units)
    for name in services.NAMES["local"]:
        (units / services.filename(name)).write_text(services.render(name))
    monkeypatch.setattr(services, "checked", lambda *args: "no")

    class EmptyLedger:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def execute(self, *_):
            return self

        def fetchone(self):
            return None

    class ActiveLedger(EmptyLedger):
        def fetchone(self):
            return (1,)

    monkeypatch.setattr(
        services.sqlite3, "connect", lambda *args, **kwargs: ActiveLedger()
    )
    calls = []
    monkeypatch.setattr(services, "systemctl", lambda *args: calls.append(args))

    with pytest.raises(RuntimeError, match="experiment is running"):
        services.install(["local"])
    assert not calls

    monkeypatch.setattr(
        services.sqlite3, "connect", lambda *args, **kwargs: EmptyLedger()
    )
    services.install(["local"])

    assert ("try-restart", "balatro-lab-inference.service") in calls


def test_gpu_decimal_and_missing_sensors(monkeypatch):
    monkeypatch.setattr(
        health.subprocess,
        "check_output",
        lambda *args, **kwargs: "0, 899, 16376, 28.70\n",
    )
    assert health.gpu_status() == {
        "gpu": 0,
        "used": 899,
        "total": 16376,
        "temperature": 28.70,
    }
    monkeypatch.setattr(
        health.subprocess,
        "check_output",
        lambda *args, **kwargs: "35, 1024, 16376, [N/A]\n",
    )
    assert (
        health.gpu_status()["gpu"] == 35 and health.gpu_status()["temperature"] is None
    )


def test_snapshot_includes_versions_and_restores_only_to_fresh_path(
    tmp_path, monkeypatch
):
    from scripts import snapshot

    monkeypatch.setattr(store, "HOME", tmp_path / "lab")
    store.init()
    job = store.submit(store.Spec())
    store.log(job, "mock", evidence=True)
    (store.HOME / "weights.pt").write_bytes(b"checked")
    backup = tmp_path / "backup"
    snapshot.snapshot(store.HOME, backup)
    restored = tmp_path / "restored"
    snapshot.restore(backup, restored)
    monkeypatch.setattr(store, "HOME", restored)
    assert store.events(job, "mock")[0]["payload"]["evidence"]
    with pytest.raises(FileExistsError):
        snapshot.restore(backup, restored)
    (backup / "data" / "weights.pt").write_bytes(b"changed")
    with pytest.raises(ValueError, match="digest"):
        snapshot.restore(backup, tmp_path / "rejected")


def test_probe_makes_only_the_isolated_ledger_writable(monkeypatch, tmp_path):
    import sys

    data = tmp_path / "data"
    data.mkdir()
    (data / "qualified.json").write_text("{}")
    monkeypatch.setattr(services, "ROOT", tmp_path)
    monkeypatch.setattr(services, "DATA", data)
    monkeypatch.setattr(services, "UNITS", tmp_path / "units")
    monkeypatch.setattr(services, "RUNTIME", tmp_path / "runtime")
    monkeypatch.setattr(services, "systemctl", lambda *a: None)
    monkeypatch.setattr(services.subprocess, "run", lambda *a, **kw: None)
    monkeypatch.setattr(sys, "prefix", str(tmp_path / ".venv"))
    monkeypatch.setattr(services, "checked", lambda *a: "123")
    monkeypatch.setattr("balatro_lab.evaluate.qualification", lambda: "qualified.json")
    observed = []
    orig = services.write

    def capture(path, text):
        if path.name.endswith("probe.service"):
            observed.append(text)
        orig(path, text)

    monkeypatch.setattr(services, "write", capture)
    services.probe(False, soak_hours=72)
    unit = observed[0]
    assert "balatro_lab.acceptance --soak-hours 72" in unit
    for prefix in ("ReadWritePaths=", "BindPaths=", "LAB_HOME="):
        assert prefix + str(data) + "/probe-" in unit
