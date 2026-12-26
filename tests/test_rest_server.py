"""Access control for the local REST server."""
import os
import stat

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from captaincuttle import rest_server, session
from captaincuttle.schema import NodeType

AUTH = {"Authorization": "Bearer test-key"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CAPTAINCUTTLE_DB_PATH", str(tmp_path / "rest.db"))
    return TestClient(rest_server.create_app("test-key"))


def test_every_route_but_health_needs_the_key(client):
    routes = [r for r in client.app.routes if isinstance(r, APIRoute) and r.path != "/health"]
    assert len(routes) >= 7
    for route in routes:
        for method in route.methods:
            assert client.request(method, route.path).status_code == 401, route.path


@pytest.mark.parametrize("value", ["", "Bearer", "Bearer ", "Bearer wrong", "test-key", "Bearer test-key2"])
def test_wrong_key_is_refused(client, value):
    assert client.get("/stats", headers={"Authorization": value}).status_code == 401


def test_cross_site_write_is_refused(client):
    r = client.post(
        "/observe",
        content='{"content": "planted by a web page"}',
        headers={"Origin": "https://evil.example", "Content-Type": "text/plain"},
    )
    assert r.status_code == 401
    assert client.get("/stats", headers=AUTH).json()["nodes"] == 0


def test_key_allows_reads(client):
    graph = rest_server._graph()
    session.observe("Payments API uses Stripe", NodeType.CONCEPT, graph)
    graph.save()
    assert "Stripe" in client.get("/query", params={"topic": "payments"}, headers=AUTH).json()["context"]


def test_no_cors_headers(client):
    headers = {**AUTH, "Origin": "https://evil.example"}
    assert "access-control-allow-origin" not in client.get("/stats", headers=headers).headers


def test_health_is_open_and_says_nothing_private(client):
    assert set(client.get("/health").json()) == {"ok", "version"}


def test_key_file_is_private_and_reused(tmp_path, monkeypatch):
    monkeypatch.delenv("CAPTAINCUTTLE_SERVE_KEY", raising=False)
    path = tmp_path / "new" / "serve.key"
    monkeypatch.setattr(rest_server, "key_path", lambda: path)
    key = rest_server.load_key()
    assert len(key) >= 32
    assert rest_server.load_key() == key
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_empty_key_file_is_an_error(tmp_path, monkeypatch):
    monkeypatch.delenv("CAPTAINCUTTLE_SERVE_KEY", raising=False)
    path = tmp_path / "serve.key"
    path.write_text("")
    monkeypatch.setattr(rest_server, "key_path", lambda: path)
    with pytest.raises(RuntimeError):
        rest_server.load_key()


def test_environment_key_wins(monkeypatch):
    monkeypatch.setenv("CAPTAINCUTTLE_SERVE_KEY", "from-env")
    assert rest_server.load_key() == "from-env"


def test_observe_and_update_store_memories(client):
    r = client.post("/observe", json={"content": "Payments API uses Stripe"}, headers=AUTH)
    assert r.status_code == 200
    r = client.post("/update", json={"id": r.json()["id"], "content": "Payments API uses Adyen"}, headers=AUTH)
    assert r.status_code == 200
    assert "Adyen" in client.get("/get", params={"ids": r.json()["id"]}, headers=AUTH).json()["text"]


@pytest.fixture
def extractor(monkeypatch):
    calls = []

    def fake(text, model, api_key, session_date=""):
        calls.append((text, model, api_key))
        return fake.reply

    fake.reply = {"nodes": [{"type": "CONCEPT", "content": "Ana's cat is called Miso", "confidence": 0.9}]}
    monkeypatch.setattr("captaincuttle.pipeline.observer._call_anthropic", fake)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    fake.calls = calls
    return fake


def test_ingest_extracts_with_anthropic(client, extractor):
    turns = {"user_turn": "My cat is called Miso, by the way", "assistant_turn": "Miso is a lovely name for a cat"}
    r = client.post("/ingest", json=turns, headers=AUTH)
    assert r.json() == {"nodes_extracted": 1}
    assert len(extractor.calls) == 1 and extractor.calls[0][2] == "k"


def test_ingest_reports_failure(client, extractor):
    extractor.reply = {"_error": "overloaded"}
    r = client.post("/ingest", json={"user_turn": "My cat is called Miso, by the way"}, headers=AUTH)
    assert r.status_code == 502
