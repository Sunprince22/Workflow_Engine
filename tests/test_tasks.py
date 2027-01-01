"""The ready-made tasks."""
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.error import HTTPError

import pytest

from conftest import ROOT
from workflow_engine import Engine, Worker
from workflow_engine.tasks import data, files, web
from workflow_engine.worker import TASKS


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKFLOW_FILES", str(tmp_path / "files"))
    (tmp_path / "files").mkdir()
    return tmp_path / "files"


@pytest.mark.parametrize("name", ["../secret.txt", "", ".", "a/../../secret.txt", os.path.abspath("secret.txt")])
def test_files_cannot_leave_their_folder(folder, name):
    with pytest.raises(ValueError, match="outside the work folder"):
        files.read_csv({"path": name}, None)
    with pytest.raises(ValueError, match="outside the work folder"):
        files.write_json({"path": name, "data": 1}, None)


def test_a_broken_csv_row_is_not_guessed_at(folder):
    (folder / "bad.csv").write_text("a,b\n1\n")
    with pytest.raises(ValueError, match="row 1"):
        files.read_csv({"path": "bad.csv"}, None)


def test_writing_leaves_no_spare_files(folder):
    files.write_json({"path": "new/out.json", "data": {"a": 1}}, None)
    assert json.loads((folder / "new/out.json").read_text()) == {"a": 1} and len(list((folder / "new").iterdir())) == 1


def test_money_adds_up_exactly():
    rows = [{"who": "a", "paid": "0.10"}, {"who": "a", "paid": "0.20"}, {"who": "b", "paid": "1"}]
    assert data.totals({"rows": rows, "group_by": "who", "add_up": "paid"}, None) == {"totals": {"a": "0.30", "b": "1"}, "total": "1.30"}


@pytest.mark.parametrize("value", ["lots", "", "NaN", "Infinity"])
def test_things_that_are_not_numbers_are_refused(value):
    with pytest.raises(ValueError, match="not a number"):
        data.filter_rows({"rows": [{"n": value}], "column": "n", "is": "more_than", "value": 1}, None)


def test_filtering_text_and_numbers():
    rows = [{"n": "9"}, {"n": "10"}]
    assert data.filter_rows({"rows": rows, "column": "n", "is": "more_than", "value": 9}, None)["rows"] == [{"n": "10"}]
    assert data.filter_rows({"rows": rows, "column": "n", "is": "equal", "value": "9"}, None)["count"] == 1


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        moved = self.path == "/moved"
        self.send_response(302 if moved else 200)
        if moved:
            self.send_header("Location", "/data")
        self.end_headers()
        if not moved:
            self.wfile.write(b'{"ok": true}')

    def log_message(self, *args):
        pass


def test_only_allowed_websites_can_be_reached(monkeypatch):
    with HTTPServer(("127.0.0.1", 0), Site) as site:
        threading.Thread(target=site.serve_forever, daemon=True).start()
        host = f"127.0.0.1:{site.server_port}"
        monkeypatch.setenv("WORKFLOW_WEB_HOSTS", "")
        with pytest.raises(ValueError, match="not on the allowed list"):
            web.get_json({"url": f"http://{host}/data"}, None)
        monkeypatch.setenv("WORKFLOW_WEB_HOSTS", host)
        assert web.get_json({"url": f"http://{host}/data"}, None) == {"status": 200, "data": {"ok": True}}
        with pytest.raises(HTTPError, match="302"):
            web.get_json({"url": f"http://{host}/moved"}, None)
        with pytest.raises(ValueError, match="not on the allowed list"):
            web.get_json({"url": f"http://{host}@evil.example/data"}, None)
        site.shutdown()


def test_the_sales_report_example(folder, tmp_path):
    (folder / "sales.csv").write_text((ROOT / "examples/files/sales.csv").read_text())
    engine = Engine(tmp_path / "engine.db")
    engine.register(json.loads((ROOT / "examples/sales_report.json").read_text()))
    run_id = engine.start("sales_report", {"file": "sales.csv"})
    worker = Worker(engine, TASKS)
    while worker.run_once():
        pass
    assert engine.run(run_id)["status"] == "done"
    assert json.loads((folder / "report.json").read_text()) == {"by_region": {"East": "160.30", "North": "290.10", "South": "349.90"}, "total": "800.30", "big_sales": 3}
