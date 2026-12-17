"use client";
import { useState, useEffect, useRef, useMemo } from "react";
import {
  Layers,
  MapPin,
  CarFront,
  Zap,
  ParkingCircle,
  WifiOff,
  Search,
  RefreshCw,
  Map as MapIcon,
  List,
  LocateFixed,
} from "lucide-react";
import type { Map as GLMap } from "maplibre-gl";
const colors = {
  Driving: "#008c73",
  Charging: "#5265ee",
  Parked: "#e59923",
  Offline: "#81889a",
};
type V = {
  id: string;
  model: string;
  status: keyof typeof colors;
  battery: number;
  city: string;
  speed: number;
  lat: number;
  lon: number;
};
const states = ["All", ...Object.keys(colors)];
const icons = [CarFront, MapPin, Zap, ParkingCircle, WifiOff];
function points(rows: V[]) {
  return {
    type: "FeatureCollection" as const,
    features: rows.map((v) => ({
      type: "Feature" as const,
      properties: { ...v, color: colors[v.status] },
      geometry: { type: "Point" as const, coordinates: [v.lon, v.lat] },
    })),
  };
}
export default function Dashboard() {
  const [rows, setRows] = useState<V[]>([]),
    [filter, filterBy] = useState("All"),
    [q, search] = useState(""),
    [id, select] = useState(""),
    [list, show] = useState(false),
    [error, fail] = useState(false),
    [busy, loading] = useState(true);
  const ref = useRef<HTMLDivElement>(null),
    map = useRef<GLMap | null>(null);
  const visible = useMemo(
    () =>
      rows.filter(
        (v) =>
          (filter === "All" || v.status === filter) &&
          [v.id, v.city, v.model]
            .join(" ")
            .toLowerCase()
            .includes(q.trim().toLowerCase()),
      ),
    [rows, filter, q],
  );
  const chosen = visible.find((v) => v.id === id);
  function refresh() {
    loading(true);
    fetch("/api/vehicles", { cache: "no-store" })
      .then((r) => {
        if (!r.ok) throw Error();
        return r.json();
      })
      .then((data) => {
        setRows(data);
        fail(false);
      })
      .catch(() => fail(true))
      .finally(() => loading(false));
  }
  useEffect(refresh, []);
  useEffect(() => {
    if (list || !ref.current) return;
    let cancelled = false;
    import("maplibre-gl").then((gl) => {
      if (cancelled) return;
      const m = (map.current = new gl.Map({
        container: ref.current!,
        center: [-112.04, 33.47],
        zoom: 9.1,
        style: {
          version: 8,
          sources: {
            base: {
              type: "raster",
              tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
              tileSize: 256,
              attribution: "© OpenStreetMap contributors",
            },
          },
          layers: [
            {
              id: "base",
              type: "raster",
              source: "base",
              paint: {
                "raster-saturation": -0.65,
                "raster-brightness-min": 0.34,
              },
            },
          ],
        },
      }));
      m.addControl(new gl.NavigationControl({ showCompass: false }));
      m.on("load", () => {
        m.addSource("fleet", { type: "geojson", data: points(visible) });
        m.addLayer({
          id: "cars",
          type: "circle",
          source: "fleet",
          paint: {
            "circle-radius": ["interpolate", ["linear"], ["zoom"], 8, 3, 12, 7],
            "circle-color": ["get", "color"],
            "circle-stroke-color": "white",
            "circle-stroke-width": 1.2,
          },
        });
        m.on("click", "cars", (e) => select(e.features![0].properties.id));
        m.on(
          "mouseenter",
          "cars",
          () => (m.getCanvas().style.cursor = "pointer"),
        );
        m.on("mouseleave", "cars", () => (m.getCanvas().style.cursor = ""));
      });
    });
    return () => {
      cancelled = true;
      map.current?.remove();
      map.current = null;
    };
  }, [list, visible]);
  useEffect(() => {
    if (!chosen || list) return;
    let cancelled = false,
      remove = () => {};
    import("maplibre-gl").then((gl) => {
      const m = map.current;
      if (cancelled || !m) return;
      const center: [number, number] = [chosen.lon, chosen.lat];
      const el = document.createElement("div");
      el.className = "ring";
      const marker = new gl.Marker({ element: el }).setLngLat(center).addTo(m);
      remove = () => marker.remove();
      m.easeTo({ center, zoom: Math.max(m.getZoom(), 10), duration: 450 });
    });
    return () => {
      cancelled = true;
      remove();
    };
  }, [chosen, list, visible]);
  return (
    <>
      <header>
        <strong>
          <Layers />
          FleetOS
        </strong>
        <nav>
          <button className={!list ? "on" : ""} onClick={() => show(false)}>
            <MapIcon />
            Overview
          </button>
          <button className={list ? "on" : ""} onClick={() => show(true)}>
            <List />
            Vehicles
          </button>
        </nav>
        <small>Simulation</small>
      </header>
      <main>
        <section>
          <div>
            <h1>Fleet overview</h1>
            <span>Greater Phoenix, AZ · Synthetic EV fleet</span>
          </div>
          <button disabled={busy} onClick={refresh}>
            <RefreshCw />
            Refresh
          </button>
        </section>
        {error && (
          <p role="alert">
            Couldn’t refresh fleet data. Check the API and retry.
          </p>
        )}
        <article>
          {states.map((s, i) => {
            const Icon = icons[i];
            return (
              <button
                key={s}
                className={filter === s ? "active" : ""}
                onClick={() => {
                  filterBy(s);
                  search("");
                  select("");
                }}
              >
                <span>
                  {i ? s : "Total vehicles"}
                  <Icon
                    style={{ color: i ? colors[s as V["status"]] : "#16213a" }}
                  />
                </span>
                <b>
                  {busy
                    ? "…"
                    : (i
                        ? rows.filter((v) => v.status === s)
                        : rows
                      ).length.toLocaleString("en-US")}
                </b>
              </button>
            );
          })}
        </article>
        <div className="grid">
          <div className="panel">
            <section>
              <h2>
                {list ? "Vehicles" : "Fleet map"}{" "}
                <em>{visible.length.toLocaleString("en-US")}</em>
              </h2>
              <label>
                <Search />
                <input
                  placeholder="Search ID, city or model"
                  type="search"
                  value={q}
                  onChange={(e) => search(e.target.value)}
                />
              </label>
            </section>
            {list ? (
              <div className="scroll">
                {visible.map((v) => (
                  <button
                    key={v.id}
                    onClick={() => select(v.id)}
                    className={chosen === v ? "active" : ""}
                  >
                    <b>{v.id}</b>
                    <span>{v.city}</span>
                    <span style={{ color: colors[v.status] }}>{v.status}</span>
                    {v.battery}%
                  </button>
                ))}
              </div>
            ) : (
              <div className="map" ref={ref} />
            )}
            <footer>
              {Object.entries(colors).map(([s, c]) => (
                <span key={s}>
                  <i style={{ background: c }} />
                  {s}
                </span>
              ))}
            </footer>
          </div>
          <aside className="panel">
            <section>
              <h2>Vehicle details</h2>
              <CarFront />
            </section>
            {chosen ? (
              <div className="details">
                <h1>{chosen.id}</h1>
                <strong style={{ color: colors[chosen.status] }}>
                  ● {chosen.status}
                </strong>
                <section>
                  Battery <b>{chosen.battery}%</b>
                </section>
                <div className="track">
                  <div style={{ width: chosen.battery + "%" }} />
                </div>
                {Object.entries({
                  Model: chosen.model,
                  City: chosen.city,
                  Speed: chosen.speed + " mph",
                  Latitude: chosen.lat,
                  Longitude: chosen.lon,
                }).map(([k, v]) => (
                  <section key={k}>
                    {k}
                    <b>{v}</b>
                  </section>
                ))}
                <button
                  onClick={() => {
                    show(false);
                    map.current?.flyTo({
                      center: [chosen.lon, chosen.lat],
                      zoom: 14,
                    });
                  }}
                >
                  <LocateFixed />
                  Locate vehicle
                </button>
              </div>
            ) : (
              <div className="empty">
                <LocateFixed />
                <h2>
                  {visible.length
                    ? "Select a vehicle"
                    : busy
                      ? "Loading fleet"
                      : "No vehicles found"}
                </h2>
                {visible.length
                  ? "Choose a map marker or vehicle in the list to see its details."
                  : ""}
              </div>
            )}
          </aside>
        </div>
      </main>
    </>
  );
}
