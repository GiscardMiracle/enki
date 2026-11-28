"""ENKI web application: JSON API under /api, the React app everywhere else."""
import asyncio
import logging
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import auth, config, db, owner, tasks
from .api import assignments, defenses, exams, groups, integrations, results, users

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

WEB_DIST = Path(__file__).resolve().parent.parent / "web" / "dist"


def _secret() -> str:
    if config.SECRET:
        return config.SECRET
    config.ensure_dirs()
    p = config.DATA_DIR / ".secret"
    if not p.exists():
        p.write_text(secrets.token_hex(32))
        p.chmod(0o600)
    return p.read_text().strip()


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init()
    owner.bootstrap()
    background = [asyncio.create_task(tasks.worker()), asyncio.create_task(tasks.reconciler())]
    yield
    for t in background:
        t.cancel()


app = FastAPI(title="ENKI", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    SessionMiddleware, secret_key=_secret(), session_cookie="enki_session",
    max_age=config.SESSION_DAYS * 24 * 3600, same_site="lax", https_only=config.HTTPS,
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


app.add_exception_handler(users._DryRun, users.dry_run_handler)
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(groups.router)
app.include_router(assignments.router)
app.include_router(assignments.student_router)
app.include_router(defenses.router)
app.include_router(defenses.student_router)
app.include_router(integrations.router)
app.include_router(results.router)
app.include_router(exams.router)
app.include_router(exams.student_router)


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/overview")
def overview(v: auth.Viewer = Depends(auth.require_staff)):
    with db.read() as c:
        count = lambda sql, *a: c.execute(sql, *a).fetchone()[0]  # noqa: E731
        return {
            "students": count("SELECT COUNT(*) FROM users WHERE kind='student' AND active=1"),
            "staff": count("SELECT COUNT(*) FROM users WHERE kind='staff' AND active=1"),
            "pending": count(
                "SELECT COUNT(*) FROM users u WHERE is_owner=0 AND active=1 "
                "AND NOT EXISTS (SELECT 1 FROM group_members m WHERE m.user_id=u.id)"
            ),
            "invited": count("SELECT COUNT(*) FROM users WHERE password_hash IS NULL AND active=1"),
            "student_groups": count("SELECT COUNT(*) FROM groups WHERE kind='students'"),
            "staff_groups": count("SELECT COUNT(*) FROM groups WHERE kind='staff'"),
        }


@app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
def api_not_found(rest: str):
    raise HTTPException(404, "Not found.")


# ---------------- single-page app ----------------

if (WEB_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    """Static files from web/dist when they exist, index.html otherwise (client-side routing)."""
    if not WEB_DIST.is_dir():
        return JSONResponse({"detail": "Frontend not built: run `npm run build` in web/."}, status_code=503)
    target = (WEB_DIST / path).resolve()
    if path and target.is_file() and WEB_DIST in target.parents:
        return FileResponse(target)
    return FileResponse(WEB_DIST / "index.html", headers={"Cache-Control": "no-cache"})
