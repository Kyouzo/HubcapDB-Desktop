# HubcapDB Desktop

A Windows desktop browser for HubcapDB's documented REST API. It presents
library entries as searchable cards and shows manifest status, file metadata,
and depot manifest IDs in a details window.

## Features

- Search and page through the game library.
- Show Steam header thumbnails on game cards.
- Include a custom Windows application icon.
- Filter by app type, adult-content setting, and documented sort order.
- Inspect manifest availability, update state, file size, and manifest contents.
- Keep each game's details window open until you close it.
- Download ZIP and Lua manifests through the documented API.
- Save the API key in Windows Credential Manager.

## Setup

Use Python 3.11 or newer. From this folder, run:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m hubcapdb
```

Create an API key at [hubcapmanifest.com](https://hubcapmanifest.com), then
paste it into the app's **API Key** page. The key stays in Windows Credential
Manager and is sent only to `https://hubcapmanifest.com` as a Bearer token.

## Development

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest
python -m ruff check .
python -m mypy --strict hubcapdb
```

The UI uses PNG assets rendered from QtAwesome so the app itself stays
CustomTkinter-only at runtime. To regenerate the icon set:

```powershell
python -m pip install -r requirements-icons.txt
python tools\generate_icons.py
```

## API

The app uses the documented `/api/v1/library`, `/api/v1/status/{app_id}`,
`/api/v1/manifest/{app_id}/contents`, `/api/v1/manifest/{app_id}`, and
`/api/v1/lua/{app_id}` endpoints. It does not scrape the website.
