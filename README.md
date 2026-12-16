# 🌡️ Urban Heat Island (UHI) Intelligence Platform v2.0

A production-ready full-stack Earth-Observation platform for quantifying, mapping, and mitigating **Surface Urban Heat Islands (SUHI)** using **Landsat 8 & 9 Collection 2 Level-2**, **ESA WorldCover 10 m**, **MODIS Day/Night LST**, **JRC GHSL Population & Building Height**, **Open-Meteo live heat stress**, and **Gemini AI** structured cooling advisories.

---

## ✨ Core Capabilities

- 🛰️ **USGS Collection 2 Level-2 Physics** — Native `ST_B10` (`DN × 0.00341802 + 149.0 - 273.15`) ASTER-GED emissivity-corrected LST, `ST_QA` uncertainty (`±°C`), strict `QA_PIXEL` bits `0–5` + `QA_RADSAT` cloud/cirrus/shadow/snow masking, scaled `SR_B2–SR_B7` optical reflectance, and Liang (2001) shortwave broadband albedo.
- 🏔️ **Yale SUE-Inspired Rural Baseline** — Compares `ESA/WorldCover/v200` built-up pixels (`class 50`) against an elevation-controlled (`±150 m` DEM band via SRTM / Copernicus GLO-30) non-urban `10 km` rural buffer, supporting both positive UHI and negative Desert Oasis Cool Island signatures.
- 🌙 **Diurnal & Equity Intelligence** — MODIS Terra + Aqua (`MOD11A2` / `MYD11A2`) day/night SUHI paired with `JRC/GHSL/P2023A/GHS_POP` population exposure (`> P90` LST) and `GHS_BUILT_H` building height.
- 🗺️ **6-Layer Interactive Thermal GIS** — Esri Dark Canvas, Esri Satellite, and OSM basemaps with toggleable `30m LST`, `5-Tier TPL Severity`, `NDVI`, `Albedo`, `MODIS Night`, and `Heat Risk` overlays, dynamic calibrated legends, Spatial-NMS hotspots, and click-anywhere `/api/inspect` 30 m pixel inspection.
- ⏱️ **Real Multi-Decade Swipe & Trends** — Synchronized `2015–2017` vs. current thermal map swipe on a shared stretch, real Urban / Peri-Urban / Green Belt multi-year trends (`°C/decade`), OLS NDVI–LST regression (`r`, `R²`, `p-value`), and hemisphere/monsoon-aware seasonal analysis.
- ⚙️ **Calibrated Mitigation Simulator** — EPA/Santamouris diminishing-returns model modulated by built-up area, vegetation deficit, and relative humidity, estimating both surface LST drop, 2 m air temperature drop, i-Tree CO₂ sequestration (`t/yr`), and cooling energy savings (`%`).
- 🤖 **Structured AI Advisory + Rule Fallback** — Official `google-genai` SDK with strict Pydantic `response_schema` and deterministic scientific fallback if no key is configured.
- ☁️ **Live Ambient Weather & Heat Index** — Keyless Open-Meteo 2 m air temp, NOAA Rothfusz Heat Index, NWS stress classification, and 7-day forecast.
- 📦 **Production FastAPI Backend** — Async Uvicorn runtime, SQLite WAL persistent TTL cache, SlowAPI rate limiting, SSE streaming progress (`/api/analyze/stream`), OpenAPI docs (`/api/docs`), GeoJSON/CSV/Print-PDF exports, and Docker Compose packaging.

---

## ⚙️ Configuration (`backend/.env`)

Copy `backend/.env.example` to `backend/.env`:

```env
GEE_PROJECT=your-gcp-earth-engine-project-id
GEE_FALLBACK_PROJECT=your-backup-gee-project-id
DATA_MODE=auto          # auto | gee | fallback
GEMINI_API_KEY=your-gemini-api-key
GEMINI_FALLBACK_API_KEY=your-backup-gemini-api-key
GEMINI_MODEL=gemini-3.5-flash
GEMINI_FALLBACK_MODEL=gemini-3.5-flash-lite
API_KEYS_UI_ENABLED=true
API_KEYS_ADMIN_TOKEN=
API_KEYS_ALLOW_REMOTE=false
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
CACHE_DB_PATH=data/uhi_cache.db
CACHE_MAX_ENTRIES=5000
GEE_TILE_TTL_S=1800
RATE_LIMIT_ENABLED=true
LOG_LEVEL=INFO
```

> **Homepage API Keys Manager:** You can also enter, verify, or clear primary and fallback credentials directly from the **API Keys** section at the bottom of the homepage (`http://localhost:5173/#api-keys`). Values are validated, written atomically to `backend/.env` (never stored in browser storage), and hot-reloaded in-process. By default, web writes are restricted to localhost unless `API_KEYS_ADMIN_TOKEN` is configured.

> **Note on `DATA_MODE=auto`:** When `GEE_PROJECT` is set and Earth Engine credentials are authorized (`earthengine authenticate`), live multi-sensor GEE data is used. When `GEE_PROJECT` is unset, the backend transparently runs in **Scientific Fallback Demo Mode** (`provenance.data_mode = "fallback_demo"`) with a prominent UI banner and local RGBA PNG raster tiles so every endpoint, map layer, and test remains functional.

---

## 🚀 Running Locally

### Option A: Windows Control Console (`run.bat` & `stop.bat`)
Double-click `run.bat` to open the interactive **Control Console** (Start / Stop / Restart / Status & Health Check / Run Tests / Sync Dependencies), or double-click `stop.bat` to cleanly shut down all running servers and console windows.

CLI usage:
```bat
run.bat start [--reload] [--no-browser] [--no-pause]   # Start Backend (:5000) & Frontend (:5173)
run.bat stop [--no-pause]                               # Stop all UrbanHeat servers & windows (or run stop.bat)
run.bat restart [--reload] [--no-browser] [--no-pause] # Clean restart
run.bat status [--no-pause]                             # Check live port PIDs & /api/health
run.bat test [--no-pause]                               # Run backend pytest + frontend lint & Vitest
```

### Option B: Manual Development
```bash
# Backend
cd backend
python -m venv venv
venv\Scripts\activate      # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 5000

# Frontend (new terminal)
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173` (API docs at `http://127.0.0.1:5000/api/docs`).

### Option C: Docker Compose
```bash
docker compose up --build
```
Serves the production app on `http://localhost:8080` and API on `http://localhost:5000`.

---

## 🧪 Testing & Verification

```bash
# Backend pytest suite
cd backend
venv\Scripts\python.exe -m pytest tests -v

# Frontend lint, unit tests, and production bundle
cd frontend
npm run lint
npm test
npm run build
```

---

## 🔌 API Reference

| Endpoint | Method | Description |
|---|---|---|
| `/api/health` | `GET` | Provider readiness (`live_gee` vs `fallback_demo`), Gemini & SQLite cache stats |
| `/api/keys` | `GET` | Masked API key & fallback readiness status + keyless service inventory |
| `/api/keys` | `PUT` | Validate & save allowlisted API keys/models to `backend/.env` with live reload |
| `/api/keys/verify` | `POST` | Live connectivity check for configured primary & fallback Gemini/GEE slots |
| `/api/geocode?q=` | `GET` | Cached worldwide Nominatim city autocomplete |
| `/api/analyze?city=` | `GET` | Full EO, diurnal, population, weather, regression, tiles & mitigation payload |
| `/api/analyze/stream?city=` | `GET` | SSE real-time pipeline progress stream |
| `/api/tiles/fallback/{city_key}/{layer}/{z}/{x}/{y}.png` | `GET` | Synthetic fallback RGBA PNG raster tiles (`fallback_demo` / circuit-breaker recovery) |
| `/api/inspect?city=&lat=&lng=` | `GET` | 30 m pixel inspection (LST, anomaly, spectral indices, WorldCover, population) |
| `/api/trend?city=` | `GET` | Multi-year Urban / Peri-Urban / Green Canopy LST trend + `°C/decade` |
| `/api/seasonal?city=&year=` | `GET` | Climate-regime seasonal LST, SUHI delta & NDVI |
| `/api/compare?city1=&city2=` | `GET` | Concurrent side-by-side city UHI benchmark |
| `/api/simulate?city=&greenPct=&roofPct=&waterPct=` | `GET` | Physics-calibrated mitigation simulation (reads cached city context) |
| `/api/suggest` | `POST` | Structured Gemini AI / rule-based cooling advisories |
| `/api/export/geojson?city=` | `GET` | RFC 7946 GeoJSON study extent + hotspot export |
| `/api/export/csv?city=` | `GET` | RFC 4180 CSV thermal & hotspot report export |
| `/api/export/pdf?city=` | `GET` | Publication-grade multi-page vector PDF assessment report (optional `year`, `green_pct`, `roof_pct`, `water_pct`, `inline`) |
