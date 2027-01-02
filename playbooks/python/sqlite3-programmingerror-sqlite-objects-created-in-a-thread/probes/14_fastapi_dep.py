#!/usr/bin/env python3
"""The section 6.4 yield-dependency example, run against an empty database.

Copies sandbox/snippet_fastapi_dep.py into a fresh directory that has no app.db,
imports it and drives it with fastapi.testclient.TestClient: two POSTs, then GET /items.
"""
from __future__ import annotations

import importlib.util
import json
import os
import pathlib
import shutil
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "14_fastapi_dep.json"
SNIPPET = ROOT / "sandbox" / "snippet_fastapi_dep.py"


def main() -> None:
    from fastapi.testclient import TestClient

    workdir = pathlib.Path(tempfile.mkdtemp(prefix="fastapi-dep-"))
    old = os.getcwd()
    try:
        os.chdir(workdir)
        empty_before = not (workdir / "app.db").exists()
        spec = importlib.util.spec_from_file_location("snippet_fastapi_dep", SNIPPET)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        table_after_import = (workdir / "app.db").exists()
        client = TestClient(module.app)
        posts = [client.post(f"/items/{name}") for name in ("alpha", "beta")]
        listing = client.get("/items")
        report = {
            "empty_dir_before": empty_before,
            "db_created_on_import": table_after_import,
            "post_statuses": [response.status_code for response in posts],
            "post_bodies": [response.json() for response in posts],
            "get_status": listing.status_code,
            "get_rows": listing.json(),
            "ok": (empty_before and table_after_import
                   and all(response.status_code == 200 for response in posts)
                   and listing.status_code == 200
                   and listing.json() == [[1, "alpha"], [2, "beta"]]),
        }
    finally:
        os.chdir(old)
        shutil.rmtree(workdir, ignore_errors=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    if not report["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
