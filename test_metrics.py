"""Tests for the /metrics endpoint."""

import pytest

import app as app_module


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "DB_FILE", str(tmp_path / "test.db"))
    app_module.init_db()
    app_module.app.config["TESTING"] = True
    return app_module.app.test_client()


def test_metrics_endpoint_exposes_prometheus_text(client):
    response = client.get("/metrics")
    assert response.status_code == 200
    text = response.get_data(as_text=True)
    assert "tfl_feed_fetch_total" in text
    assert "tfl_lines_disrupted" in text


def test_successful_feed_updates_metrics(client, monkeypatch):
    monkeypatch.setattr(
        app_module,
        "fetch_live_status",
        lambda: [
            {"line": "Central", "status": "Severe Delays"},
            {"line": "Victoria", "status": "Good Service"},
        ],
    )
    client.get("/api/live")
    text = client.get("/metrics").get_data(as_text=True)
    assert 'tfl_feed_fetch_total{result="success"}' in text
    assert "tfl_lines_disrupted 1.0" in text


def test_requests_are_counted_by_endpoint(client):
    client.get("/health")
    text = client.get("/metrics").get_data(as_text=True)
    assert 'endpoint="health"' in text
