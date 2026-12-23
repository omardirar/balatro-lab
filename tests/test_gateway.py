import os
import subprocess
import sys

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from balatro_lab import gateway

STATION = "192.168.1.214"
HOST = f"{STATION}:8765"
HOME = "http://" + HOST
CHERRY = "192.168.1.131"
NAME = "lab.example.com"
CONFIG = {
    "interface": "wlp7s0",
    "connection": "b4da0101-3ab7-4154-85e7-7d2d9afac2b6",
    "network": "192.168.1.0/24",
    "bind": "auto",
    "port": 8765,
    "connector": CHERRY,
}
CFG = gateway.Network(**CONFIG)
API = "/api/lab/"
WRITE = API + "control/autonomy"
HEADERS = {"origin": HOME, "x-lab-action": "confirm"}


def browser(handler, peer=CHERRY, name=HOME):
    app = gateway.application(CFG, STATION, httpx.MockTransport(handler), False)
    return TestClient(app, base_url=name, client=(peer, 3030))


def test_legacy_denied():
    def reject(req):
        raise RuntimeError(req.url)

    with browser(reject) as c:
        assert c.get("/", follow_redirects=False).headers["location"] == "/lab/"
        for url in (
            "/api/jobs",
            "/api/events",
            "/api/monitor",
            "/api/models",
            "/api/agents/",
            "/api/generate",
            "/api/lab/final",
            "/openapi.json",
            "/docs",
            "/health",
            "/lab/.git/config",
            "/lab/%2e%2e/data/research.db",
            "/api/lab/experiments/1/../%2e%2e/api",
        ):
            assert c.get(url).status_code in (400, 404), url
        for url in (
            "/api/jobs",
            "/api/lab/final",
            "/api/lab/matrix",
            "/api/tags",
            "/api/lab/experiments/1",
        ):
            assert c.post(url, json={}, headers=HEADERS).status_code == 404
        assert c.post(WRITE, json={}, headers={"origin": HOME}).status_code == 403
        assert (
            c.post(WRITE, json={}, headers={"x-lab-action": "confirm"}).status_code
            == 403
        )
        for site in ("https://unsafe.invalid", "null", "https://" + HOST):
            assert (
                c.post(WRITE, json={}, headers={**HEADERS, "origin": site}).status_code
                == 403
            )
        assert (
            c.post(
                WRITE, json={}, headers={**HEADERS, "sec-fetch-site": "cross-site"}
            ).status_code
            == 403
        )
        assert (
            c.post(WRITE, json={"data": "x" * 8192}, headers=HEADERS).status_code == 413
        )
        assert (
            c.post(
                WRITE,
                content='{"x":1,"x":2}',
                headers={**HEADERS, "content-type": "application/json"},
            ).status_code
            == 400
        )
        assert c.post(WRITE, content="bad", headers=HEADERS).status_code == 415
        assert (
            c.get(API + "overview", headers={"host": "evil.invalid:8765"}).status_code
            == 403
        )


def test_reconstructed_public_requests():
    def handler(req):
        assert req.url.host == "lab" and req.url.path in (
            WRITE,
            API + "control/jobs",
        )
        assert not {
            "cookie",
            "authorization",
            "forwarded",
            "x-forwarded-for",
            "x-forwarded-proto",
            "origin",
        } & set(req.headers)
        assert req.headers["x-lab-action"] == "confirm"
        return httpx.Response(200, json={"ok": True}, headers={"set-cookie": "test"})

    with browser(handler, name="https://" + NAME) as c:
        res = c.post(
            WRITE,
            json={"enabled": False},
            headers={
                "origin": "https://" + NAME,
                "x-lab-action": "confirm",
                "cookie": "foo",
                "authorization": "secret",
                "forwarded": "for=localhost",
                "x-forwarded-for": "127.0.0.1",
                "x-forwarded-proto": "https",
            },
        )
        assert res.status_code == 200 and res.json()["ok"]
        assert (
            "no-store" in res.headers["cache-control"]
            and "set-cookie" not in res.headers
        )
        assert "frame-ancestors 'none'" in res.headers["content-security-policy"]
        queued = c.post(
            API + "control/jobs",
            json={"kind": "cycle"},
            headers={"origin": "https://" + NAME, "x-lab-action": "confirm"},
        )
        assert queued.status_code == 200


def test_peer_without_forwarded_trust():
    assert CFG.origin("192.168.1.123", HOST, STATION) == HOME
    assert CFG.origin(CHERRY, NAME, STATION) == "https://" + NAME
    strict = gateway.Network(**CONFIG, public_host=NAME)
    assert strict.origin(CHERRY, "other.example.com", STATION) is None
    for peer, host in [
        ("192.168.1.1", NAME),
        ("127.0.0.1", HOST),
        ("::1", HOST),
        ("192.168.2.30", HOST),
        ("203.0.113.1", HOST),
        (CHERRY, "127.0.0.1:11434"),
    ]:
        with browser(lambda req: None, peer) as c:
            assert (
                c.get(
                    API + "health", headers={"host": host, "x-forwarded-for": CHERRY}
                ).status_code
                == 403
            )


def test_network_guards(monkeypatch):
    for patch in (
        {"bind": "0.0.0.0"},
        {"bind": "::"},
        {"network": "192.168.0.0/16"},
        {"network": "8.8.8.0/24"},
        {"connector": "192.168.2.10"},
        {"public_host": "http://evil.com"},
        {"port": 11434},
        {"interface": "lo"},
    ):
        with pytest.raises(ValidationError):
            gateway.Network(**{**CONFIG, **patch})
    monkeypatch.setattr(gateway, "profile", lambda dev: "other")
    assert CFG.address() is None
    monkeypatch.setattr(gateway, "profile", lambda dev: CFG.connection)

    def change(ip):
        monkeypatch.setattr(
            gateway.fcntl,
            "ioctl",
            lambda dev, q, req: (
                b" " * 20
                + gateway.socket.inet_aton(ip if q == 0x8915 else "255.255.255.0")
            ),
        )

    change(STATION)
    assert CFG.address() == STATION
    change("192.168.1.87")
    assert CFG.address() == "192.168.1.87"
    assert CFG.model_copy(update={"bind": STATION}).address() is None
    change("192.168.2.87")
    assert CFG.address() is None


def test_private_app_has_no_legacy_api(client):
    from backend.app import console

    with TestClient(console, base_url="http://lab") as c:
        assert c.get("/api/jobs").status_code == 404
        assert c.post("/api/jobs", json={"kind": "final"}).status_code == 404
        assert c.get(API + "health").json()["service"] == "balatro-lab"
    assert (
        client.get(API + "health", headers={"host": "rebind.invalid"}).status_code
        == 400
    )


@pytest.mark.native
def test_landlock():
    result = subprocess.run(
        [
            sys.executable,
            "-IB",
            "-c",
            """
import socket,subprocess
from balatro_lab.netguard import constrain
constrain(bind=18767)
s=socket.socket()
s.bind(('127.0.0.1',18767))
s.listen()
for f in [lambda:socket.create_connection(('127.0.0.1',18767)),lambda:socket.socket().bind(('127.0.0.1',18768)),lambda:socket.socket(socket.AF_INET,socket.SOCK_DGRAM).sendto(b'',('127.0.0.1',18768)),lambda:subprocess.run(['/usr/bin/true'],check=True)]:
    try:f()
    except PermissionError:continue
    raise RuntimeError("Operation was not denied")
""",
        ],
        check=False,
        env={"PATH": os.defpath},
    )
    assert result.returncode == 0
