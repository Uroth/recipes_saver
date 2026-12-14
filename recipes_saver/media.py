"""Video and picture files of recipes."""

import re
import time

from fastapi import HTTPException

from .config import PICTURES, VIDEOS


def clean_pending(older_than=0):
    """Deletes downloaded videos and pictures that never got saved to a recipe."""
    for old in [*VIDEOS.glob("pending-*"), *PICTURES.glob("pending-*")]:
        try:
            if time.time() - old.stat().st_mtime > older_than:
                old.unlink()
        except OSError:
            pass  # Windows: still open somewhere; next clean-up gets it


PENDING_PIC = re.compile(r"pending-[0-9a-f]{12}\.jpg")


def store_picture(data, name):
    """Saves an image as a JPEG at most 1600 px wide/high, turned the right way up. Returns the file name."""
    import io

    from PIL import Image, ImageOps

    try:
        img = Image.open(io.BytesIO(data))
        img.seek(0)
        img = ImageOps.exif_transpose(img)
    except Exception:
        raise HTTPException(400, "That file is not a picture the app can read (use JPG, PNG or WebP).")
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        flat = Image.new("RGB", img.size, (255, 255, 255))  # see-through parts become white
        flat.paste(img, mask=img.split()[-1])
        img = flat
    img = img.convert("RGB")
    img.thumbnail((1600, 1600))
    img.save(PICTURES / name, "JPEG", quality=85, optimize=True)
    return name


def remove_picture_file(name):
    if name:
        try:
            (PICTURES / name).unlink(missing_ok=True)
        except PermissionError:
            pass


def remove_video(name):
    if name:
        try:
            (VIDEOS / name).unlink(missing_ok=True)
        except PermissionError:
            pass  # Windows: the file is still being played


PENDING = re.compile(r"pending-[0-9a-f]{12}\.mp4")
