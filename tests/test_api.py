import pytest


@pytest.mark.parametrize(
    "route,data",
    [
        ("agents", {"name": "qwen", "type": "scientist", "capabilities": ["plan"]}),
        ("tasks", {"title": "verify"}),
        ("benchmarks", {"name": "gold", "parameters": {"n": 4}}),
        ("experiments", {"name": "exp", "goal": "test"}),
    ],
)
def test_persistence(client, route, data):
    assert client.get("/").json()["status"] == "healthy"
    assert client.get("/health").json()["database"] == "connected"
    url = "/api/" + route + "/"
    row = client.post(url, json=data).json()
    assert row in client.get(url).json()[route]
    assert client.get(url + str(row["id"])).json() == row
    assert client.get(url + "99999").status_code == 404
    assert (
        client.post(
            url, json=data, headers={"Origin": "https://example.com"}
        ).status_code
        == 403
    )


def test_control(client):
    job = client.post("/api/jobs", json={"kind": "benchmark", "delay": 300}).json()[
        "id"
    ]
    assert client.get("/api/monitor").json()["jobs"][0]["id"] == job
    assert client.post(f"/api/jobs/{job}/stop").status_code == 200
    assert client.post(f"/api/jobs/{job}/stop").status_code == 409
    assert client.post("/api/autonomy", json={}).json()["enabled"]
    assert not client.post("/api/autonomy").json()["enabled"]
    assert (
        client.get("/api/events", params={"job": job}).json()[0]["kind"] == "cancelled"
    )
    assert client.post("/api/jobs", json={"workers": 200}).status_code == 422
    assert client.post("/api/jobs", json={"seed": "LEAK"}).status_code == 422
