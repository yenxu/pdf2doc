"""The drag-and-drop page, over real HTTP but without Docling's models."""

import io
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import docx
import pytest
from fakes import fake_parser

from pdf2doc.app import _remove_leftovers, _stop_on_signals, create_server


@pytest.fixture
def url(tmp_path):
    server = create_server(fake_parser, tmp_path)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def request(url, data=None, **headers):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data, headers)) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def convert(url, data, query):
    status, body = request(f"{url}/convert?{query}", data)
    return status, json.loads(body)


def test_page_is_self_contained(url):
    status, body = request(url)
    assert status == 200
    page = body.decode()
    assert "<button" in page
    assert "http://" not in page and "https://" not in page  # nothing is loaded from outside


def test_word_download(url, sample):
    status, answer = convert(url, sample.read_bytes(), "name=my%20file.pdf&to=docx")
    assert status == 200
    assert answer["name"] == "my file.docx"
    assert any("split across pages" in w for w in answer["warnings"])
    status, body = request(url + answer["url"])
    assert status == 200
    assert docx.Document(io.BytesIO(body)).tables


def test_html_comes_as_a_zip_with_its_images(url, sample):
    _, answer = convert(url, sample.read_bytes(), "name=sample.pdf&to=html")
    assert answer["name"] == "sample.zip"
    names = zipfile.ZipFile(io.BytesIO(request(url + answer["url"])[1])).namelist()
    assert "sample.html" in names and "sample.report.json" in names
    assert "sample_images/img-001.png" in names


def test_keep_toc_reaches_the_conversion(url, sample):
    def toc_kept(query):
        _, answer = convert(url, sample.read_bytes(), f"name=a.pdf&to=docx&{query}")
        d = docx.Document(io.BytesIO(request(url + answer["url"])[1]))
        return any("....." in p.text for p in d.paragraphs)

    assert not toc_kept("")
    assert toc_kept("keep_toc=1")


@pytest.mark.parametrize(
    ("data", "query", "message"),
    [
        (b"not a pdf", "name=x.pdf&to=docx", "not a valid PDF"),
        (b"x", "name=x.txt&to=docx", "not a PDF"),
        (b"x", "name=x.pdf&to=exe", "format"),
        (b"", "name=x.pdf&to=docx", "empty"),
    ],
)
def test_errors_are_shown_as_messages(url, data, query, message):
    status, answer = convert(url, data, query)
    assert status == 400
    assert message in answer["error"]


def test_crash_is_reported_and_the_app_lives_on(url, sample):
    status, answer = convert(url, sample.read_bytes(), "name=bad.pdf&to=docx")
    assert status == 500 and "bad.pdf" in answer["error"]
    assert request(url)[0] == 200


def test_upload_name_cannot_escape_the_work_folder(url, sample, tmp_path):
    _, answer = convert(url, sample.read_bytes(), "name=..%2F..%2Fevil.pdf&to=docx")
    assert answer["name"] == "evil.docx"
    assert not list(tmp_path.parent.glob("evil*"))
    assert request(f"{url}/files/..%2F..%2Fetc%2Fpasswd")[0] == 404


@pytest.mark.parametrize("headers", [{"Host": "evil.example"}, {"Origin": "http://evil.example"}])
def test_other_websites_cannot_use_the_app(url, sample, headers):
    assert request(f"{url}/convert?name=a.pdf&to=docx", sample.read_bytes(), **headers)[0] == 403


def test_only_this_computer_can_connect(tmp_path):
    with create_server(fake_parser, tmp_path) as server:
        assert server.server_address[0] == "127.0.0.1"


@pytest.mark.skipif(sys.platform == "win32", reason="pdf2doc.command is for macOS")
@pytest.mark.parametrize("stop", ["SIGINT", "SIGHUP"])
def test_double_click_file_starts_the_app_and_cleans_up(stop, tmp_path):
    """SIGHUP is what the app gets when its Terminal window is closed."""
    launcher = Path(__file__).parent.parent / "pdf2doc.command"
    # Finder starts it in the home folder; BROWSER=true keeps a real browser from opening.
    env = {**os.environ, "BROWSER": "true", "TMPDIR": str(tmp_path), "PYTHONUNBUFFERED": "1"}
    process = subprocess.Popen(
        [launcher], cwd=tmp_path, env=env, stdout=subprocess.PIPE, text=True, start_new_session=True
    )
    try:
        line = next(text for text in process.stdout if "http://" in text)
        assert request(re.search(r"http://[\d.]+:\d+", line)[0])[0] == 200
        os.killpg(process.pid, signal.Signals[stop])
        process.communicate(timeout=20)
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
    assert not list(tmp_path.glob("pdf2doc-*"))


@pytest.mark.skipif(sys.platform != "win32", reason="pdf2doc.bat is for Windows")
def test_double_click_file_starts_the_app_on_windows(tmp_path):
    launcher = Path(__file__).parent.parent / "pdf2doc.bat"
    process = subprocess.Popen(
        ["cmd", "/c", str(launcher)],
        cwd=tmp_path,
        env={**os.environ, "PYTHONUNBUFFERED": "1"},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        line = next(text for text in process.stdout if "http://" in text)
        assert request(re.search(r"http://[\d.]+:\d+", line)[0])[0] == 200
    finally:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)


def test_only_old_leftovers_are_removed(tmp_path):
    old, new, other = (tmp_path / n for n in ("pdf2doc-app-a", "pdf2doc-app-b", "something"))
    for folder in (old, new, other):
        folder.mkdir()
    two_days_ago = time.time() - 2 * 24 * 60 * 60
    for folder in (old, other):
        os.utime(folder, (two_days_ago, two_days_ago))
    _remove_leftovers(tmp_path)
    assert [p.exists() for p in (old, new, other)] == [False, True, True]


@pytest.mark.skipif(sys.platform == "win32", reason="Windows cannot raise these signals safely")
@pytest.mark.parametrize("again", ["SIGINT", "SIGHUP"])
def test_a_second_stop_signal_cannot_interrupt_the_clean_up(again):
    # A closing window reaches the app twice: directly, and passed on by uv.
    before = {s: signal.getsignal(s) for s in map(signal.Signals.__getitem__, ("SIGINT", "SIGHUP"))}
    try:
        _stop_on_signals()
        with pytest.raises(KeyboardInterrupt):
            signal.raise_signal(signal.Signals["SIGHUP"])
        signal.raise_signal(signal.Signals[again])
    finally:
        for number, handler in before.items():
            signal.signal(number, handler)
