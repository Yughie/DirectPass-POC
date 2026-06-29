import React, { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";

const initialState = {
  active_task_id: null,
  verified_completion_rate: 0,
  tasks: [],
};

const apiOrigin = import.meta.env.VITE_API_ORIGIN || "http://127.0.0.1:8000";
const streamOrigin = apiOrigin.replace(/^http/, "ws");

function App() {
  const [session, setSession] = useState(initialState);
  const [logs, setLogs] = useState([]);
  const completedTasks = useMemo(
    () => session.tasks.filter((task) => task.status === "completed"),
    [session.tasks],
  );
  const vcr = Math.round((session.verified_completion_rate || 0) * 100);

  useEffect(() => {
    let cancelled = false;

    async function loadState() {
      const response = await fetch(`${apiOrigin}/api/state`);
      if (!response.ok) {
        throw new Error(`state request failed: ${response.status}`);
      }
      const payload = await response.json();
      if (!cancelled) {
        setSession(payload);
      }
    }

    loadState().catch((error) => {
      setLogs((current) => appendLog(current, error.message, "error"));
    });

    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    const socket = new WebSocket(`${streamOrigin}/api/stream`);

    socket.onmessage = (event) => {
      const payload = JSON.parse(event.data);
      const message = formatMetric(payload);
      setLogs((current) => appendLog(current, message, payload.status || payload.event));
    };
    socket.onerror = () => {
      setLogs((current) => appendLog(current, "stream connection interrupted", "error"));
    };

    return () => socket.close();
  }, []);

  return (
    <main className="dashboard">
      <section className="status-band">
        <div>
          <p className="eyebrow">DirectPass automation</p>
          <h1>Harness status board</h1>
        </div>
        <div className="vcr-meter" aria-label={`Verified completion rate ${vcr}%`}>
          <strong>{vcr}%</strong>
          <span>VCR</span>
        </div>
      </section>

      <section className="progress-band" aria-label="Feature completion progress">
        <div className="progress-header">
          <span>{completedTasks.length} complete</span>
          <span>{session.tasks.length} total</span>
        </div>
        <div className="progress-track">
          <div className="progress-fill" style={{ width: `${vcr}%` }} />
        </div>
        <div className="task-grid">
          {session.tasks.map((task) => (
            <article className={`task-tile ${task.status}`} key={`${task.id}-${task.title}`}>
              <span>{task.id}</span>
              <strong>{task.title}</strong>
              <small>{task.status}</small>
            </article>
          ))}
        </div>
      </section>

      <section className="stream-band" aria-label="Automation runner stdout stream">
        <div className="stream-header">
          <h2>Runner stream</h2>
          <span>{session.active_task_id || "complete"}</span>
        </div>
        <ol className="log-list">
          {logs.map((log) => (
            <li className={log.kind} key={log.id}>
              <time>{log.time}</time>
              <span>{log.message}</span>
            </li>
          ))}
        </ol>
      </section>
    </main>
  );
}

function appendLog(logs, message, kind) {
  const next = {
    id: `${Date.now()}-${logs.length}`,
    time: new Date().toLocaleTimeString(),
    message,
    kind,
  };
  return [...logs.slice(-49), next];
}

function formatMetric(metric) {
  if (metric.event === "connected") {
    return `connected to ${metric.active_task_id || "idle"} stream`;
  }
  return [metric.tool, metric.status, metric.message].filter(Boolean).join(" | ");
}

createRoot(document.getElementById("root")).render(<App />);

export default App;
