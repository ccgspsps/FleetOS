"use client";
import { useEffect, useState } from "react";
import {
  Layers,
  ArrowLeft,
  ShieldCheck,
  Radio,
  Send,
  Activity,
  RotateCcw,
} from "lucide-react";
type Vehicle = {
  id: string;
  speed: number;
  ac: boolean;
  battery: number;
  status: string;
  timestamp: string;
  battery_temp: number;
  tire_psi: number;
  software: string;
};
type Incident = {
  vehicle: string;
  kind: string;
  severity: string;
  hits: number;
  last_seen: string;
  opened: string;
  evidence: { value: number; unit: string; model: boolean };
};
type Result = { summary: string; mode: string; rows?: Vehicle[] };
type State = {
  inventory: Record<string, number>;
  versions: Record<string, string>;
  commands: Record<string, string>;
  audit: { at: string; message: string }[];
  job: null | {
    version: string;
    phase: string;
    items: { id: string; previous: string; state: string }[];
  };
};
const examples = [
  "Up to 100 vehicles above 60 mph with AC on",
  "Explain EV-0001",
  "Which vehicles are driving?",
  "Software inventory",
];
const fmt = (s: string) => new Date(s).toLocaleTimeString();
async function api(path: string, body?: unknown, token = "") {
  const r = await fetch("/api/" + path, {
    cache: "no-store",
    signal: AbortSignal.timeout(10000),
    method: body ? "POST" : "GET",
    headers: { "Content-Type": "application/json", "X-Session": token },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await r.json();
  if (!r.ok)
    throw Error(
      typeof data.detail === "string" ? data.detail : "Invalid request",
    );
  return data;
}
export default function Studio({
  mode,
  rows,
}: {
  mode: string;
  rows: Vehicle[];
}) {
  const ops = mode === "operations";
  const [events, setEvents] = useState<Incident[]>([]),
    [q, setQ] = useState(examples[0]),
    [result, answer] = useState<Result>(),
    [pending, wait] = useState(false),
    [error, fail] = useState(""),
    [data, setData] = useState<State>(),
    [id, choose] = useState("EV-0001"),
    [count, setCount] = useState(100),
    [version, setVersion] = useState("2027.1.0"),
    [command, setCommand] = useState("flash"),
    [filter, setFilter] = useState("");
  useEffect(() => {
    let stopped = false;
    async function poll() {
      try {
        if (ops) {
          let token = sessionStorage.getItem("demo");
          if (!token) {
            token = String((await api("session", {})).token);
            if (stopped) return;
            sessionStorage.setItem("demo", token);
          }
          const next = await api("operations", undefined, token);
          if (!stopped) setData(next);
        } else {
          const next = await api(
            "alerts" + (filter ? "?vehicle=" + filter : ""),
          );
          if (!stopped) setEvents(next);
        }
      } catch (e) {
        if (stopped) return;
        const msg = (e as Error).message;
        if (msg === "Session expired") sessionStorage.removeItem("demo");
        fail(msg);
      }
    }
    poll();
    const timer = setInterval(poll, ops ? 2500 : 5000);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, [ops, filter]);
  async function ask(text: string) {
    setQ(text);
    wait(true);
    fail("");
    answer(undefined);
    try {
      answer(await api("ask", { text }));
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  async function act(action: string, description: string) {
    if (!confirm("Simulation only. " + description + "?")) return;
    wait(true);
    fail("");
    try {
      setData(
        await api(
          "operations",
          { action, count, version, vehicle: id, confirm: true },
          sessionStorage.getItem("demo") || "",
        ),
      );
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  const job = data?.job,
    items = job?.items || [],
    done = items.filter((e) => !["running", "queued"].includes(e.state)).length;
  const vehicle = rows.find((v) => v.id === id);
  return (
    <>
      <header>
        <strong>
          <Layers />
          FleetOS
        </strong>
        <a href="/">
          <ArrowLeft /> Fleet
        </a>
        <a href="/?view=alerts">Alerts</a>
        <a href="/?view=operations">Operations</a>
        <small>Simulation</small>
      </header>
      <main className="studio">
        <section>
          <div>
            <h1>{ops ? "Software operations" : "Fleet intelligence"}</h1>
            <span>
              {ops
                ? "Isolated demo · Only this tab’s simulated fleet changes"
                : "Incident timeline and read-only fleet assistant"}
            </span>
          </div>
          <strong>
            <Radio />
            {rows.length.toLocaleString("en-US")} vehicles
          </strong>
        </section>
        {error && <p role="alert">{error}</p>}
        {!ops ? (
          <div className="columns">
            <div className="panel">
              <section>
                <h2>Incident timeline</h2>
                <select
                  aria-label="Vehicle timeline"
                  value={filter}
                  onChange={(e) => setFilter(e.target.value)}
                >
                  <option value="">All vehicles</option>
                  {["EV-0001", "EV-0002", "EV-0003"].map((x) => (
                    <option key={x}>{x}</option>
                  ))}
                </select>
              </section>
              <div className="timeline">
                {!events.length && <p>Waiting for a labeled fault…</p>}
                {events.map((e) => (
                  <div className="incident" key={e.vehicle + e.opened}>
                    <section>
                      <a href={"/?vehicle=" + e.vehicle}>{e.vehicle} ↗</a>
                      <b className={e.severity}>{e.severity}</b>
                    </section>
                    <h3>{e.kind}</h3>
                    <span>
                      {e.evidence.value} {e.evidence.unit} · {e.hits} reports
                    </span>
                    <span>
                      Isolation Forest ·{" "}
                      {e.evidence.model ? "Outlier" : "Within model range"}
                    </span>
                    <section>
                      <span>
                        {fmt(e.opened)} – {fmt(e.last_seen)}
                      </span>
                      <button
                        disabled={pending}
                        onClick={() => ask("Explain " + e.vehicle)}
                      >
                        Explain latest
                      </button>
                    </section>
                  </div>
                ))}
              </div>
            </div>
            <div className="panel">
              <section>
                <h2>Ask FleetOS</h2>
                <ShieldCheck />
              </section>
              <div className="inside">
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    ask(q);
                  }}
                >
                  <input
                    aria-label="Fleet question"
                    required
                    minLength={3}
                    maxLength={240}
                    value={q}
                    onChange={(e) => setQ(e.target.value)}
                  />
                  <button className="primary" disabled={pending}>
                    <Send /> Ask
                  </button>
                </form>
                <div className="examples">
                  {examples.map((x) => (
                    <button key={x} disabled={pending} onClick={() => ask(x)}>
                      {x}
                    </button>
                  ))}
                </div>
                {pending ? (
                  <p>Checking fleet records…</p>
                ) : result ? (
                  <>
                    <small>{result.mode}</small>
                    <p className="answer">{result.summary}</p>
                    <div className="table">
                      {result.rows?.map((v) => (
                        <a key={v.id + v.timestamp} href={"/?vehicle=" + v.id}>
                          <b>{v.id}</b>
                          <span>{v.speed} mph</span>
                          <span>AC {v.ac ? "on" : "off"}</span>
                          <span>{v.battery}%</span>
                          {result.rows && result.rows.length <= 2 && (
                            <span>
                              {v.battery_temp} °C · {v.tire_psi} psi
                            </span>
                          )}
                          <span>{fmt(v.timestamp)}</span>
                        </a>
                      ))}
                    </div>
                  </>
                ) : (
                  <div className="empty">
                    <Activity />
                    <h2>Inspect a fleet snapshot</h2>Choose an incident or run a
                    suggested question.
                    <br />
                    Local search uses stored evidence and validated filters.
                  </div>
                )}
              </div>
            </div>
          </div>
        ) : (
          <>
            <div className="signals">
              {Object.entries(data?.inventory || {})
                .sort()
                .map(([v, n]) => (
                  <div key={v}>
                    <span>Version {v}</span>
                    <b>{n} vehicles</b>
                  </div>
                ))}
            </div>
            <div className="columns">
              <div className="panel">
                <section>
                  <h2>Software rollout</h2>
                  <em>{job?.phase || "Ready"}</em>
                </section>
                <div className="inside">
                  <p>
                    Target the first online vehicles by ID that need this
                    version. Every 20th installation fails in this test.
                  </p>
                  <div className="controls">
                    <select
                      aria-label="Version"
                      value={version}
                      onChange={(e) => setVersion(e.target.value)}
                    >
                      <option>2027.1.0</option>
                      <option>2027.1.1</option>
                    </select>
                    <select
                      aria-label="Group size"
                      value={count}
                      onChange={(e) => setCount(+e.target.value)}
                    >
                      {[10, 50, 100].map((n) => (
                        <option key={n} value={n}>
                          {n} vehicles
                        </option>
                      ))}
                    </select>
                    <button
                      disabled={
                        !data ||
                        pending ||
                        ["running", "queued"].includes(job?.phase || "")
                      }
                      className="primary"
                      onClick={() =>
                        act(
                          "deploy",
                          "Deploy " + version + " to " + count + " vehicles",
                        )
                      }
                    >
                      Deploy
                    </button>
                  </div>
                  {job && (
                    <>
                      <section>
                        <h3>{job.version}</h3>
                        <b>
                          {done} / {items.length}
                        </b>
                      </section>
                      <div className="track">
                        <div
                          style={{ width: (done / items.length) * 100 + "%" }}
                        />
                      </div>
                      <p>
                        {[
                          "queued",
                          "running",
                          "succeeded",
                          "failed",
                          "restored",
                        ]
                          .map(
                            (s) =>
                              items.filter((e) => e.state === s).length +
                              " " +
                              s,
                          )
                          .join(" · ")}
                      </p>
                      <button
                        disabled={pending || job.phase !== "complete"}
                        onClick={() =>
                          act(
                            "rollback",
                            "Restore all successful vehicles to their previous versions",
                          )
                        }
                      >
                        <RotateCcw /> Roll back
                      </button>
                      <div className="table">
                        {items.map((e) => (
                          <button key={e.id} onClick={() => choose(e.id)}>
                            <b>{e.id}</b>
                            {e.previous} → {data?.versions[e.id] || e.previous}
                            <span className={e.state}>{e.state}</span>
                          </button>
                        ))}
                      </div>
                    </>
                  )}
                </div>
              </div>
              <div>
                <div className="panel">
                  <section>
                    <h2>Simulated commands</h2>
                    <ShieldCheck />
                  </section>
                  <div className="inside">
                    <div className="controls">
                      <select
                        aria-label="Target vehicle"
                        value={id}
                        onChange={(e) => choose(e.target.value)}
                      >
                        {rows.map((v) => (
                          <option key={v.id}>{v.id}</option>
                        ))}
                      </select>
                      <select
                        aria-label="Command"
                        value={command}
                        onChange={(e) => setCommand(e.target.value)}
                      >
                        <option value="flash">Flash lights</option>
                        <option value="close_windows">Close windows</option>
                      </select>
                      <button
                        className="primary"
                        disabled={!vehicle || pending}
                        onClick={() =>
                          act(
                            command,
                            (command === "flash"
                              ? "Flash lights"
                              : "Close windows") +
                              " on " +
                              id,
                          )
                        }
                      >
                        Send
                      </button>
                    </div>
                    <p>
                      {id} · {data?.versions[id] || vehicle?.software} ·{" "}
                      {data?.commands[id] || "No commands sent"}
                    </p>
                  </div>
                </div>
                <div className="panel audit">
                  <section>
                    <h2>Audit log</h2>
                    <em>{data?.audit.length || 0}</em>
                  </section>
                  <div className="inside">
                    {!data?.audit.length && (
                      <span>No changes in this session.</span>
                    )}
                    {data?.audit.map((e) => (
                      <p key={e.at}>
                        <span>{fmt(e.at)}</span>
                        {e.message}
                      </p>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          </>
        )}
      </main>
    </>
  );
}
