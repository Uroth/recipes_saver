# Recipes Saver

A small personal web app for saving recipes from YouTube, Facebook and recipe websites, with the video,
ingredients, instructions, meal categories, ingredient filters and macros. It runs on your own computer
and keeps everything in a local folder.

> **100% vibe-coded with Claude.** Every line of code, the templates and this README were written by
> [Claude](https://claude.ai) (Anthropic's AI) from my descriptions, feedback and screenshots. I described what I
> wanted, tested it and reported what went wrong; I didn't write the code myself. Keep that in mind if you use it,
> and feel free to open an issue if something breaks.

## Features

- **Auto-detect from a link**: paste a YouTube, Facebook or recipe-site link and Gemini fills in the name,
  portions, ingredients, instructions, meal categories and ingredient tags. For YouTube it watches the video
  and reads the uploader's pinned comment.
- **Video download** (480p/720p/1080p, via yt-dlp) or a cover picture; videos play muted when you hover a recipe.
- **Filters** on the front page: meal categories and ingredient tags, click once to include (green), twice to
  exclude (red).
- **Units**: show a recipe in the original units, metric or imperial, and scale it to more or fewer portions.
- **Macros** per 100 g, per portion or for the whole recipe. Each ingredient's values are saved once and reused:
  Gemini's estimate, a food chosen from **Livsmedelsverket** or **USDA FoodData Central**, a nutrition label
  you paste in, or your own values.
- **Groq as a backup** when Gemini is busy or over its free limit.
- Movable page layouts, colour themes, and a settings menu.

## Screenshots

**Your recipes**, with meal categories on the left and ingredient filters on the right:

![Front page with recipe grid and filters](docs/screenshots/home.png)

**Filters**: click once to include (green), twice to exclude (red). Counts show how many recipes match:

![Filtering on Pasta without Bacon](docs/screenshots/filters.png)

**A recipe**: ingredients in original, metric or imperial units, scalable portions, the video, instructions and macros:

![Recipe page](docs/screenshots/recipe.png)

**Ingredients and their nutrition**, reused by every recipe. Values come from Gemini, a food database, a pasted
label or your own edits:

![Ingredients page](docs/screenshots/ingredients.png)

**Choose the exact food** from Livsmedelsverket or USDA FoodData Central:

![Food database search](docs/screenshots/food-picker.png)

**Settings**: video quality, API keys and colours:

![Settings menu](docs/screenshots/settings.png)

## Requirements

- Python 3.11 or newer
- A free [Gemini API key](https://aistudio.google.com/apikey) (added in the app under Settings)
- Optional: a free [Groq API key](https://console.groq.com/keys) as a backup

## Run it

**Windows:** double-click `start.bat`. The first time it creates a virtual environment and installs everything.

**Any system:**

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py                    # or: python -m recipes_saver
```

The app opens at <http://127.0.0.1:8000>. Add your Gemini key under **Settings** (top right).

## Run it in Docker

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/) (Windows/macOS) or Docker on Linux.

```bash
docker compose up -d --build
```

Open <http://localhost:8000> and add your Gemini key under **Settings**. Everything the app saves is kept in the
`docker-data` folder next to `docker-compose.yml`.

- **Use your existing recipes:** stop the app, copy your `data` folder to `docker-data`, then start the container.
  API keys saved on Windows can't be read inside the container, so enter them again under Settings.
- **Stop:** `docker compose down` · **Logs:** `docker compose logs -f`
- **Update** (new code or a newer yt-dlp): `docker compose build --pull && docker compose up -d`
- **YouTube cookies:** when YouTube asks to confirm you're not a bot, put the exported `cookies.txt` file in
  `docker-data/cookies`.
- Options such as `TAG_LANGUAGE` or `GEMINI_MODEL` go under `environment:` in `docker-compose.yml`.
- By default the app is reachable from other devices on your network at port 8000; change the port line to
  `"127.0.0.1:8000:8000"` to allow only this computer. It has no login, so don't expose it to the internet.

## Run it on Unraid

GitHub builds the image automatically (`.github/workflows/docker.yml`) and publishes it as
`ghcr.io/uroth/recipes_saver:latest`, on every push to `main` and once a week for the newest yt-dlp.

1. Copy `unraid/recipes-saver.xml` to the Unraid flash drive as
   `/boot/config/plugins/dockerMan/templates-user/my-recipes-saver.xml`
   (over the network: `\\<unraid>\flash\config\plugins\dockerMan\templates-user`).
2. In Unraid: **Docker → Add Container → Template:** choose **recipes-saver**, check the port and the appdata
   path (`/mnt/user/appdata/recipes-saver`), and press **Apply**.
3. Open the WebUI and add your API keys under **Settings**.

The container runs as Unraid's `nobody:users` (99:100). To bring existing recipes, copy your `data` folder's
contents to the appdata folder before the first start. Updates appear in the Docker tab like for other containers.

## Settings

Copy `settings.example.txt` to `settings.txt` to change the AI model, tag language, data folder, host/port or
YouTube cookie options. Environment variables with the same names win over the file.

API keys are entered in the app and stored encrypted in the database: with Windows' own protection (DPAPI) on
Windows, and with a random key in `data/secret.key` elsewhere. Keep the `data` folder private.

## Food databases (optional)

To choose exact foods for ingredients, download these files and upload them on **Settings → Food databases**
(or put them in `data/food_databases`):

- [Livsmedelsverket](https://www.livsmedelsverket.se/livsmedel-och-innehall/naringsamne/livsmedelsdatabasen):
  the Excel file of the whole database (save as `livsmedelsverket.xlsx`)
- [USDA FoodData Central](https://fdc.nal.usda.gov/download-datasets/): the **CSV** downloads of
  *Foundation Foods* and *SR Legacy* (`usda_foundation.zip`, `usda_sr_legacy.zip`)

## Your data

Everything you add lives in the `data` folder (ignored by git):

| Path | What |
|---|---|
| `data/recipes.db` | the SQLite database: recipes, tags, categories, ingredient values, settings, encrypted keys |
| `data/videos/`, `data/pictures/` | recipe videos and pictures |
| `data/food_databases/` | the downloaded food database files |
| `data/backups/` | copies made before *Clear and rebuild ingredients* |
| `data/secret.key` | encryption key for API keys (not on Windows) |

In Docker the same files are in `docker-data` instead.

The database upgrades itself when a newer version of the app starts.

## Project layout

```
app.py                  starts the app
Dockerfile, docker-compose.yml   the container setup
unraid/recipes-saver.xml         Unraid template
.github/workflows/docker.yml     builds and publishes the image to ghcr.io
docs/screenshots/                pictures for this README
recipes_saver/
  main.py               creates the web app, startup tasks
  config.py             paths and options (settings.txt / environment)
  db.py                 database schema and upgrades
  keys.py               encrypted API keys
  ai.py                 Gemini, with Groq as backup
  prompts.py            what Gemini is asked when reading a recipe
  fetch.py              web pages, YouTube/Facebook (yt-dlp), cookies
  media.py              video and picture files
  tags.py               meal categories and ingredient tags
  nutrition.py          macros and matching ingredients to food databases
  fooddb.py             reading and searching Livsmedelsverket / USDA files
  labels.py             reading pasted nutrition labels
  prefs.py, ui.py       display choices, page frame and movable layouts
  routes/               the pages and buttons, one file per area
  static/               CSS and JavaScript
```
