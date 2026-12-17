import os
import random
from contextlib import closing

import psycopg2
from psycopg2.extras import RealDictCursor, execute_values
from fastapi import FastAPI, HTTPException

app = FastAPI(title="FleetOS")


def connect():
    return psycopg2.connect(os.environ["DATABASE_URL"], cursor_factory=RealDictCursor)


def seed():
    rng = random.Random(42)
    cities = [("Phoenix",33.46,-112.07),("Mesa",33.42,-111.83),
              ("Tempe",33.39,-111.94),("Scottsdale",33.54,-111.92),
              ("Glendale",33.55,-112.19),("Chandler",33.31,-111.84),
              ("Peoria",33.62,-112.26),("Gilbert",33.33,-111.74),
              ("Goodyear",33.44,-112.36)]
    rows = []
    for i in range(1,1001):
        city, lat, lon = rng.choice(cities)
        status = rng.choices(["Driving","Charging","Parked","Offline"],[58,18,20,4])[0]
        rows.append((f"EV-{i:04}",rng.choice(["Model Y","Model 3","Model S","Model X"]),
                     city,round(rng.gauss(lat,.036),5),round(rng.gauss(lon,.048),5),
                     status,rng.randint(8,100),rng.randint(5,70) if status=="Driving" else 0))
    with closing(connect()) as db, db, db.cursor() as cur:
        cur.execute("""CREATE TABLE IF NOT EXISTS vehicles (
          id text PRIMARY KEY, model text NOT NULL, city text NOT NULL,
          lat double precision NOT NULL, lon double precision NOT NULL,
          status text NOT NULL, battery int NOT NULL CHECK (battery BETWEEN 0 AND 100),
          speed int NOT NULL CHECK (speed >= 0))""")
        execute_values(cur,"INSERT INTO vehicles VALUES %s ON CONFLICT (id) DO NOTHING",rows)


@app.get("/vehicles")
def vehicles():
    with closing(connect()) as db, db.cursor() as cur:
        cur.execute("SELECT * FROM vehicles ORDER BY id")
        return cur.fetchall()


@app.get("/vehicles/{vehicle_id}")
def vehicle(vehicle_id: str):
    with closing(connect()) as db, db.cursor() as cur:
        cur.execute("SELECT * FROM vehicles WHERE id=%s",(vehicle_id,))
        return cur.fetchone() or missing()


def missing():
    raise HTTPException(404,"Unknown vehicle")


if __name__ == "__main__":
    seed()
