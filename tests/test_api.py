import pytest


@pytest.mark.parametrize(
    "route,data",
    [
        ("agents", dict(name="qwen", type="scientist", capabilities=["plan"])),
        ("tasks", dict(title="verify")),
        ("benchmarks", dict(name="gold", parameters={"n": 4})),
        ("experiments", dict(name="exp", goal="test")),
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
