from __future__ import annotations

import logging
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.exc import IntegrityError

from .api import assist, audit, auth, firm, mocks, money, practice, tax
from .config import ROOT

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
lg = logging.getLogger("ca360")
WEB = (ROOT / "web").resolve()

app = FastAPI(title="VTAB CA360 AI", version="1.0.0", docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")
for mod in (auth, firm, practice, audit, tax, money, assist, mocks):
    app.include_router(mod.r, prefix="/api/v1")

CSP = "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"


@app.middleware("http")
async def guard(req: Request, call_next):
    rid, t0 = uuid.uuid4().hex[:12], time.perf_counter()
    api = req.url.path.startswith("/api/v1")
    if api and req.method not in ("GET", "HEAD", "OPTIONS") and req.headers.get("x-ca360") != "1":
        res = JSONResponse({"detail": "Request blocked."}, 403)  # other websites cannot set this header
    else:
        try:
            res = await call_next(req)
        except Exception:
            lg.exception("request %s failed: %s %s", rid, req.method, req.url.path)
            res = JSONResponse({"detail": f"Something went wrong. Reference {rid}."}, 500)
    res.headers.update({"X-Request-ID": rid, "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer"})
    if not req.url.path.startswith("/api/docs"):
        res.headers["Content-Security-Policy"] = CSP
    if api:
        res.headers.setdefault("Cache-Control", "no-store")
        path = "/api/v1/files/…" if "/files/" in req.url.path else "/api/v1/auth/invitation/…" if "/invitation/" in req.url.path else req.url.path
        lg.info("%s %s %s %s %dms", rid, req.method, path, res.status_code, (time.perf_counter() - t0) * 1000)
    return res


@app.exception_handler(RequestValidationError)
async def invalid(_: Request, e: RequestValidationError):
    x = e.errors()[0]
    name = str(x["loc"][-1])
    field = name.upper() if name in ("pan", "tan", "cin", "gstin", "udin", "frn") else name.removesuffix("_id").replace("_", " ").capitalize()
    msg = f"{field} is not in the right format." if x["type"] == "string_pattern_mismatch" else f"{field} is required." if x["type"] == "missing" else f"{field}: {x['msg']}"
    return JSONResponse({"detail": msg}, 422)


@app.exception_handler(IntegrityError)
async def conflict(_: Request, e: IntegrityError):
    lg.warning("integrity error: %s", type(e.orig).__name__)
    return JSONResponse({"detail": "This conflicts with a saved record. Refresh and try again."}, 409)


@app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
def web(path: str):
    if path.startswith("api/"):
        return JSONResponse({"detail": "Not found."}, 404)
    p = (WEB / path).resolve()
    if p.name.startswith("__next.") and not p.exists():  # a build made on Windows saves these preload files in folders
        stem = p.name.removesuffix(".txt").removeprefix("__next.").replace(".", "/")
        p = (p.parent / f"__next.{stem}.txt").resolve()
    if not p.is_relative_to(WEB):
        return JSONResponse({"detail": "Not found."}, 404)
    if p.is_dir():
        p = p / "index.html"
    if not p.is_file():
        p = Path(WEB / "404.html")
        if not p.is_file():
            return JSONResponse({"detail": "The web interface is not built. Run: py run.py --rebuild-ui"}, 503)
        return FileResponse(p, 404)
    return FileResponse(p, headers={"Cache-Control": "public, max-age=31536000, immutable" if "/_next/static/" in f"/{path}" else "no-store, max-age=0, must-revalidate"})


