"""Every sentence the page quotes, checked against the file it came from.

Two sources: the configuration file that ships with Redis 6.2, and the current eviction page on
redis.io. The page's own sentences are shown with inline code markers; the comparison drops them,
because the HTML keeps them in separate elements.

    python3 probes/08_sources.py      # writes results/08_sources.json
"""
from __future__ import annotations

import html
import json
import pathlib
import re
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "08_sources.json"
SOURCES = ROOT / "sources"

FILES = {
    "conf62": ("https://raw.githubusercontent.com/redis/redis/6.2/redis.conf",
               "redis-6.2.conf.html", "text"),
    "eviction": ("https://redis.io/docs/latest/develop/reference/eviction/",
                 "eviction-page.html", "html"),
}

QUOTES = {
    "conf_no_suitable": ("conf62",
                         "Note: with any of the above policies, when there are no suitable keys "
                         "for eviction, Redis will return an error on write operations that "
                         "require more memory."),
    "conf_examples": ("conf62",
                      "A few examples are: SET, INCR, HSET, LPUSH, SUNIONSTORE, SORT (due to the "
                      "STORE argument), and EXEC (if the transaction includes any command that "
                      "requires memory)."),
    "conf_approximated": ("conf62",
                          "Both LRU, LFU and volatile-ttl are implemented using approximated "
                          "randomized algorithms."),
    "conf_samples": ("conf62",
                     "The default of 5 produces good enough results. 10 Approximates very closely "
                     "true LRU but costs more CPU. 3 is faster but not very accurate."),
    "conf_five_keys": ("conf62",
                       "By default Redis will check five keys and pick the one that was used least "
                       "recently, you can change the sample size using the following configuration "
                       "directive."),
    "conf_replica": ("conf62",
                     "Note that since the replica by default does not evict, it may end using more "
                     "memory than the one set via maxmemory"),
    "conf_replica_hint": ("conf62",
                          "if you have replicas attached it is suggested that you set a lower limit "
                          "for maxmemory so that there is some free RAM on the system for replica "
                          "output buffers"),
    "doc_volatile": ("eviction",
                     "The `volatile-xxx` policies behave like `noeviction` if no keys have an "
                     "associated expiration."),
    "doc_big_command": ("eviction",
                        "Note that when a command adds a lot of data to the cache (for example, a "
                        "big set intersection stored into a new key), this might temporarily exceed "
                        "the limit by a large amount."),
    "doc_buffer": ("eviction",
                   "The memory used by this buffer is not included in the total that is compared to "
                   "`maxmemory` to see if eviction is required."),
    "doc_dataset_field": ("eviction",
                          "`used_memory_dataset`: (`memory` section) The amount of memory used for "
                          "cached data. If this is greater than `maxmemory`, then the difference is "
                          "the amount by which `maxmemory` has been exceeded."),
    "doc_simulation": ("eviction",
                       "In simulations we found that using a power law access pattern, the "
                       "difference between true LRU and Redis approximation were minimal or "
                       "non-existent."),
}


def tidy(text: str) -> str:
    """One spelling of the same sentence: inline code markup, punctuation spacing, line wraps."""
    text = text.replace("`", "").replace("\u00a0", " ")
    text = re.sub(r"\s+([,.:;])", r"\1", text)
    text = text.replace("( ", "(").replace(" )", ")")
    return " ".join(text.split())


def normalise(text: str) -> str:
    return tidy(re.sub(r"<[^>]+>", " ", html.unescape(html.unescape(text))))


def conf_text(text: str) -> str:
    """The configuration file wraps at 80 columns behind a comment marker; undo both."""
    lines = [re.sub(r"^#\s?", "", line) for line in text.splitlines()]
    return tidy(" ".join(lines))


def fetch(name: str) -> str:
    url, filename, kind = FILES[name]
    path = SOURCES / filename
    if not path.exists():
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (research)"})
        with urllib.request.urlopen(request, timeout=60) as response:
            path.write_bytes(response.read())
    body = path.read_text(encoding="utf-8", errors="replace")
    return normalise(body) if kind == "html" else conf_text(body)


def main() -> None:
    bodies = {name: fetch(name) for name in FILES}
    quotes = {}
    missing = []
    for key, (source, quote) in QUOTES.items():
        needle = tidy(quote)
        index = bodies[source].find(needle)
        found = index != -1
        if not found:
            missing.append(key)
        quotes[key] = {
            "source": source,
            "url": FILES[source][0],
            "file": FILES[source][1],
            "quote": quote,
            "found": found,
        }
    record = {
        "sources": {name: {"url": url, "file": filename, "bytes": (SOURCES / filename).stat().st_size}
                    for name, (url, filename, _kind) in FILES.items()},
        "quotes": quotes,
        "quote_count": len(quotes),
        "found_count": len(quotes) - len(missing),
        "missing": missing,
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{record['found_count']} of {record['quote_count']} quotations found verbatim")
    if missing:
        raise SystemExit(f"not found: {missing}")


if __name__ == "__main__":
    main()
