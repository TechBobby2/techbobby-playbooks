"""FastAPI app for the Starlette form-parser probe."""
from __future__ import annotations

from fastapi import FastAPI, Request

app = FastAPI()


@app.get("/health")
async def health():
    return {"ok": True}


@app.post("/raw")
async def raw(request: Request):
    body = await request.body()
    return {"received": len(body)}


@app.post("/form")
async def form(request: Request):
    parsed = await request.form()
    out = {}
    for key, value in parsed.items():
        if hasattr(value, "read"):
            data = await value.read()
            out[key] = {"file": True, "bytes": len(data),
                        "rolled": bool(getattr(getattr(value, "file", None), "_rolled", False))}
        else:
            out[key] = {"file": False, "bytes": len(value)}
    return out
