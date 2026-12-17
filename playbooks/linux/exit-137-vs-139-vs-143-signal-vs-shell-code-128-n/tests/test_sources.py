import html
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCES = ROOT / "sources"
QUOTES = json.loads((ROOT / "results" / "07_sources.json").read_text(encoding="utf-8"))["quotes"]


def normalized_html(name):
    text = (SOURCES / name).read_text(encoding="utf-8", errors="replace")
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.S)
    text = re.sub(r"<[^>]+>", "", text)
    return " ".join(html.unescape(text).split())


def normalized_rst(name):
    return " ".join((SOURCES / name).read_text(encoding="utf-8").split())


def test_every_quote_is_in_its_file():
    assert len(QUOTES) == 20
    for key, record in QUOTES.items():
        path = SOURCES / record["file"]
        assert path.exists(), key
        if record["file"].endswith(".rst"):
            assert record["quote"] in normalized_rst(record["file"]), key
        else:
            assert record["quote"] in normalized_html(record["file"]), key


def test_rst_quotes_report_the_right_line():
    lines = (SOURCES / "cgroup-v2.rst").read_text(encoding="utf-8").splitlines()
    for key in ("cgroup_max", "cgroup_oom_kill"):
        record = QUOTES[key]
        start = record["line"] - 1
        window = " ".join(" ".join(lines[start:start + record["lines"]]).split())
        assert record["quote"] in window, key
        assert record["url"].startswith("https://docs.kernel.org/")


def test_all_quote_records_have_a_url():
    for key, record in QUOTES.items():
        assert record["url"].startswith("https://"), key
        assert record["kind"] == "documentation", key
