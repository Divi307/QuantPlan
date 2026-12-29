from fastapi.testclient import TestClient

from QuantPlan.backend.app.main import app

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert r.json()["model"].startswith("gemma-")


def test_defaults():
    r = client.get("/defaults")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"rates", "norms", "standard_sizes"}
    assert body["rates"]["cement_per_bag"] == 400.0
    assert body["norms"]["bricks_per_m3"] == 500
    assert body["standard_sizes"]["wall_external"]["thickness_mm"] == 230
