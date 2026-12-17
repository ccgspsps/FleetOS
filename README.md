# FleetOS

Explore 1,000 synthetic electric vehicles around Greater Phoenix. Click a status card to filter the map and table, search by ID, model or city, then select a marker or row to inspect battery, speed and coordinates.

![FleetOS dashboard with a selected vehicle](dashboard.png)

## Run locally

Use Node.js 22.16+, npm, Python 3.11+ and a running PostgreSQL server. Run these commands from the repository root. Adjust DATABASE_URL for your local database role if needed.

```sh
createdb fleetos
export DATABASE_URL=postgresql:///fleetos
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python main.py
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

In a second terminal, run `npm ci` and `npm run dev`. Open [the dashboard](http://localhost:3000) and [API docs](http://127.0.0.1:8000/docs). For a production build use `npm run build` then `npm start` with the API running.

## Architecture

Next.js proxies /api requests to local FastAPI. GET /vehicles reads PostgreSQL in ID order. GET /vehicles/{id} returns one record or HTTP 404. The TypeScript client derives counts and MapLibre points from the same response. Refresh fetches another snapshot. The seed uses a fixed random sequence and skips existing IDs. Coordinates approximate city areas and can fall off roads. No live telemetry or vehicle control is connected.

Map tiles require internet access. Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright). Use a suitable tile provider before scaling beyond local development.

## Verify

Run `python verify.py` with both services running. Check that the dashboard shows 1,000 vehicles. Select a marker and compare the details with the corresponding ID in the API docs. The sample screenshot shows EV-0118 in Phoenix at 42% battery.
