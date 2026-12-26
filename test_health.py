"""Tests for the /health endpoint and feed logging."""

import pytest
import requests

import app as app_module


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "DB_FILE", str(tmp_path / "test.db"))
    monkeypatch.setitem(app_module.feed_state, "ok", None)
    monkeypatch.setitem(app_module.feed_state, "last_success", None)
    monkeypatch.setitem(app_module.feed_state, "last_error", None)
    app_module.init_db()
    app_module.app.config["TESTING"] = True
    return app_module.app.test_client()


def test_health_is_ok_before_any_feed_call(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.get_json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    assert body["feed"] == "unknown"


def test_health_ok_after_successful_feed(client, monkeypatch):
    monkeypatch.setattr(
        app_module,
        "fetch_live_status",
        lambda: [{"line": "Central", "status": "Good Service"}],
    )
    client.get("/api/live")
    body = client.get("/health").get_json()
    assert body["status"] == "ok"
    assert body["feed"] == "ok"
    assert body["last_feed_success"]


def test_health_degraded_and_logged_when_feed_fails(client, monkeypatch, caplog):
    def broken_feed():
        raise requests.exceptions.ConnectionError("TfL is down")

    monkeypatch.setattr(app_module, "fetch_live_status", broken_feed)
    caplog.set_level("WARNING")
    client.get("/api/live")

    response = client.get("/health")
    assert response.status_code == 200
    body = response.get_json()
    assert body["status"] == "degraded"
    assert body["feed"] == "failing"
    assert body["last_feed_error"]
    assert "TfL feed failed" in caplog.text


def test_health_returns_503_when_database_is_unreachable(client, monkeypatch, tmp_path):
    monkeypatch.setattr(app_module, "DB_FILE", str(tmp_path))
    response = client.get("/health")
    assert response.status_code == 503
    body = response.get_json()
    assert body["status"] == "error"
    assert body["database"] == "error"
