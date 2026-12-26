"""FastAPI app for the request.form(max_part_size=...) probe.

/form_param   a handler that declares a Form() parameter (FastAPI parses it itself)
/form_default a handler that takes the Request and calls await request.form() with no argument
/form_2m      the same, with await request.form(max_part_size=2 * 1024 * 1024)
"""
from __future__ import annotations

from fastapi import FastAPI, Form, Request

app = FastAPI()
RAISED_MAX_PART_SIZE = 2 * 1024 * 1024


@app.get("/health")
async def health():
    return {"ok": True}


@app.post("/form_param")
async def form_param(field: str = Form()):
    return {"field_bytes": len(field)}


async def read_form(request: Request, **kwargs) -> dict:
    parsed = await request.form(**kwargs)
    out = {"fields": len(parsed)}
    for key, value in parsed.items():
        out["field_bytes"] = len(value) if isinstance(value, str) else None
    return out


@app.post("/form_default")
async def form_default(request: Request):
    return await read_form(request)


@app.post("/form_2m")
async def form_2m(request: Request):
    return await read_form(request, max_part_size=RAISED_MAX_PART_SIZE)
