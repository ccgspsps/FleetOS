"use client";
import Studio from "./Studio";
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
  timestamp: string;
  connectivity: string;
  battery_temp: number;
  motor_temp: number;
  tire_psi: number;
  ac: boolean;
  windows: string;
  software: string;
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
  const [view, setView] = useState("");
  const [target, setTarget] = useState("");
  const [link, setLink] = useState("Connecting");
  const latest = useRef<V[]>([]);
  latest.current = visible;
  const focused = useRef("");
  useEffect(() => {
    setView(new URLSearchParams(location.search).get("view") || "");
    setTarget(new URLSearchParams(location.search).get("vehicle") || "");
  }, []);
  useEffect(() => {
    let stopped = false,
      ws: WebSocket,
      retry: number,
      timer: number;
    function start() {
      ws = new WebSocket(
        (location.protocol === "https:" ? "wss://" : "ws://") +
          location.host +
          "/api/stream" +
          (target ? "?vehicle_id=" + encodeURIComponent(target) : ""),
      );
      function watch() {
        clearTimeout(timer);
        timer = window.setTimeout(() => ws.close(), 12500);
      }
      watch();
      ws.onmessage = (e) => {
        if (stopped || !navigator.onLine) return;
        const message = JSON.parse(e.data);
        if (Date.now() - Date.parse(message.timestamp) > 12000) {
          ws.close();
          return;
        }
        watch();
        setRows(message.vehicles);
        setLink("Live");
        loading(false);
        fail(false);
      };
      ws.onclose = () => {
        clearTimeout(timer);
        if (!stopped) {
          setLink("Reconnecting");
          retry = window.setTimeout(start, 1500);
        }
      };
    }
    const offline = () => {
      setLink("Reconnecting");
      ws.close();
    };
    window.addEventListener("offline", offline);
    start();
    return () => {
      window.removeEventListener("offline", offline);
      stopped = true;
      clearTimeout(timer);
      clearTimeout(retry);
      ws.close();
    };
  }, [target]);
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

  useEffect(() => {
    if (view || target || list || !ref.current) return;
    let cancelled = false;
    import("maplibre-gl").then((gl) => {
      if (cancelled || !ref.current) return;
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
        m.addSource("fleet", { type: "geojson", data: points(latest.current) });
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
  }, [list, target, view]);
  useEffect(() => {
    map.current
      ?.getSource<import("maplibre-gl").GeoJSONSource>("fleet")
      ?.setData(points(visible));
  }, [visible]);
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
      if (focused.current !== chosen.id)
        m.easeTo({ center, zoom: Math.max(m.getZoom(), 10), duration: 450 });
      focused.current = chosen.id;
    });
    return () => {
      cancelled = true;
      remove();
    };
  }, [chosen, list, visible]);
  if (view === "operations" || view === "alerts")
    return <Studio mode={view} rows={rows} />;
  if (target)
    return (
      <Diagnostics
        v={rows.find((v) => v.id === target)}
        link={link}
        id={target}
      />
    );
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
          <a href="/?view=alerts">Alerts</a>
          <a href="/?view=operations">Operations</a>
        </nav>
        <small>● {link} · Simulation</small>
      </header>
      <main>
        {link !== "Live" && (
          <p role="status">{link} to telemetry · Data may be stale</p>
        )}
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
                <a className="inspect" href={"/?vehicle=" + chosen.id}>
                  View diagnostics ↗
                </a>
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

function Diagnostics({ v, link, id }: { v?: V; link: string; id: string }) {
  const [history, setHistory] = useState<V[]>([]);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/vehicles/" + encodeURIComponent(id) + "/history", {
      cache: "no-store",
      signal: controller.signal,
    })
      .then((r) => {
        if (!r.ok) throw Error();
        return r.json();
      })
      .then((data) => {
        setHistory(data);
        setFailed(false);
      })
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, [id, v?.timestamp]);
  return (
    <>
      <header>
        <strong>
          <Layers />
          FleetOS
        </strong>
        <a href="/">← Fleet overview</a>
        <small>● {link} · Simulation</small>
      </header>
      <main className="diagnostics">
        {link !== "Live" && (
          <p role="status">{link} to telemetry · Data may be stale</p>
        )}
        {!v ? (
          <h2>
            {link === "Live" ? "Unknown vehicle" : "Waiting for telemetry"}
          </h2>
        ) : (
          <>
            <section>
              <div>
                <h1>
                  {id} · {v.model}
                </h1>
                <span>
                  {v.city}, AZ · {v.lat}, {v.lon}
                </span>
              </div>
              <div>
                <strong style={{ color: colors[v.status] }}>
                  ● {v.status} · {v.connectivity}
                </strong>
                <span>
                  Last report {new Date(v.timestamp).toLocaleTimeString()}
                </span>
              </div>
            </section>
            <div className="signals">
              {Object.entries({
                "Tire pressure": v.tire_psi + " psi",
                "Air conditioning": v.ac ? "On" : "Off",
                Windows: v.windows,
                Software: v.software,
              }).map(([k, val]) => (
                <div key={k}>
                  <span>{k}</span>
                  <b>{val}</b>
                </div>
              ))}
            </div>
            <section>
              <h2>Telemetry history</h2>
              <span>
                {failed
                  ? "History unavailable"
                  : history.length + " samples · 5 s target"}
              </span>
            </section>
            <div className="plots">
              {(
                ["speed", "battery", "battery_temp", "motor_temp"] as const
              ).map((field, i) => {
                const values = history.map((row) => row[field]);
                const lo = Math.min(...values, v[field]),
                  hi = Math.max(...values, v[field]);
                const times = history.map((row) => Date.parse(row.timestamp));
                const path = values
                  .map(
                    (n, j) =>
                      (!j || times[j] - times[j - 1] > 8000 ? "M" : "L") +
                      (500 * (times[j] - times[0])) /
                        Math.max(1, times[times.length - 1] - times[0]) +
                      " " +
                      (115 - (105 * (n - lo)) / (hi - lo || 1)),
                  )
                  .join(" ");
                const color = ["#1566ca", "#008c73", "#bf6912", "#7751be"][i];
                return (
                  <div className="panel plot" key={field}>
                    <section>
                      <h2>
                        {
                          [
                            "Speed",
                            "Battery charge",
                            "Battery temperature",
                            "Motor temperature",
                          ][i]
                        }
                      </h2>
                      <b style={{ color }}>
                        {v[field]} {["mph", "%", "°C", "°C"][i]}
                      </b>
                    </section>
                    {values.length > 1 ? (
                      <>
                        <svg
                          viewBox="0 0 500 125"
                          preserveAspectRatio="none"
                          aria-label={field + " history"}
                        >
                          <path
                            d={path}
                            stroke={color}
                            strokeWidth="2.5"
                            fill="none"
                          />
                        </svg>
                        <section>
                          <span>{new Date(times[0]).toLocaleTimeString()}</span>
                          <span>
                            {lo} – {hi}
                          </span>
                          <span>
                            {new Date(
                              times[times.length - 1],
                            ).toLocaleTimeString()}
                          </span>
                        </section>
                      </>
                    ) : (
                      <p>Waiting for samples…</p>
                    )}
                  </div>
                );
              })}
            </div>
          </>
        )}
      </main>
    </>
  );
}
