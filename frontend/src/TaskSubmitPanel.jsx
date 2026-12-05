import React, { useState } from "react";
import { api } from "./api";

const TASK_TYPE_DEFAULTS = {
  email: {
    name: "Send welcome email",
    payload: {
      to: "user@example.com",
      subject: "Welcome to Distributed TaskFlow",
      body: "Your background worker pipeline is up and running!",
      allow_random_failure: false,
    },
  },
  bulk_email: {
    name: "Monthly customer newsletter",
    payload: {
      recipient_count: 250,
      batch_size: 50,
      subject: "Product Release Notes",
      body: "Check out our latest features.",
    },
  },
  report_generation: {
    name: "Monthly sales PDF report",
    payload: {
      report_type: "sales",
      date_range: { start: "2026-01-01", end: "2026-01-31" },
      filters: { region: "EMEA" },
    },
  },
  image_processing: {
    name: "Resize & compress image",
    payload: {
      image_url: "https://example.com/photo.jpg",
      operations: ["resize", "filter", "compress"],
      width: 800,
      height: 450,
      quality: 80,
    },
  },
  data_import: {
    name: "Process 10,000 customer records",
    payload: {
      record_count: 10000,
      chunk_size: 2000,
    },
  },
  data_export: {
    name: "Export task history CSV",
    payload: {
      format: "csv",
      limit: 500,
    },
  },
};

export default function TaskSubmitPanel({ onTaskCreated }) {
  const [taskType, setTaskType] = useState("report_generation");
  const [name, setName] = useState(TASK_TYPE_DEFAULTS.report_generation.name);
  const [priority, setPriority] = useState(5);
  const [scheduledAt, setScheduledAt] = useState("");
  const [simulateFailure, setSimulateFailure] = useState(false);
  const [payloadText, setPayloadText] = useState(
    JSON.stringify(TASK_TYPE_DEFAULTS.report_generation.payload, null, 2)
  );
  const [uploadFile, setUploadFile] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState(null);

  function handleTypeChange(nextType) {
    setTaskType(nextType);
    const preset = TASK_TYPE_DEFAULTS[nextType];
    setName(preset.name);
    setPayloadText(JSON.stringify(preset.payload, null, 2));
    setUploadFile(null);
    setFeedback(null);
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setSubmitting(true);
    setFeedback(null);
    try {
      let created;
      if (uploadFile && (taskType === "data_import" || taskType === "image_processing")) {
        const fd = new FormData();
        fd.append("file", uploadFile);
        fd.append("name", name);
        fd.append("task_type", taskType);
        fd.append("priority", String(priority));
        created = await api.uploadTaskFile(fd);
      } else {
        const parsed = JSON.parse(payloadText || "{}");
        if (simulateFailure) {
          parsed.simulate_failure = true;
        }
        created = await api.createTask({
          name,
          task_type: taskType,
          priority: Number(priority),
          payload: parsed,
          scheduled_at: scheduledAt ? new Date(scheduledAt).toISOString() : null,
        });
      }

      setFeedback({
        type: "success",
        message: `Task queued! ID: ${created.id} (status: ${created.status})`,
      });
      onTaskCreated?.(created);
    } catch (err) {
      setFeedback({ type: "error", message: err.message });
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="card">
      <div className="section-header">
        <h3 className="section-title">Submit Background Job</h3>
        <span className="pill">FastAPI -&gt; PostgreSQL -&gt; Redis -&gt; Celery Worker</span>
      </div>

      {feedback && (
        <div className={`alert alert-${feedback.type}`}>{feedback.message}</div>
      )}

      <form onSubmit={handleSubmit}>
        <div className="form-grid">
          <div className="field">
            <label>Task Type</label>
            <select
              className="select"
              value={taskType}
              onChange={(e) => handleTypeChange(e.target.value)}
            >
              <option value="report_generation">PDF Report Generation</option>
              <option value="email">Single Email</option>
              <option value="bulk_email">Bulk Email Campaign</option>
              <option value="image_processing">Image Processing (Pillow)</option>
              <option value="data_import">Bulk Data Import (CSV / JSON / Scale)</option>
              <option value="data_export">Data Export (CSV / JSON)</option>
            </select>
          </div>

          <div className="field">
            <label>Task Name</label>
            <input
              className="input"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>

          <div className="field">
            <label>Priority (0 = lowest, 9 = highest): {priority}</label>
            <input
              type="range"
              min="0"
              max="9"
              value={priority}
              onChange={(e) => setPriority(Number(e.target.value))}
              style={{ width: "100%", marginTop: "0.45rem" }}
            />
          </div>

          <div className="field">
            <label>Schedule For Later (optional)</label>
            <input
              className="input"
              type="datetime-local"
              value={scheduledAt}
              onChange={(e) => setScheduledAt(e.target.value)}
            />
          </div>
        </div>

        {(taskType === "data_import" || taskType === "image_processing") && (
          <div className="field" style={{ marginBottom: "1rem" }}>
            <label>
              Upload File (optional — {taskType === "data_import" ? "CSV / JSON" : "PNG / JPG / WebP"})
            </label>
            <input
              className="input"
              type="file"
              accept={taskType === "data_import" ? ".csv,.json" : ".png,.jpg,.jpeg,.webp"}
              onChange={(e) => setUploadFile(e.target.files?.[0] || null)}
            />
          </div>
        )}

        {!uploadFile && (
          <div className="field" style={{ marginBottom: "1rem" }}>
            <label>Payload (JSON)</label>
            <textarea
              className="textarea"
              rows={7}
              value={payloadText}
              onChange={(e) => setPayloadText(e.target.value)}
              style={{ fontFamily: "ui-monospace, monospace", fontSize: "0.8rem" }}
            />
          </div>
        )}

        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: "1rem" }}>
          <label style={{ display: "flex", alignItems: "center", gap: "0.5rem", fontSize: "0.84rem", cursor: "pointer" }}>
            <input
              type="checkbox"
              checked={simulateFailure}
              onChange={(e) => setSimulateFailure(e.target.checked)}
            />
            Simulate failure (demonstrates Celery exponential backoff retries)
          </label>

          <button className="btn btn-primary" disabled={submitting}>
            {submitting ? "Submitting..." : "Enqueue Background Task"}
          </button>
        </div>
      </form>
    </div>
  );
}
