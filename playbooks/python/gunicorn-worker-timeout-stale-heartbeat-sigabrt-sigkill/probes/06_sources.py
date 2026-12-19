"""The quotations: gunicorn 27.0.1 and uvicorn 0.54.0 source lines, the settings text that
ships in gunicorn/config.py, and the rendered reference page.

Files are read from sources/ and located by whitespace-insensitive substring search; a
source quote's line number is computed from the match, never typed by hand.

    python3 probes/06_sources.py     # -> results/06_sources.json
"""
from __future__ import annotations

import html
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCES = ROOT / "sources"
sys.path.insert(0, str(HERE))

import gprobe  # noqa: E402

OUT = gprobe.RESULTS / "06_sources.json"
SETTINGS_URL = "https://gunicorn.org/reference/settings/"

# key, kind, file, quote
QUOTES = [
    # gunicorn 27.0.1: the arbiter
    ("murder_check", "src", "gunicorn_arbiter.py",
     "if time.monotonic() - worker.tmp.last_update() <= self.timeout:"),
    ("murder_log", "src", "gunicorn_arbiter.py",
     'self.log.critical("WORKER TIMEOUT (pid:%s)", pid)'),
    ("murder_abort", "src", "gunicorn_arbiter.py",
     "self.kill_worker(pid, signal.SIGABRT)"),
    ("murder_kill", "src", "gunicorn_arbiter.py",
     "self.kill_worker(pid, signal.SIGKILL)"),
    ("murder_body", "src", "gunicorn_arbiter.py",
     "if not worker.aborted: self.log.critical(\"WORKER TIMEOUT (pid:%s)\", pid) "
     "worker.aborted = True self.kill_worker(pid, signal.SIGABRT) else: "
     "self.kill_worker(pid, signal.SIGKILL)"),
    ("sigkill_msg", "src", "gunicorn_arbiter.py",
     'msg += " Perhaps out of memory?"'),
    ("signal_fmt", "src", "gunicorn_arbiter.py",
     'msg = "Worker (pid:%s) was sent %s!"'),
    ("exitcode_log", "src", "gunicorn_arbiter.py",
     'self.log.error("Worker (pid:%s) exited with code %s.",'),
    ("halt_boot", "src", "gunicorn_arbiter.py",
     "raise HaltServer(reason, self.WORKER_BOOT_ERROR)"),
    ("boot_error_code", "src", "gunicorn_arbiter.py",
     "WORKER_BOOT_ERROR = 3"),
    ("tick_def", "src", "gunicorn_arbiter.py",
     "def wait_for_signals(self, timeout=1.0):"),
    ("tick_get", "src", "gunicorn_arbiter.py",
     "sig = self.SIG_QUEUE.get(block=True, timeout=timeout)"),
    ("loop_murder", "src", "gunicorn_arbiter.py",
     "self.murder_workers()"),
    ("graceful_limit", "src", "gunicorn_arbiter.py",
     "limit = time.time() + self.cfg.graceful_timeout"),
    ("stop_sigkill", "src", "gunicorn_arbiter.py",
     "self.kill_workers(signal.SIGKILL)"),
    ("half_timeout", "src", "gunicorn_arbiter.py",
     "self.app, self.timeout / 2.0,"),
    ("preload_call", "src", "gunicorn_arbiter.py",
     "if self.cfg.preload_app: self.app.wsgi()"),
    # gunicorn 27.0.1: workers/base.py
    ("notify_doc", "src", "gunicorn_workers_base.py",
     "Your worker subclass must arrange to have this method called once every "
     "``self.timeout`` seconds. If you fail in accomplishing this task, the master process "
     "will murder your workers."),
    ("notify_call", "src", "gunicorn_workers_base.py", "self.tmp.notify()"),
    ("sigabrt_handler", "src", "gunicorn_workers_base.py",
     "signal.signal(signal.SIGABRT, self.handle_abort)"),
    ("handle_abort_body", "src", "gunicorn_workers_base.py",
     "def handle_abort(self, sig, frame): self.alive = False "
     "self.cfg.worker_abort(self) sys.exit(1)"),
    ("sigterm_handler", "src", "gunicorn_workers_base.py",
     "signal.signal(signal.SIGTERM, self.handle_exit)"),
    ("siginterrupt", "src", "gunicorn_workers_base.py",
     "signal.siginterrupt(signal.SIGTERM, False)"),
    ("handle_exit_body", "src", "gunicorn_workers_base.py",
     "def handle_exit(self, sig, frame): self.alive = False"),
    # gunicorn 27.0.1: workers/workertmp.py
    ("tmp_mkstemp", "src", "gunicorn_workers_workertmp.py",
     'fd, name = tempfile.mkstemp(prefix="wgunicorn-", dir=fdir)'),
    ("tmp_unlink", "src", "gunicorn_workers_workertmp.py", "util.unlink(name)"),
    ("tmp_notify_body", "src", "gunicorn_workers_workertmp.py",
     "def notify(self): new_time = time.monotonic() "
     "os.utime(self._tmp.fileno(), (new_time, new_time))"),
    ("tmp_last_body", "src", "gunicorn_workers_workertmp.py",
     "return os.fstat(self._tmp.fileno()).st_mtime"),
    # gunicorn 27.0.1: workers/sync.py
    ("sync_wait_body", "src", "gunicorn_workers_sync.py",
     "def wait(self, timeout): try: self.notify() "
     "ret = select.select(self.wait_fds, [], [], timeout)"),
    ("sync_accept_body", "src", "gunicorn_workers_sync.py",
     "self.handle(listener, client, addr)"),
    ("sync_sysexit", "src", "gunicorn_workers_sync.py",
     "except (Exception, SystemExit):"),
    ("sync_headers_sent", "src", "gunicorn_workers_sync.py",
     "if resp and resp.headers_sent:"),
    ("sync_stopiteration", "src", "gunicorn_workers_sync.py",
     "raise StopIteration()"),
    # gunicorn 27.0.1: workers/gthread.py
    ("gthread_notify_body", "src", "gunicorn_workers_gthread.py",
     "while self.alive: # Notify the arbiter we are alive self.notify()"),
    ("gthread_wait", "src", "gunicorn_workers_gthread.py",
     "self.wait_for_and_dispatch_events(timeout=1.0)"),
    # uvicorn 0.54.0
    ("uvicorn_timeout_notify", "src", "uvicorn_workers.py",
     '"timeout_notify": self.timeout,'),
    ("uvicorn_callback", "src", "uvicorn_workers.py",
     '"callback_notify": self.callback_notify,'),
    ("uvicorn_reset_signals", "src", "uvicorn_workers.py",
     "for s in self.SIGNALS: signal.signal(s, signal.SIG_DFL)"),
    ("uvicorn_callback_body", "src", "uvicorn_workers.py",
     "async def callback_notify(self) -> None: self.notify()"),
    ("uvicorn_tick_gate", "src", "uvicorn_server.py", "if counter % 10 == 0:"),
    ("uvicorn_notify_check", "src", "uvicorn_server.py",
     "if current_time - self.last_notified > self.config.timeout_notify:"),
    ("uvicorn_sleep", "src", "uvicorn_server.py", "await asyncio.sleep(0.1)"),
    # the settings text that ships inside gunicorn 27.0.1
    ("cfg_timeout_heartbeat", "src", "gunicorn_config.py",
     "Workers silent for more than this many seconds are killed and restarted. "
     "The master checks each worker's heartbeat file; a worker that does not update it "
     "within this timeout is considered silent. Idle workers keep updating their heartbeat "
     "while waiting for requests."),
    ("cfg_timeout_zero", "src", "gunicorn_config.py",
     "Value is a positive number or 0. Setting it to 0 has the effect of infinite timeouts "
     "by disabling timeouts for all workers entirely."),
    ("cfg_timeout_nonsync", "src", "gunicorn_config.py",
     "For the non sync workers it just means that the worker process is still communicating "
     "and is not tied to the length of time required to handle a single request."),
    ("cfg_graceful", "src", "gunicorn_config.py",
     "After receiving a restart signal, workers have this much time to finish serving "
     "requests. Workers still alive after the timeout (starting from the receipt of the "
     "restart signal) are force killed."),
    ("cfg_preload", "src", "gunicorn_config.py",
     "Load application code before the worker processes are forked."),
    # the rendered reference page
    ("site_timeout_heartbeat", "doc", "gunicorn-settings.html",
     "Workers silent for more than this many seconds are killed and restarted. "
     "The master checks each worker's heartbeat file; a worker that does not update it "
     "within this timeout is considered silent."),
    ("site_graceful", "doc", "gunicorn-settings.html",
     "After receiving a restart signal, workers have this much time to finish serving "
     "requests. Workers still alive after the timeout (starting from the receipt of the "
     "restart signal) are force killed."),
    # the built-in asgi worker (gunicorn 24+) and the uvicorn-worker split
    ("gunicorn_asgi_map", "src", "gunicorn_workers_init.py",
     '"asgi": "gunicorn.workers.gasgi.ASGIWorker",'),
    ("gunicorn_asgi_docstring", "src", "gunicorn_workers_gasgi.py",
     "Provides native asyncio-based ASGI support using gunicorn's own HTTP parsing "
     "infrastructure."),
    ("uvicorn_workers_deprecation", "src", "uvicorn_workers.py",
     "The `uvicorn.workers` module is deprecated. Please use `uvicorn-worker` package "
     "instead."),
    ("uvicorn_worker_timeout_notify", "src", "uvicorn_worker_workers.py",
     '"timeout_notify": self.timeout,'),
    ("gunicorn_asgi_page", "doc", "gunicorn-asgi.html",
     "Gunicorn includes a native ASGI worker that enables running async Python web "
     "frameworks like FastAPI, Starlette, and Quart without external dependencies like "
     "Uvicorn."),
    ("gunicorn_news_beta", "doc", "gunicorn-news.md", "ASGI Worker (Beta)"),
    ("gunicorn_news_stable", "doc", "gunicorn-news.md",
     "Promoted from beta to stable"),
    ("uvicorn_deploy_deprecation", "doc", "uvicorn-deployment.html",
     "The uvicorn.workers module is deprecated and will be removed in a future release. "
     "You should use the uvicorn-worker package instead."),
]

URLS = {
    "gunicorn_arbiter.py": "https://github.com/benoitc/gunicorn/blob/27.0.1/gunicorn/arbiter.py",
    "gunicorn_config.py": "https://github.com/benoitc/gunicorn/blob/27.0.1/gunicorn/config.py",
    "gunicorn_workers_base.py":
        "https://github.com/benoitc/gunicorn/blob/27.0.1/gunicorn/workers/base.py",
    "gunicorn_workers_sync.py":
        "https://github.com/benoitc/gunicorn/blob/27.0.1/gunicorn/workers/sync.py",
    "gunicorn_workers_gthread.py":
        "https://github.com/benoitc/gunicorn/blob/27.0.1/gunicorn/workers/gthread.py",
    "gunicorn_workers_workertmp.py":
        "https://github.com/benoitc/gunicorn/blob/27.0.1/gunicorn/workers/workertmp.py",
    "gunicorn_workers_init.py":
        "https://github.com/benoitc/gunicorn/blob/27.0.1/gunicorn/workers/__init__.py",
    "gunicorn_workers_gasgi.py":
        "https://github.com/benoitc/gunicorn/blob/27.0.1/gunicorn/workers/gasgi.py",
    "uvicorn_workers.py": "https://github.com/encode/uvicorn/blob/0.54.0/uvicorn/workers.py",
    "uvicorn_server.py": "https://github.com/encode/uvicorn/blob/0.54.0/uvicorn/server.py",
    "uvicorn_worker_workers.py":
        "https://github.com/Kludex/uvicorn-worker/blob/main/uvicorn_worker/_workers.py",
    "gunicorn-news.md":
        "https://github.com/benoitc/gunicorn/blob/master/docs/content/news.md",
    "gunicorn-asgi.html": "https://gunicorn.org/asgi/",
    "uvicorn-deployment.html": "https://uvicorn.dev/deployment/",
}


def source_text(name: str) -> str:
    return (SOURCES / name).read_text(encoding="utf-8", errors="replace")


def page_text(name: str) -> str:
    raw = source_text(name)
    raw = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw, flags=re.S | re.I)
    raw = re.sub(r"<[^>]+>", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(raw))


def find_quote(text: str, quote: str) -> re.Match | None:
    pattern = re.compile(r"\s+".join(re.escape(word) for word in quote.split()))
    return pattern.search(text)


def main() -> None:
    import gunicorn
    import uvicorn

    records = []
    for key, kind, name, quote in QUOTES:
        if kind == "src":
            text = source_text(name)
            match = find_quote(text, quote)
            line = None if match is None else text[:match.start()].count("\n") + 1
            url = URLS.get(name)
            if url is None:
                url = f"https://github.com/benoitc/gunicorn/blob/27.0.1/gunicorn/{name}"
                if name.startswith("uvicorn"):
                    url = f"https://github.com/encode/uvicorn/blob/0.54.0/uvicorn/{name}"
            records.append({
                "key": key, "kind": kind, "file": name, "line": line, "url": url,
                "quote": " ".join(quote.split()), "found": match is not None,
                "chars": len(" ".join(quote.split())),
                "raw": None if match is None else match.group(0),
                "matched": None if match is None else " ".join(match.group(0).split())[:200],
            })
        else:
            text = page_text(name)
            match = find_quote(text, quote)
            records.append({
                "key": key, "kind": kind, "file": name, "line": None,
                "url": URLS.get(name, SETTINGS_URL),
                "quote": " ".join(quote.split()), "found": match is not None,
                "chars": len(" ".join(quote.split())),
                "matched": None if match is None else " ".join(match.group(0).split())[:200],
            })
    missing = [record["key"] for record in records if not record["found"]]
    record = {
        "versions": {"gunicorn": gunicorn.__version__, "uvicorn": uvicorn.__version__},
        "quotes": records,
        "total": len(records),
        "verified": len(records) - len(missing),
        "missing": missing,
    }
    gprobe.write_result("06_sources.json", record)
    print(f"verified {record['verified']}/{record['total']} quotes; missing={missing}")
    for item in records:
        if not item["found"]:
            print("  MISSING", item["key"], item["file"], "|", item["quote"][:80])


if __name__ == "__main__":
    main()
