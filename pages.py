from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

WEB = Path(__file__).resolve().parent / "web"
SHARED = ("api.js", "charts.js", "dom.js", "logic.js", "style.css", "heart.svg")
# Set here because Windows can report .js as plain text, and browsers then refuse to run it.
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml"}
MAX_BODY = 100_000


def add_pages(app: FastAPI, name: str):
    """Serve web/<name>.html at / with its scripts, and send every error as JSON. Only the files listed here can be downloaded."""
    files = {file: file for file in (f"{name}.js", *SHARED)} | {"": f"{name}.html"}

    @app.middleware("http")
    async def protect(request: Request, call_next):
        if "transfer-encoding" in request.headers:  # no declared size, so the limit below couldn't be checked
            return JSONResponse({"error": "Send the request with a Content-Length."}, status_code=411)
        if int(request.headers.get("content-length") or 0) > MAX_BODY:
            return JSONResponse({"error": "That request is too large."}, status_code=413)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"  # share links hold a secret token in the address
        response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api/") else "no-cache"
        return response

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        body = exc.detail if isinstance(exc.detail, dict) else {"error": exc.detail}
        return JSONResponse(body, status_code=exc.status_code, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def bad_request(request: Request, exc: RequestValidationError):
        details = {next((p for p in e["loc"][1:] if isinstance(p, str)), "body"): e["msg"] for e in exc.errors()}
        return JSONResponse({"error": "Invalid request.", "details": details},
                            status_code=400)

    @app.exception_handler(Exception)
    async def server_error(request: Request, exc: Exception):
        return JSONResponse({"error": "Something went wrong on the server."}, status_code=500)

    @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    @app.api_route("/{file}", methods=["GET", "HEAD"], include_in_schema=False)
    def page(file: str = ""):
        if file not in files:
            raise HTTPException(404, "Not found.")
        path = WEB / files[file]
        return FileResponse(path, media_type=TYPES[path.suffix], headers={
            "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
