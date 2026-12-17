# FleetOS · Live EV telemetry

Explore 1,000 synthetic electric vehicles in Greater Phoenix. Filter by status, search by ID, city or model, and choose a marker or list row. **View diagnostics** opens the vehicle’s live readings and four history charts.

![Vehicle diagnostics](diagnostics.png)
![Live fleet map](live-map.png)

## Run locally

Use Node.js 22.16+, npm, Python 3.11+ and PostgreSQL. From the repository root, create a database once or use the existing Day 1 database. Set DATABASE_URL for your local role.

```sh
createdb fleetos
export DATABASE_URL=postgresql:///fleetos
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Run one API worker. Startup creates missing tables, seeds missing IDs and resumes the most recent retained samples. In another terminal run `npm ci` and `npm run dev`. Open the [dashboard](http://127.0.0.1:3000), [EV-0001](http://127.0.0.1:3000/?vehicle=EV-0001) or [API docs](http://127.0.0.1:8000/docs). For a production build stop the development server, then use `npm run build` and `npm start` with FastAPI running.

## Data flow

Every five seconds the simulator generates synthetic GPS, speed, charge, temperatures, tire pressure, AC, window position, connectivity and version data. It commits each batch to PostgreSQL before broadcasting. The telemetry primary key indexes vehicle ID and UTC sample time. Local retention is 30 minutes, approximately 360,000 records. Charts show up to 60 recent samples and break lines across missed updates.

- GET /vehicles returns the latest fleet. GET /vehicles/EV-0001 returns a single vehicle.
- GET /vehicles/EV-0001/history?limit=60 returns stored samples oldest first (limit 1–360).
- WebSocket /stream sends fleet snapshots. Append ?vehicle_id=EV-0001 for one car. Next.js proxies these endpoints under /api.
- A paused car is marked offline at the first tick at least 12 seconds after its last report. Its timestamp stays fixed. The browser separately flags a lost stream, closes silent sockets after 12.5 seconds and retries after 1.5 seconds.

Coordinates simulate movement without road routing. Internet access is required for map tiles © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright). This single-worker demo is intended for local use.

## Acceptance checks

In a terminal with the same virtual environment and DATABASE_URL, run `python verify.py` while the simulator is running. It checks the fleet, compares five WebSocket samples with the history API and SQL, temporarily pauses EV-1000, then checks recovery on a new connection. The pause expires automatically if interrupted.

On the local test machine, five full-fleet messages arrived 53, 54, 39, 36 and 42 ms after sampling (median 42 ms, including decoding). Mean sample interval was 5.001 seconds. EV-1000 went offline after three missed reports and resumed on the next tick. Chrome showed EV-0001 changing from 34 to 37 mph, 20.838% to 20.807% battery and 31.22 to 31.55 °C battery temperature without refreshing. Results vary by run.

Chrome also recovered automatically after toggling the browser network offline and online. The production build passed.
