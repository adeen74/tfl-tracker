"""Tests for the TfL tracker routes, database helpers and feed fallback."""

import pytest
import requests

import app as app_module

SAMPLE_API_DATA = [
    {"name": "Central", "lineStatuses": [{"statusSeverityDescription": "Minor Delays"}]},
    {"name": "Victoria", "lineStatuses": [{"statusSeverityDescription": "Good Service"}]},
    {"name": "Waterloo & City", "lineStatuses": []},
]


@pytest.fixture
def client(tmp_path, monkeypatch):
    """A test client that uses a fresh temporary database for every test."""
    monkeypatch.setattr(app_module, "DB_FILE", str(tmp_path / "test.db"))
    app_module.init_db()
    app_module.app.config["TESTING"] = True
    return app_module.app.test_client()


class FakeResponse:
    """Stands in for a requests response so tests never call the real TfL API."""

    def __init__(self, data, fail=False):
        self._data = data
        self._fail = fail

    def raise_for_status(self):
        if self._fail:
            raise requests.exceptions.HTTPError("500 Server Error")

    def json(self):
        return self._data


def test_parse_line_statuses_handles_missing_status():
    results = app_module.parse_line_statuses(SAMPLE_API_DATA)
    assert results == [
        {"line": "Central", "status": "Minor Delays"},
        {"line": "Victoria", "status": "Good Service"},
        {"line": "Waterloo & City", "status": "Unknown"},
    ]


def test_fetch_live_status_parses_api_response(monkeypatch):
    monkeypatch.setattr(
        app_module.requests, "get", lambda *args, **kwargs: FakeResponse(SAMPLE_API_DATA)
    )
    results = app_module.fetch_live_status()
    assert results[0] == {"line": "Central", "status": "Minor Delays"}
    assert len(results) == 3


def test_home_page_is_served(client):
    response = client.get("/")
    assert response.status_code == 200
    response.close()


def test_live_status_returns_data_and_saves_history(client, monkeypatch):
    live = [
        {"line": "Central", "status": "Minor Delays"},
        {"line": "Victoria", "status": "Good Service"},
    ]
    monkeypatch.setattr(app_module, "fetch_live_status", lambda: live)

    response = client.get("/api/live")
    assert response.status_code == 200
    assert response.get_json() == live

    history = client.get("/api/history").get_json()
    assert len(history) == 2


def test_live_status_falls_back_to_stored_data_when_feed_fails(client, monkeypatch):
    stored = [
        {"line": "Central", "status": "Minor Delays"},
        {"line": "Victoria", "status": "Good Service"},
    ]
    app_module.save_to_history(stored)

    def broken_feed():
        raise requests.exceptions.ConnectionError("TfL is down")

    monkeypatch.setattr(app_module, "fetch_live_status", broken_feed)

    response = client.get("/api/live")
    assert response.status_code == 200
    returned = {(row["line"], row["status"]) for row in response.get_json()}
    assert returned == {("Central", "Minor Delays"), ("Victoria", "Good Service")}


def test_live_status_falls_back_on_http_error_with_empty_history(client, monkeypatch):
    monkeypatch.setattr(
        app_module.requests, "get", lambda *args, **kwargs: FakeResponse([], fail=True)
    )
    response = client.get("/api/live")
    assert response.status_code == 200
    assert response.get_json() == []


def test_history_is_empty_at_start(client):
    assert client.get("/api/history").get_json() == []


def test_history_returns_saved_rows(client):
    app_module.save_to_history([{"line": "Central", "status": "Minor Delays"}])
    rows = client.get("/api/history").get_json()
    assert len(rows) == 1
    assert rows[0]["line_name"] == "Central"
    assert rows[0]["status"] == "Minor Delays"
    assert rows[0]["checked_at"]


def test_history_csv_download(client):
    app_module.save_to_history([{"line": "Central", "status": "Minor Delays"}])
    response = client.get("/api/history/csv")
    assert response.mimetype == "text/csv"
    assert "attachment" in response.headers["Content-Disposition"]
    lines = response.get_data(as_text=True).split("\n")
    assert lines[0] == "line_name,status,checked_at"
    assert lines[1].startswith("Central,Minor Delays,")


def test_summary_counts_only_disruptions(client):
    app_module.save_to_history(
        [
            {"line": "Central", "status": "Minor Delays"},
            {"line": "Central", "status": "Severe Delays"},
            {"line": "Victoria", "status": "Good Service"},
        ]
    )
    summary = client.get("/api/summary").get_json()
    assert summary == [{"line": "Central", "disruption_count": 2}]
