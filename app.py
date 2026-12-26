# app.py

import logging
import os
import sqlite3
from datetime import datetime

import requests
from flask import Flask, Response, jsonify, send_from_directory
from flask import request as flask_request
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, generate_latest

app = Flask(__name__, static_folder="static")

DB_FILE = "tfl_history.db"
TFL_APP_KEY = os.environ.get("TFL_APP_KEY", "PASTE_YOUR_API_KEY_HERE")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("tfl-tracker")

# What we last saw from the TfL feed (reported by /health)
feed_state = {"ok": None, "last_success": None, "last_error": None}

# Prometheus metrics (scraped from /metrics)
FEED_FETCHES = Counter(
    "tfl_feed_fetch_total", "Fetches from the TfL feed", ["result"]
)
DISRUPTED_LINES = Gauge(
    "tfl_lines_disrupted", "Lines currently without good service"
)
HTTP_REQUESTS = Counter(
    "http_requests_total", "HTTP requests", ["method", "endpoint", "status"]
)


def init_db():
    connection = sqlite3.connect(DB_FILE)
    cursor = connection.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS disruptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            line_name TEXT,
            status TEXT,
            checked_at TEXT
        )
    """)

    connection.commit()
    connection.close()


init_db()


def parse_line_statuses(data):
    results = []

    for line in data:
        line_name = line["name"]
        statuses = line["lineStatuses"]

        if len(statuses) > 0:
            status = statuses[0]["statusSeverityDescription"]
        else:
            status = "Unknown"

        one_result = {"line": line_name, "status": status}
        results.append(one_result)

    return results


def fetch_live_status():
    url = "https://api.tfl.gov.uk/Line/Mode/tube/Status"
    params = {"app_key": TFL_APP_KEY}

    response = requests.get(url, params=params, timeout=10)
    response.raise_for_status()
    data = response.json()

    return parse_line_statuses(data)


def save_to_history(results):
    connection = sqlite3.connect(DB_FILE)
    cursor = connection.cursor()

    now = datetime.now().isoformat()

    for item in results:
        cursor.execute(
            "INSERT INTO disruptions (line_name, status, checked_at) VALUES (?, ?, ?)",
            (item["line"], item["status"], now)
        )

    connection.commit()
    connection.close()


@app.route("/")
def home():
    return send_from_directory("static", "index.html")


@app.route("/api/live")
def live_status():
    try:
        results = fetch_live_status()
        save_to_history(results)
        feed_state["ok"] = True
        feed_state["last_success"] = datetime.now().isoformat()
        logger.info("live status fetched lines=%d", len(results))
        FEED_FETCHES.labels(result="success").inc()
        DISRUPTED_LINES.set(
            sum(1 for line in results if line.get("status") != "Good Service")
        )
        return jsonify(results)
    except requests.exceptions.RequestException as error:
        feed_state["ok"] = False
        feed_state["last_error"] = datetime.now().isoformat()
        FEED_FETCHES.labels(result="failure").inc()
        logger.warning(
            "TfL feed failed, serving stored data error_type=%s", type(error).__name__
        )
        connection = sqlite3.connect(DB_FILE)
        cursor = connection.cursor()
        cursor.execute("SELECT line_name, status FROM disruptions ORDER BY checked_at DESC LIMIT 11")
        rows = cursor.fetchall()
        connection.close()

        fallback_list = []
        for row in rows:
            fallback_list.append({"line": row[0], "status": row[1]})

        return jsonify(fallback_list)


@app.after_request
def count_request(response):
    HTTP_REQUESTS.labels(
        method=flask_request.method,
        endpoint=flask_request.endpoint or "unknown",
        status=response.status_code,
    ).inc()
    return response


@app.route("/metrics")
def metrics():
    return generate_latest(), 200, {"Content-Type": CONTENT_TYPE_LATEST}


@app.route("/health")
def health():
    database_ok = True
    try:
        connection = sqlite3.connect(DB_FILE)
        connection.execute("SELECT 1")
        connection.close()
    except sqlite3.Error:
        database_ok = False

    if feed_state["ok"] is None:
        feed = "unknown"
    elif feed_state["ok"]:
        feed = "ok"
    else:
        feed = "failing"

    if not database_ok:
        status = "error"
    elif feed == "failing":
        status = "degraded"
    else:
        status = "ok"

    body = {
        "status": status,
        "database": "ok" if database_ok else "error",
        "feed": feed,
        "last_feed_success": feed_state["last_success"],
        "last_feed_error": feed_state["last_error"],
    }
    return jsonify(body), (200 if database_ok else 503)


@app.route("/api/history")
def history():
    connection = sqlite3.connect(DB_FILE)
    cursor = connection.cursor()

    cursor.execute("SELECT line_name, status, checked_at FROM disruptions")
    rows = cursor.fetchall()

    connection.close()

    history_list = []
    for row in rows:
        one_row = {"line_name": row[0], "status": row[1], "checked_at": row[2]}
        history_list.append(one_row)

    return jsonify(history_list)


@app.route("/api/history/csv")
def history_csv():
    connection = sqlite3.connect(DB_FILE)
    cursor = connection.cursor()

    cursor.execute("SELECT line_name, status, checked_at FROM disruptions")
    rows = cursor.fetchall()

    connection.close()

    csv_lines = ["line_name,status,checked_at"]
    for row in rows:
        csv_lines.append(row[0] + "," + row[1] + "," + row[2])

    csv_text = "\n".join(csv_lines)

    return Response(
        csv_text,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=tfl_history.csv"}
    )


@app.route("/api/summary")
def summary():
    connection = sqlite3.connect(DB_FILE)
    cursor = connection.cursor()

    cursor.execute("SELECT line_name, status FROM disruptions")
    rows = cursor.fetchall()

    connection.close()

    counts = {}

    for row in rows:
        line_name = row[0]
        status = row[1]

        if status != "Good Service":
            if line_name in counts:
                counts[line_name] = counts[line_name] + 1
            else:
                counts[line_name] = 1

    summary_list = []
    for line_name, disruption_count in counts.items():
        one_summary = {"line": line_name, "disruption_count": disruption_count}
        summary_list.append(one_summary)

    return jsonify(summary_list)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=False)