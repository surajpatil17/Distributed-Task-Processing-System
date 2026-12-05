import React, { useEffect, useState } from "react";
import { api } from "./api";

export default function TaskDetailDrawer({ taskId, onClose, onActionDone }) {
  const [task, setTask] = useState(null);
  const [logs, setLogs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  async function loadDetails() {
    try {
      const [t, l] = await Promise.all([
        api.getTask(taskId),
        api.getTaskLogs(taskId),
      ]);
      setTask(t);
      setLogs(l);
      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadDetails();
    const timer = setInterval(loadDetails, 2500);
    return () => clearInterval(timer);
  }, [taskId]);

  async function handleRetry() {
    await api.retryTask(taskId);
    await loadDetails();
    onActionDone?.();
  }

  async function handleCancel() {
    await api.cancelTask(taskId);
    await loadDetails();
    onActionDone?.();
  }

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <div className="drawer" onClick={(e) => e.stopPropagation()}>
        <div className="section-header">
          <div>
            <h3 className="section-title">{task?.name || "Task Details"}</h3>
            <div style={{ fontSize: "0.76rem", color: "var(--text-muted)" }}>
              {taskId}
            </div>
          </div>
          <button className="btn btn-sm" onClick={onClose}>
            Close
          </button>
        </div>

        {loading && <p style={{ color: "var(--text-muted)" }}>Loading task...</p>}
        {error && <div className="alert alert-error">{error}</div>}

        {task && (
          <>
            <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", marginBottom: "1rem" }}>
              <span className={`badge badge-${task.status}`}>{task.status}</span>
              <span className="pill">{task.task_type}</span>
              <span className="pill">Priority {task.priority}</span>
              <span className="pill">Retries {task.retry_count}/{task.max_retries}</span>
            </div>

            <div style={{ marginBottom: "1rem" }}>
              <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.8rem", marginBottom: "0.3rem" }}>
                <span>{task.progress_message || "Progress"}</span>
                <span>{task.progress}%</span>
              </div>
              <div className="progress-track">
                <div className="progress-fill" style={{ width: `${task.progress}%` }} />
              </div>
            </div>

            <div style={{ display: "flex", gap: "0.5rem", marginBottom: "1.25rem", flexWrap: "wrap" }}>
              {task.output_file_path && task.status === "completed" && (
                <a
                  className="btn btn-primary btn-sm"
                  href={api.getDownloadUrl(task.id)}
                  target="_blank"
                  rel="noreferrer"
                >
                  Download Output
                </a>
              )}
              {(task.status === "failed" || task.status === "completed") && (
                <button className="btn btn-sm" onClick={handleRetry}>
                  Retry Task
                </button>
              )}
              {task.status !== "completed" && task.status !== "failed" && (
                <button className="btn btn-danger btn-sm" onClick={handleCancel}>
                  Cancel Task
                </button>
              )}
            </div>

            {task.error_message && (
              <div className="alert alert-error">
                <strong>Error:</strong> {task.error_message}
              </div>
            )}

            <div style={{ marginBottom: "1rem" }}>
              <div className="kpi-label" style={{ marginBottom: "0.35rem" }}>
                Worker & Metadata
              </div>
              <div className="code-block">
                {JSON.stringify(
                  {
                    worker_id: task.worker_id,
                    celery_task_id: task.celery_task_id,
                    scheduled_at: task.scheduled_at,
                    started_at: task.started_at,
                    completed_at: task.completed_at,
                  },
                  null,
                  2
                )}
              </div>
            </div>

            <div style={{ marginBottom: "1rem" }}>
              <div className="kpi-label" style={{ marginBottom: "0.35rem" }}>
                Payload
              </div>
              <div className="code-block">
                {JSON.stringify(task.payload, null, 2)}
              </div>
            </div>

            {task.result && (
              <div style={{ marginBottom: "1rem" }}>
                <div className="kpi-label" style={{ marginBottom: "0.35rem" }}>
                  Result
                </div>
                <div className="code-block">
                  {JSON.stringify(task.result, null, 2)}
                </div>
              </div>
            )}

            <div>
              <div className="kpi-label" style={{ marginBottom: "0.5rem" }}>
                PostgreSQL Execution Logs ({logs.length})
              </div>
              {logs.length === 0 ? (
                <div style={{ fontSize: "0.82rem", color: "var(--text-muted)" }}>
                  No execution logs recorded yet.
                </div>
              ) : (
                logs.map((entry) => (
                  <div key={entry.id} className={`log-item ${entry.level}`}>
                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.73rem", color: "var(--text-muted)" }}>
                      <span>{entry.level}</span>
                      <span>{new Date(entry.created_at).toLocaleTimeString()}</span>
                    </div>
                    <div>{entry.message}</div>
                  </div>
                ))
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
}
