"""Paths and options.

Options are read from settings.txt in the project folder (KEY=value lines, see settings.example.txt).
Environment variables with the same names win over the file, which is handy in Docker.
"""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # the project folder (where app.py and settings.txt are)


def load_settings(path=ROOT / "settings.txt"):
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


load_settings()


def option(name, default=""):
    return os.environ.get(name, "").strip() or default


# Where recipes, videos, pictures, food databases and the encryption key are kept
DATA = Path(option("DATA_DIR", str(ROOT / "data"))).expanduser().resolve()
VIDEOS = DATA / "videos"
PICTURES = DATA / "pictures"
FOOD_DBS = DATA / "food_databases"
# Where the app looks for cookies.txt files from the browser extension (default: your Downloads folder)
COOKIES_FOLDER = option("COOKIES_FOLDER")

# Web server. 127.0.0.1 = only this computer can open the app; use 0.0.0.0 in Docker.
HOST = option("HOST", "127.0.0.1")
PORT = int(option("PORT", "8000"))
OPEN_BROWSER = option("OPEN_BROWSER", "yes").lower() not in ("0", "no", "false", "off")

GEMINI_MODEL = option("GEMINI_MODEL", "gemini-3.5-flash-lite")
GROQ_MODEL = option("GROQ_MODEL", "openai/gpt-oss-120b")
TAG_LANGUAGE = option("TAG_LANGUAGE", "English")  # language of ingredient tags and ingredient names
