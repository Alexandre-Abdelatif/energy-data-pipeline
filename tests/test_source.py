import json
import threading
from dataclasses import replace
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

from energy_pipeline.config import PROJECT_DIR
from energy_pipeline.source import ApiSource, SampleSource, SourceError


@pytest.fixture
def server():
    """Start a local web server. It gives the prepared answers in order, then repeats the last."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            httpd.requests.append(self.path)
            status = httpd.statuses.pop(0) if len(httpd.statuses) > 1 else httpd.statuses[0]
            body = json.dumps(httpd.body).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    httpd.requests, httpd.statuses, httpd.body = [], [200], [{"ok": 1}]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield httpd
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def api(config, server):
    url = f"http://127.0.0.1:{server.server_port}"
    return ApiSource(replace(config.source, base_url=url, max_retries=3, backoff_seconds=0.01))


def test_a_temporary_failure_is_retried(api, server):
    server.statuses = [503, 429, 200]
    assert api.fetch_table("x") == [{"ok": 1}]
    assert len(server.requests) == 3


def test_a_lasting_failure_stops_with_a_clear_error(api, server):
    server.statuses = [503]
    with pytest.raises(SourceError, match="x"):
        api.fetch_table("x")
    assert len(server.requests) == 4  # one attempt and three retries


def test_a_wrong_request_is_not_retried(api, server):
    server.statuses = [400]
    with pytest.raises(SourceError):
        api.fetch_table("x")
    assert len(server.requests) == 1


def test_an_unexpected_answer_is_refused(api, server):
    server.body = {"error": "maintenance"}
    with pytest.raises(SourceError, match="list of rows"):
        api.fetch_table("x")


def test_the_request_covers_the_25_hours_of_the_october_day(api, server):
    api.fetch("x", date(2025, 10, 26), date(2025, 10, 26))
    where = parse_qs(urlparse(server.requests[0]).query)["where"][0]
    assert "date_heure >= date'2025-10-25T22:00:00Z'" in where
    assert "date_heure < date'2025-10-26T23:00:00Z'" in where


def test_sample_files_give_the_same_totals_as_a_sum_by_hand(config):
    sample = SampleSource(PROJECT_DIR / "data" / "sample")
    day = date(2025, 10, 26)
    rows = sample.fetch(config.source.consolidated, day, day)
    nature, count, consumption, *_ = sample.daily_totals(config.source.consolidated, day, day)[day]
    assert (nature, count) == ("Données définitives", 96)
    assert consumption == sum(row["consommation"] or 0 for row in rows)
