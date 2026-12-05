import React, { useEffect, useState } from "react";
import { api } from "./api";

export default function WorkersTab({ liveWorkers, liveQueues }) {
  const [workersData, setWorkersData] = useState(null);
  const [queues, setQueues] = useState({});

  async function refresh() {
    try {
      const [w, q] = await Promise.all([api.getWorkers(), api.getQueues()]);
      setWorkersData(w);
      setQueues(q.queues || {});
    } catch {
      // handled gracefully
    }
  }

  useEffect(() => {
    refresh();
  }, []);

  const displayQueues = Object.keys(liveQueues || {}).length ? liveQueues : queues;
  const workers = workersData?.workers || [];

  return (
    <div style={{ display: "grid", gap: "1.25rem" }}>
      <div className="card">
        <div className="section-header">
          <h3 className="section-title">Redis Broker Queue Depths</h3>
          <button className="btn btn-sm" onClick={refresh}>
            Refresh
          </button>
        </div>
        {Object.entries(displayQueues).map(([qName, depth]) => (
          <div key={qName} className="queue-row">
            <span className="queue-name">{qName}</span>
            <div className="progress-track" style={{ flex: 1 }}>
              <div
                className="progress-fill"
                style={{ width: `${Math.min(100, Math.max(0, depth) * 10)}%` }}
              />
            </div>
            <span style={{ minWidth: "60px", textAlign: "right", fontSize: "0.84rem" }}>
              {depth >= 0 ? `${depth} pending` : "offline"}
            </span>
          </div>
        ))}
      </div>

      <div className="card">
        <div className="section-header">
          <h3 className="section-title">
            Celery Workers ({workersData?.worker_count ?? liveWorkers?.worker_count ?? 0})
          </h3>
        </div>
        {workers.length === 0 ? (
          <p style={{ color: "var(--text-muted)", fontSize: "0.88rem" }}>
            No Celery workers currently connected. Start workers via Docker Compose or{" "}
            <code>celery -A app.workers.celery_app worker</code>.
          </p>
        ) : (
          <div className="grid-2">
            {workers.map((w) => (
              <div
                key={w.name}
                style={{
                  background: "var(--bg)",
                  border: "1px solid var(--border)",
                  borderRadius: "10px",
                  padding: "1rem",
                }}
              >
                <div className="section-header" style={{ marginBottom: "0.5rem" }}>
                  <strong style={{ fontSize: "0.9rem" }}>{w.name}</strong>
                  <span className="badge badge-completed">{w.status}</span>
                </div>
                <div style={{ fontSize: "0.82rem", color: "var(--text-muted)" }}>
                  <div>Active Tasks: {w.active_tasks}</div>
                  <div>Reserved Tasks: {w.reserved_tasks}</div>
                  <div>Total Processed: {w.total_processed}</div>
                  <div>
                    Concurrency: {w.pool?.["max-concurrency"] ?? "N/A"}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
