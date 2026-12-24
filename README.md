# Google Maps Data Extractor

A local web app for searching Google Places, plotting results on an interactive map, reviewing business details, and exporting data as CSV or JSON.

```
Browser (port 8006)
        ↓ /api/*
    FastAPI backend
        ↓
    Google Places API → Google Maps JavaScript API
```

---

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python, FastAPI (no framework deps) |
| Frontend | Vanilla JS, Google Maps JavaScript API |
| Auth | API key encrypted with Windows DPAPI (or env var) |
| Deployment | Docker Compose or local Python |

---

## Quickstart

```bash
# Docker (recommended)
docker compose up --build
# Open http://localhost:8006

# Local Python
cd backend && python app.py
# Open http://localhost:3000
```

On first run → go to **Connect API**, paste your Google Maps API key, click **Test API and encrypt**.

---

## Features

- **Search** — text search across Google Places (up to 60 results per query)
- **Map** — interactive pin map with business markers
- **Detail view** — name, address, rating, phone, hours
- **Export** — download visible results as CSV or JSON
- **Secure key storage** — API key encrypted with Windows DPAPI, never stored plain

---

## Required Google Cloud APIs

- Places API
- Maps JavaScript API

---

## Configuration

| Variable | Description |
|---|---|
| `GOOGLE_MAPS_API_KEY` | Server-side Places API key |
| `GOOGLE_MAPS_BROWSER_KEY` | Browser-side Maps JS key (optional, falls back to above) |
| `PORT` | Backend port (default `3000`) |

---

## Notes

Google Places Text Search returns at most 60 results per query. Use specific queries for broader coverage.

---

## License

MIT
