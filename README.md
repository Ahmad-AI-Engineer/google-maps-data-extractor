# Google Maps Data Viewer

A small local app for searching Google Places, plotting results on Google Maps, reviewing business details, and exporting visible results as CSV or JSON.

## Setup

### Docker

Start both containers:

```powershell
docker compose up --build
```

Open:

```text
http://localhost:8006
```

Containers:

- `Google_Maps_Tool_UI`
- `Google_Maps_Tool_Backend`

The UI container exposes port `8006`. It proxies `/api/*` to the backend container.

### Local Python

1. Start the app:

   ```powershell
   cd backend
   python app.py
   ```

2. Open `http://localhost:3000`.

3. Go to `Connect API`, paste your Google Maps API key, and click `Test API and encrypt`.

   A successful test stores the key encrypted at `backend/.google_maps_key.enc`. On Windows, the app uses Windows DPAPI so the encrypted key is bound to your Windows user account. Connecting another key replaces the previous saved key in this app, resets the connected date, and resets the backend API call count.

You can still use an env file instead:

   ```env
   GOOGLE_MAPS_API_KEY=your_server_side_places_api_key
   GOOGLE_MAPS_BROWSER_KEY=your_browser_restricted_maps_js_key
   PORT=3000
   ```

   `GOOGLE_MAPS_BROWSER_KEY` is optional. If you leave it empty, the app uses `GOOGLE_MAPS_API_KEY` to load the map in the browser.

Enable these APIs in Google Cloud for the key or keys:

   - Places API
   - Maps JavaScript API

## Notes

Google Places Text Search returns paginated matching places, not a guaranteed exhaustive database export. Google currently documents a maximum of 60 Text Search results across all pages for a single query, so use more targeted queries if you need broader coverage.
