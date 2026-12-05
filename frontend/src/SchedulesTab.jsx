import React, { useEffect, useState } from "react";
import { api } from "./api";

export default function SchedulesTab({ onTaskTriggered }) {
  const [schedules, setSchedules] = useState([]);
  const [name, setName] = useState("Hourly Sales PDF Summary");
  const [taskType, setTaskType] = useState("report_generation");
  const [intervalSeconds, setIntervalSeconds] = useState(300);
  const [error, setError] = useState("");

  async function loadSchedules() {
    try {
      const list = await api.listSchedules();
      setSchedules(list);
    } catch (err) {
      setError(err.message);
    }
  }

  useEffect(() => {
    loadSchedules();
  }, []);

  async function handleCreate(e) {
    e.preventDefault();
    setError("");
    try {
      await api.createSchedule({
        name,
        task_type: taskType,
        interval_seconds: Number(intervalSeconds),
        payload:
          taskType === "report_generation"
            ? { report_type: "sales" }
            : taskType === "data_export"
            ? { format: "csv", limit: 200 }
            : { recipient_count: 50 },
      });
      await loadSchedules();
    } catch (err) {
      setError(err.message);
    }
  }

  async function toggleActive(job) {
    await api.updateSchedule(job.id, { is_active: !job.is_active });
    await loadSchedules();
  }

  async function runNow(job) {
    await api.triggerSchedule(job.id);
    await loadSchedules();
    onTaskTriggered?.();
  }

  async function removeJob(job) {
    await api.deleteSchedule(job.id);
    await loadSchedules();
  }

  return (
    <div className="grid-2" style={{ gridTemplateColumns: "1fr 2fr" }}>
      <div className="card">
        <h3 className="section-title" style={{ marginBottom: "1rem" }}>
          New Recurring Job
        </h3>
        {error && <div className="alert alert-error">{error}</div>}
        <form onSubmit={handleCreate}>
          <div className="field" style={{ marginBottom: "0.75rem" }}>
            <label>Job Name</label>
            <input
              className="input"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <div className="field" style={{ marginBottom: "0.75rem" }}>
            <label>Task Type</label>
            <select
              className="select"
              value={taskType}
              onChange={(e) => setTaskType(e.target.value)}
            >
              <option value="report_generation">PDF Report Generation</option>
              <option value="data_export">Data Export (CSV)</option>
              <option value="bulk_email">Bulk Email Digest</option>
              <option value="data_import">Data Import Sync</option>
            </select>
          </div>
          <div className="field" style={{ marginBottom: "1rem" }}>
            <label>Interval (seconds)</label>
            <select
              className="select"
              value={intervalSeconds}
              onChange={(e) => setIntervalSeconds(Number(e.target.value))}
            >
              <option value={30}>Every 30 seconds</option>
              <option value={60}>Every 1 minute</option>
              <option value={300}>Every 5 minutes</option>
              <option value={3600}>Every 1 hour</option>
              <option value={86400}>Every 24 hours</option>
            </select>
          </div>
          <button className="btn btn-primary" style={{ width: "100%" }}>
            Create Schedule
          </button>
        </form>
      </div>

      <div className="card">
        <div className="section-header">
          <h3 className="section-title">Scheduled Jobs ({schedules.length})</h3>
          <button className="btn btn-sm" onClick={loadSchedules}>
            Refresh
          </button>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Name</th>
                <th>Type</th>
                <th>Interval</th>
                <th>Runs</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {schedules.length === 0 ? (
                <tr>
                  <td colSpan="6" style={{ textAlign: "center", color: "var(--text-muted)" }}>
                    No recurring scheduled jobs yet.
                  </td>
                </tr>
              ) : (
                schedules.map((job) => (
                  <tr key={job.id}>
                    <td>
                      <div style={{ fontWeight: 600 }}>{job.name}</div>
                      <div style={{ fontSize: "0.74rem", color: "var(--text-muted)" }}>
                        Next: {new Date(job.next_run_at).toLocaleString()}
                      </div>
                    </td>
                    <td>{job.task_type}</td>
                    <td>{job.interval_seconds}s</td>
                    <td>{job.run_count}</td>
                    <td>
                      <span className={`badge ${job.is_active ? "badge-completed" : "badge-failed"}`}>
                        {job.is_active ? "active" : "paused"}
                      </span>
                    </td>
                    <td>
                      <div style={{ display: "flex", gap: "0.35rem" }}>
                        <button className="btn btn-sm" onClick={() => runNow(job)}>
                          Run Now
                        </button>
                        <button className="btn btn-sm" onClick={() => toggleActive(job)}>
                          {job.is_active ? "Pause" : "Resume"}
                        </button>
                        <button className="btn btn-danger btn-sm" onClick={() => removeJob(job)}>
                          Delete
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
