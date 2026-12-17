# FleetOS

Follow 1,000 synthetic electric vehicles from a live map to an incident investigation and a reversible software rollout. This independent engineering demo uses simulated data throughout.

[Open the dashboard](https://fleetos-production-85efef4c.up.railway.app/) · [Two-minute walkthrough](https://github.com/ccgspsps/FleetOS/releases/download/v1.0.0/FleetOS-Walkthrough.mp4) · [Case study and measurements](CASE_STUDY.md)

![Fleet diagnostics](diagnostics.png)

## Try it in two minutes

1. Select **Driving** and open **Vehicles**. Clear the status filter with **Total vehicles**, search EV-0001, and open its diagnostics. The charts read stored samples.
2. Open [Alerts](https://fleetos-production-85efef4c.up.railway.app/?view=alerts). Choose **Explain latest** to see the measured value, threshold and supporting records. Try “Which vehicles are driving?” or “Up to 100 vehicles above 60 mph with AC on”.
3. Open [Operations](https://fleetos-production-85efef4c.up.railway.app/?view=operations). Deploy to 100 vehicles and wait about 25 seconds. Review the five intentional failures, roll back and send a simulated flash. Each session has a private version overlay and audit log. Nothing controls a real car.

## Architecture

```mermaid
flowchart LR
  S[Python simulator] -->|5 s batches| D[Rules + Isolation Forest]
  D -->|samples and incidents| P[(PostgreSQL)]
  P -->|history and evidence| F[FastAPI]
  S -->|after commit| F
  F <-->|REST and WebSocket| U[Next.js static export + MapLibre]
  U -->|question| Q[Validated read-only tools]
  Q -->|latest snapshot or SQL read| F
  Q -. optional intent parsing .-> A[OpenAI]
  F <-->|session jobs and audit| P
```

The single API worker also advances rollout jobs. Each tick finishes the running batch, then starts up to 25 queued installs. The failure schedule applies to each twentieth item. Only successful installs from the latest completed deployment can be restored. The base fleet remains shared and its original software versions remain unchanged.

## Local setup

Use Node.js 22.16+, npm, Python 3.11 and PostgreSQL. Run from the repository root with a role permitted to create tables. Skip createdb for an existing FleetOS database.

```sh
createdb fleetos
export DATABASE_URL=postgresql:///fleetos
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

In a second terminal run `npm ci` and `npm run dev`. Open [localhost:3000](http://localhost:3000) and [API docs](http://127.0.0.1:8000/docs). The development server proxies /api to FastAPI. Startup creates the schema and seeds missing IDs. Run a single API worker per database.

### Public build

The Dockerfile builds the Next.js static export and runs FastAPI with that export at / and endpoints under /api. Deploy the Dockerfile and PostgreSQL on the same private network. Set DATABASE_URL as a server secret and PORT to the exposed HTTP port (default 8080). Set RETENTION in minutes (default 30, hosted demo 6). To build without Docker use `STATIC_BUILD=1 npm run build` then `uvicorn main:site --port 8080`. Use same-origin routing with WebSocket support. Set RAILWAY_PUBLIC_DOMAIN to the public hostname behind a reverse proxy if needed. No cross-origin HTTP permissions are required.

The public demo uses local intent retrieval, explicit filters and evidence summaries. Optionally configure OPENAI_API_KEY only on the server to interpret additional questions. OPENAI_MODEL defaults to gpt-4o-mini. With that option, unmatched questions go to OpenAI and may incur charges. No database credentials or telemetry batches are sent. The model can propose only typed search, inventory and explanation requests. Results are validated and executed locally. Never enter real personal or vehicle data.

## Verification

With the API running, activate the same environment in another terminal and export DATABASE_URL for local SQL checks.

```sh
python intelligence.py
python test_queries.py
python verify.py
python acceptance.py
# Against your own deployment
python acceptance.py https://YOUR-HOST/api
```

The first command compares detectors on a fixed synthetic holdout. The query tests mock the optional provider. The local streaming test briefly pauses EV-1000. The acceptance test creates a disposable session, runs 20 fleet reads with four clients, reconnects the stream, deploys, verifies rollback and checks command authorization. It compares complete deployment records directly with PostgreSQL when run locally.

## Limits

- The public URL depends on a limited Railway trial. No uptime guarantee. Run locally if the trial ends.
- Each tab stores an opaque session token. Inactive operation records expire two hours after the last write. The last eight jobs and 100 audit events are retained per session. This demo has no production user accounts.
- Queries return at most 100 vehicles. POST limits per worker per minute are 20 questions, 40 session creations and 60 operations. Full-fleet HTTP reads are capped at 180 per minute. These shared limits are intended for a small demo.
- History charts show up to 60 samples. A vehicle becomes offline after at least 12 seconds without a report. The client retries a lost stream after 1.5 seconds and closes a silent connection after 12.5 seconds.
- Locations approximate Greater Phoenix and do not follow roads. Tiles require an internet connection. Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright).
