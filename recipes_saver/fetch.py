"""Reading recipe web pages, YouTube/Facebook videos (yt-dlp) and YouTube cookies."""

import json
import os
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode, urljoin, urlsplit

from .config import DATA, ROOT
from .keys import gemini_key

BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Accept-Language": "sv-SE,sv;q=0.9,en;q=0.8",
    # Skips YouTube's EU cookie page so the real video page comes back
    "Cookie": "SOCS=CAI; CONSENT=YES+",
}


class VisibleText(HTMLParser):
    """Collects the text a person would see on the page."""

    SKIP = {"script", "style", "noscript", "svg", "template", "head"}

    def __init__(self):
        super().__init__()
        self.depth, self.parts = 0, []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.depth += 1
        elif tag in ("br", "p", "li", "div", "h1", "h2", "h3", "h4", "tr"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.depth:
            self.depth -= 1

    def handle_data(self, data):
        if not self.depth:
            self.parts.append(data)

    def text(self):
        return re.sub(r"\n\s*\n+", "\n", re.sub(r"[ \t\r\f\v]+", " ", "".join(self.parts))).strip()


# Facebook's own link-preview bot; Facebook shows it the post text instead of a login wall
PREVIEW_BOT = "facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php)"


def is_facebook(url):
    host = urlsplit(url).netloc.lower()
    return any(host == d or host.endswith("." + d) for d in ("facebook.com", "fb.watch", "fb.com"))


def fetch_page(url):
    """Opens a page as a normal browser, then as Facebook's preview bot (bot first for Facebook links)."""
    agents = [BROWSER_HEADERS, {**BROWSER_HEADERS, "User-Agent": PREVIEW_BOT}]
    if is_facebook(url):
        agents.reverse()
    best, error = "", None
    for headers in agents:
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read(4_000_000)
                charset = resp.headers.get_content_charset() or "utf-8"
            html = raw.decode(charset, errors="replace")
        except Exception as e:
            error = error or e
            continue
        if len(html) > len(best):
            best = html
        if len(page_text(html)) > 200:
            return html
    if not best and error:
        raise error
    return best


def youtube_id(url):
    """The video id of a YouTube link (watch, youtu.be, shorts, live), or None."""
    parts = urlsplit(url)
    host = parts.netloc.lower().split(":")[0]
    if host.endswith("youtu.be"):
        vid = parts.path.strip("/").split("/")[0]
    elif host == "youtube.com" or host.endswith(".youtube.com"):
        m = re.search(r"(?:^|&)v=([\w-]{11})", parts.query) or re.match(
            r"/(?:shorts|live|embed)/([\w-]{11})", parts.path
        )
        vid = m.group(1) if m else ""
    else:
        return None
    return vid if re.fullmatch(r"[\w-]{11}", vid or "") else None


def youtube_watch_url(url):
    vid = youtube_id(url)
    return f"https://www.youtube.com/watch?v={vid}" if vid else None


# YouTube cookies exported with the "Get cookies.txt LOCALLY" browser extension are picked up
# from your Downloads folder and moved here, then used for YouTube downloads.
YT_COOKIES = DATA / "youtube_cookies.txt"


def downloads_folder():
    custom = os.environ.get("COOKIES_FOLDER", "").strip()
    if custom:
        return Path(custom).expanduser()
    if os.name == "nt":  # Windows lets you move Downloads, so ask Windows where it is
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
            ) as k:
                value = winreg.QueryValueEx(k, "{374DE290-123F-4565-9164-39C4925E467B}")[0]
            return Path(os.path.expandvars(value))
        except Exception:
            pass
    return Path.home() / "Downloads"


def is_youtube_cookie_file(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read(500_000)
    except OSError:
        return False
    lines = [x for x in text.splitlines() if x and not x.startswith("#")]
    return any(".youtube.com\t" in x and x.count("\t") >= 6 for x in lines)


def import_youtube_cookies():
    """Moves the newest YouTube cookies export from Downloads into the app. True if one was found."""
    folder = downloads_folder()
    have = YT_COOKIES.stat().st_mtime if YT_COOKIES.exists() else 0
    try:
        found = sorted(
            (f for f in folder.glob("*.txt") if "cookie" in f.name.lower() and f.stat().st_mtime > have),
            key=lambda f: f.stat().st_mtime,
            reverse=True,
        )
    except OSError:
        return False
    for f in found:
        if is_youtube_cookie_file(f):
            shutil.move(str(f), str(YT_COOKIES))  # moved, not copied: the file holds your YouTube login
            return True
    return False


def ytdlp_options(url="", **extra):
    class Quiet:  # errors are shown in the app, so keep the console window clean
        def debug(self, msg):
            pass

        info = warning = error = debug

    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "socket_timeout": 30,
        "updatetime": False,
        "logger": Quiet(),
    }
    browser = os.environ.get("COOKIES_FROM_BROWSER", "").strip().lower()
    if browser:
        opts["cookiesfrombrowser"] = (browser,)
    cookie_file = os.environ.get("COOKIES_FILE", "").strip()
    if cookie_file:
        path = Path(cookie_file) if Path(cookie_file).is_absolute() else ROOT / cookie_file
        opts["cookiefile"] = str(path)
    elif youtube_id(url) and YT_COOKIES.exists():
        opts["cookiefile"] = str(YT_COOKIES)
    try:  # Deno lets yt-dlp read YouTube properly; it comes from requirements.txt
        from deno import find_deno_bin

        opts["js_runtimes"] = {"deno": {"path": find_deno_bin()}}
    except Exception:
        pass
    try:  # ffmpeg joins YouTube's separate picture and sound into one .mp4
        import imageio_ffmpeg

        opts["ffmpeg_location"] = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        pass
    opts.update(extra)
    return opts


def short_error(e):
    msg = re.sub(r"\x1b\[[0-9;]*m", "", str(e)).replace("ERROR: ", "")
    return msg.splitlines()[0][:300] if msg else type(e).__name__


def comments_text(comments, limit=12000):
    """Recipe-relevant comments: pinned and uploader's own first, then the top ones from viewers."""
    pinned, uploader, others = [], [], []
    for c in comments or []:
        text = (c.get("text") or "").strip()
        if not text:
            continue
        if c.get("is_pinned"):
            pinned.append(text)
        elif c.get("author_is_uploader"):
            uploader.append(text)
        elif len(others) < 15:
            others.append(f"{c.get('author') or 'viewer'}: {text}")
    out = []
    if pinned:
        out.append("PINNED COMMENT (usually by the uploader, often holds the full recipe):\n" + "\n---\n".join(pinned))
    if uploader:
        out.append("COMMENTS BY THE UPLOADER:\n" + "\n---\n".join(uploader))
    if others:
        out.append(
            "TOP COMMENTS FROM VIEWERS (not the recipe; only use if the uploader confirms):\n" + "\n".join(others)
        )
    return "\n\n".join(out)[:limit]


def video_text(url):
    """Title, description and (for YouTube) the pinned/uploader comments, read with yt-dlp."""
    import yt_dlp

    extra = {}
    if youtube_id(url):  # the recipe is often in a pinned comment
        url = youtube_watch_url(url)
        extra = {
            "getcomments": True,
            "extractor_args": {"youtube": {"max_comments": ["40", "40", "0", "0"], "comment_sort": ["top"]}},
        }
    with yt_dlp.YoutubeDL(ytdlp_options(url, skip_download=True, **extra)) as ydl:
        info = ydl.extract_info(url, download=False)
    if info.get("entries"):
        info = next((e for e in info["entries"] if e), info)
    parts = []
    for key, label in (("title", "VIDEO TITLE"), ("description", "VIDEO DESCRIPTION"), ("uploader", "POSTED BY")):
        if info.get(key):
            parts.append(f"{label}:\n{info[key]}")
    if info.get("comments"):
        parts.append(comments_text(info["comments"]))
    return "\n\n".join(p for p in parts if p)


def youtube_api_text(url):
    """Backup when YouTube blocks yt-dlp: the official YouTube Data API with your Google key.
    Works if "YouTube Data API v3" is enabled for the key (YOUTUBE_API_KEY, else your Gemini key)."""
    vid = youtube_id(url)
    key = os.environ.get("YOUTUBE_API_KEY") or gemini_key()
    if not vid or not key:
        return ""

    def get(path, **params):
        q = urlencode({**params, "key": key})
        with urllib.request.urlopen(f"https://www.googleapis.com/youtube/v3/{path}?{q}", timeout=20) as r:
            return json.load(r)

    items = get("videos", part="snippet", id=vid).get("items") or []
    if not items:
        return ""
    snip = items[0]["snippet"]
    parts = [f"VIDEO TITLE:\n{snip.get('title', '')}", f"VIDEO DESCRIPTION:\n{snip.get('description', '')}"]
    channel = snip.get("channelId")
    comments = []
    try:
        threads = (
            get(
                "commentThreads", part="snippet", videoId=vid, order="relevance", maxResults=40, textFormat="plainText"
            ).get("items")
            or []
        )
        for t in threads:
            c = t["snippet"]["topLevelComment"]["snippet"]
            comments.append(
                {
                    "text": c.get("textDisplay"),
                    "author": c.get("authorDisplayName"),
                    "author_is_uploader": (c.get("authorChannelId") or {}).get("value") == channel,
                }
            )
    except Exception:
        pass  # comments turned off
    parts.append(comments_text(comments))
    return "\n\n".join(p for p in parts if p)


def cover_image(html, base):
    """The page's main photo: recipe data first, then the og:image / twitter:image tags."""
    for block in re.findall(r"<script[^>]+application/ld\+json[^>]*>(.*?)</script>", html, re.S | re.I):
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        stack = [data]
        while stack:
            item = stack.pop()
            if isinstance(item, list):
                stack.extend(item)
            elif isinstance(item, dict):
                kind = item.get("@type")
                if kind == "Recipe" or (isinstance(kind, list) and "Recipe" in kind):
                    img = item.get("image")
                    if isinstance(img, list):
                        img = img[0] if img else None
                    if isinstance(img, dict):
                        img = img.get("url")
                    if isinstance(img, str) and img.strip():
                        return urljoin(base, unescape(img.strip()))
                stack.extend(v for v in item.values() if isinstance(v, (list, dict)))
    for tag in re.findall(r"<meta\b[^>]*>", html, re.I):
        attrs = {k.lower(): unescape(v) for k, v in re.findall(r'([\w:-]+)\s*=\s*["\']([^"\']*)["\']', tag)}
        if (attrs.get("property") or attrs.get("name") or "").lower() in (
            "og:image",
            "og:image:url",
            "twitter:image",
        ) and attrs.get("content", "").strip():
            return urljoin(base, attrs["content"].strip())
    return ""


def page_text(html):
    """Pulls the useful recipe text out of a web page: recipe data, video description and visible text."""
    found = []
    title = re.search(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']*)', html, re.I)
    if title:
        found.append("PAGE TITLE: " + unescape(title.group(1)))
    # Recipe sites often include the full recipe as structured data
    for block in re.findall(r"<script[^>]+application/ld\+json[^>]*>(.*?)</script>", html, re.S | re.I):
        if "recipe" in block.lower():
            found.append("RECIPE DATA: " + block.strip()[:20000])
    # YouTube keeps the full video description in the page's JSON
    m = re.search(r'"shortDescription":"((?:[^"\\]|\\.)*)"', html)
    if m:
        try:
            found.append("VIDEO DESCRIPTION:\n" + json.loads('"' + m.group(1) + '"'))
        except ValueError:
            pass
    for prop in ("og:description", "description"):
        m = re.search(rf'<meta[^>]+(?:property|name)=["\']{prop}["\'][^>]+content=["\']([^"\']*)', html, re.I)
        if m:
            found.append("SHORT DESCRIPTION: " + unescape(m.group(1)))
            break
    parser = VisibleText()
    try:
        parser.feed(html)
        found.append("VISIBLE PAGE TEXT:\n" + parser.text()[:30000])
    except Exception:
        pass
    return "\n\n".join(found)


def clean_link(link):
    link = link.strip()
    if link and not link.lower().startswith(("http://", "https://")):
        link = "https://" + link
    return link
