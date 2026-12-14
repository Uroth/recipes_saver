"""Auto-detect from a link, video download, cover pictures and re-tagging."""

import re
import threading
import urllib.error
import urllib.parse
import urllib.request
import uuid

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import JSONResponse

from ..ai import ask_gemini
from ..config import PICTURES, VIDEOS
from ..db import db
from ..fetch import (
    BROWSER_HEADERS,
    YT_COOKIES,
    clean_link,
    cover_image,
    fetch_page,
    import_youtube_cookies,
    is_facebook,
    page_text,
    short_error,
    video_text,
    youtube_api_text,
    youtube_id,
    youtube_watch_url,
    ytdlp_options,
)
from ..media import PENDING, PENDING_PIC, clean_pending, store_picture
from ..prefs import video_quality
from ..prompts import (
    INGREDIENT_TAG_SCHEMA,
    RETAG_SCHEMA_FIELDS,
    category_fields,
    ingredient_rules,
    recipe_prompt,
    recipe_schema,
    tidy_result,
)
from ..tags import category_list, get_recipe, set_tags, smart_tags

router = APIRouter()


@router.post("/detect")
def detect(link: str = Body(""), description: str = Body("")):
    link, description = clean_link(link), description.strip()
    if not link and not description:
        raise HTTPException(400, "Paste a link or a description first.")
    parts, problems, image_url = [], [], ""
    if description:
        parts.append("DESCRIPTION PASTED BY USER:\n" + description)
    if link:
        try:
            parts.append(video_text(link))
        except Exception as e:
            problems.append(f"Video reader: {short_error(e)}")
            if youtube_id(link):  # YouTube blocked yt-dlp: try Google's official YouTube API instead
                try:
                    parts.append(youtube_api_text(link))
                except Exception as e2:
                    code = getattr(e2, "code", "")
                    problems.append("YouTube API: " + ("not enabled for your key" if code == 403 else short_error(e2)))
        try:
            html = fetch_page(link)
            parts.append(page_text(html))
            if not youtube_id(link) and not is_facebook(link):  # recipe websites: grab the cover photo
                image_url = cover_image(html, link)
        except Exception as e:
            problems.append(f"Page: {getattr(e, 'reason', None) or short_error(e)}")
    text = "\n\n".join(p for p in parts if p)
    hint = (
        " If the post is private or needs a login, set COOKIES_FROM_BROWSER in settings.txt, "
        "or paste the description into the box below and press Auto-detect again."
    )
    with db() as con:
        cats, ing_rules = category_list(con), ingredient_rules(con)
    video = youtube_watch_url(link) if link else None
    if video:  # Gemini watches the YouTube video itself: no cookies needed, and it hears spoken ingredients
        try:
            result = ask_gemini(
                recipe_prompt(cats, text[:30000], ing_rules, video=True), recipe_schema(cats), video_url=video
            )
            if result.get("found") and result.get("ingredients"):
                with db() as con:
                    return JSONResponse(tidy_result(con, result))
            problems.append("Gemini watched the video but found no recipe in it.")
        except HTTPException as e:
            problems.append(f"Gemini could not watch the video ({e.detail}).")
    if len(text.strip()) < 40:
        raise HTTPException(400, "Could not read the link. " + " ".join(problems) + hint)
    result = ask_gemini(recipe_prompt(cats, text, ing_rules), recipe_schema(cats))
    if not result.get("found") or not result.get("ingredients"):
        raise HTTPException(422, "No ingredients found in the post text. They may only be said in the video." + hint)
    with db() as con:
        result = tidy_result(con, result)
    result["image_url"] = image_url
    return JSONResponse(result)


@router.post("/recipe/{rid}/retag")
def retag(rid: int):
    """Gives a saved recipe new meal categories and ingredient tags; removes its old free-form tags."""
    with db() as con:
        r = get_recipe(con, rid)[0]
        cats, ing_rules = category_list(con), ingredient_rules(con)
    fields, rules = category_fields(cats)
    schema = {
        "type": "OBJECT",
        "properties": {**RETAG_SCHEMA_FIELDS, **fields},
        "required": ["ingredient_tags", "categories", "suggested_category"],
    }
    prompt = (
        f"Tag this saved recipe. Rules:\n{rules}\n{ing_rules}\n\n"
        f"TITLE: {r['title']}\nINGREDIENTS:\n{r['ingredients']}\nINSTRUCTIONS:\n{r['instructions']}"
    )
    with db() as con:
        result = tidy_result(con, ask_gemini(prompt, schema))
        set_tags(con, rid, categories=result["categories"], ingredients=result["ingredient_tags"])
        ings = get_recipe(con, rid)[2]
    return {
        "title": r["title"],
        "categories": result["categories"],
        "ingredient_tags": ings,
        "suggested_category": result["suggested_category"],
    }


@router.post("/ingredient-tags")
def make_ingredient_tags(ingredients: str = Body(..., embed=True)):
    if not ingredients.strip():
        raise HTTPException(400, "The ingredient list is empty.")
    with db() as con:
        prompt = (
            "Turn this ingredient list into tags for filtering recipes.\n"
            + ingredient_rules(con)
            + "\n\nINGREDIENT LIST:\n"
            + ingredients
        )
    result = ask_gemini(prompt, INGREDIENT_TAG_SCHEMA)
    with db() as con:
        return {"ingredient_tags": smart_tags(con, result.get("ingredient_tags") or [])}


@router.post("/discard")
async def discard(request: Request):
    """Deletes a downloaded video when you leave the form without saving (body: the file name)."""
    name = (await request.body()).decode(errors="replace").strip().strip('"')
    if PENDING.fullmatch(name) or PENDING_PIC.fullmatch(name):
        file = (VIDEOS if name.endswith(".mp4") else PICTURES) / name
        try:
            file.unlink(missing_ok=True)
        except PermissionError:  # Windows: the page's preview still had it open; try again shortly
            threading.Timer(5, lambda: file.unlink(missing_ok=True)).start()
    return {"ok": True}


@router.post("/fetch-picture")
def fetch_picture(url: str = Body(..., embed=True)):
    """Downloads a recipe page's cover photo as pending-xxxx.jpg; saving the recipe keeps it."""
    if not url.lower().startswith(("http://", "https://")):
        raise HTTPException(400, "Not a web address.")
    try:
        req = urllib.request.Request(url, headers={**BROWSER_HEADERS, "Accept": "image/*"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = resp.read(15_000_001)
    except Exception as e:
        raise HTTPException(502, getattr(e, "reason", None) and str(e.reason) or short_error(e))
    if len(data) > 15_000_000:
        raise HTTPException(400, "The photo is too big.")
    return {"file": store_picture(data, f"pending-{uuid.uuid4().hex[:12]}.jpg")}


@router.post("/download")
def download(link: str = Body(..., embed=True)):
    """Downloads the video as pending-xxxx.mp4; saving the recipe gives it its real name."""
    import yt_dlp

    link = clean_link(link)
    if not link:
        raise HTTPException(400, "Paste a link first.")
    clean_pending(older_than=6 * 3600)  # forms left open for hours: their downloads are surely abandoned
    is_yt = bool(youtube_id(link))
    if is_yt:
        import_youtube_cookies()  # picks up a fresh export if you just made one
    name = f"pending-{uuid.uuid4().hex[:12]}"
    q = video_quality()  # 480, 720 or 1080, from the Settings menu
    opts = ytdlp_options(
        link,
        outtmpl=str(VIDEOS / f"{name}.%(ext)s"),
        # Browser-friendly H.264 mp4, at most 1080p, with sound
        format=f"bv*[ext=mp4][vcodec^=avc1][height<={q}]+ba[ext=m4a]/b[ext=mp4][height<={q}]"
        f"/bv*[height<={q}]+ba/b[height<={q}]/b",
        merge_output_format="mp4",
        postprocessors=[{"key": "FFmpegVideoRemuxer", "preferedformat": "mp4"}],
    )
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([link])
    except Exception as e:
        for f in VIDEOS.glob(name + ".*"):
            f.unlink(missing_ok=True)
        msg = short_error(e)
        if is_yt and re.search(r"sign in|not a bot|cookies", msg, re.I):
            had = YT_COOKIES.exists()
            return JSONResponse(
                status_code=409,
                content={
                    "needs_cookies": True,
                    "detail": (
                        "YouTube no longer accepts your saved cookies (they expire after a while). "
                        if had
                        else "YouTube wants to know you're signed in before it allows the download. "
                    ),
                },
            )
        raise HTTPException(
            502,
            "Could not download the video: " + msg + " You can still save the recipe and upload the video yourself.",
        )
    file = VIDEOS / f"{name}.mp4"
    for f in VIDEOS.glob(name + ".*"):
        if f != file:
            f.unlink(missing_ok=True)
    if not file.exists():
        raise HTTPException(502, "The download did not produce an .mp4 file.")
    return {"file": file.name, "mb": round(file.stat().st_size / 1e6, 1)}


@router.post("/cookies/check")
def cookies_check():
    """Called every few seconds while the page waits for you to export YouTube cookies."""
    return {"imported": import_youtube_cookies()}
