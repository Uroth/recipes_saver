"""Creates the web app and starts it."""

import logging
import threading
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles

from .config import COOKIES_FOLDER, FOOD_DBS, HOST, OPEN_BROWSER, PICTURES, PORT, VIDEOS
from .db import init_db
from .fooddb import import_missing_food_dbs
from .media import clean_pending
from .routes import categories, detect, home, ingredients, macros, recipes, settings
from .ui import STATIC_DIR

for folder in (VIDEOS, PICTURES, FOOD_DBS, *([Path(COOKIES_FOLDER)] if COOKIES_FOLDER else [])):
    folder.mkdir(parents=True, exist_ok=True)
init_db()
clean_pending()  # at start-up no form can still be using a downloaded file

# Browsers drop video connections while playing; Windows logs that as an error
logging.getLogger("asyncio").addFilter(
    lambda record: not (record.exc_info and isinstance(record.exc_info[1], ConnectionResetError))
)

app = FastAPI(title="Recipes Saver")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.mount("/videos", StaticFiles(directory=VIDEOS), name="videos")
app.mount("/pictures", StaticFiles(directory=PICTURES), name="pictures")
for module in (home, recipes, macros, ingredients, detect, categories, settings):
    app.include_router(module.router)


@app.middleware("http")
async def same_origin_only(request: Request, call_next):
    """Stops other websites from posting forms to this app."""
    origin = request.headers.get("origin")
    if request.method == "POST" and origin and urlsplit(origin).netloc != request.headers.get("host"):
        return PlainTextResponse("Blocked", status_code=403)
    return await call_next(request)


def run():
    threading.Thread(target=import_missing_food_dbs, daemon=True).start()
    if OPEN_BROWSER:
        shown = "127.0.0.1" if HOST in ("0.0.0.0", "::") else HOST
        threading.Timer(1.5, webbrowser.open, [f"http://{shown}:{PORT}"]).start()
    uvicorn.run(app, host=HOST, port=PORT, timeout_graceful_shutdown=2)
