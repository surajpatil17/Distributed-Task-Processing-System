import React, { useEffect, useState } from "react";
import { api, getAuthToken, getMonitorWebSocketUrl, setAuthToken } from "./api";
import AuthModal from "./AuthModal";
import SchedulesTab from "./SchedulesTab";
import TaskDetailDrawer from "./TaskDetailDrawer";
import TaskSubmitPanel from "./TaskSubmitPanel";
import WorkersTab from "./WorkersTab";

export default function App() {
  const [activeTab, setActiveTab] = useState("overview");
  const [wsConnected, setWsConnected] = useState(false);
  const [health, setHealth] = useState(null);
  const [stats, setStats] = useState({ total: 0, by_status: {}, by_type: {} });
  const [tasksData, setTasksData] = useState({ tasks: [], total: 0, page: 1, page_size: 15 });
  const [liveQueues, setLiveQueues] = useState({});
  const [liveWorkers, setLiveWorkers] = useState({ worker_count: 0, active_tasks: 0 });

  // Filters
  const [statusFilter, setStatusFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [page, setPage] = useState(1);

  // Modals / Drawers
  const [selectedTaskId, setSelectedTaskId] = useState(null);
  const [showAuthModal, setShowAuthModal] = useState(false);
  const [user, setUser] = useState(null);

  async function loadRestSnapshot() {
    try {
      const [h, s, t] = await Promise.all([
        api.getHealth().catch(() => null),
        api.getTaskStats(),
        api.listTasks({
          page,
          page_size: 15,
          status: statusFilter,
          task_type: typeFilter,
          search: searchQuery,
        }),
      ]);
      if (h) setHealth(h);
      setStats(s);
      setTasksData(t);
    } catch {
      // handled gracefully if user needs to log in
    }
  }

  useEffect(() => {
    if (getAuthToken()) {
      api.me().then(setUser).catch(() => setAuthToken(null));
    }
  }, []);

  useEffect(() => {
    loadRestSnapshot();
  }, [page, statusFilter, typeFilter, searchQuery, user]);

  useEffect(() => {
    let ws;
    let reconnectTimer;
    let pollTimer;

    function connectWs() {
      try {
        ws = new WebSocket(getMonitorWebSocketUrl());
        ws.onopen = () => setWsConnected(true);
        ws.onmessage = (event) => {
          try {
            const msg = JSON.parse(event.data);
            if (msg.type === "monitoring_update") {
              setLiveQueues(msg.queues || {});
              setLiveWorkers(msg.workers || {});
              loadRestSnapshot();
            }
          } catch {
            // ignore malformed frame
          }
        };
        ws.onclose = () => {
          setWsConnected(false);
          reconnectTimer = setTimeout(connectWs, 4000);
        };
        ws.onerror = () => ws.close();
      } catch {
        setWsConnected(false);
      }
    }

    connectWs();
    pollTimer = setInterval(loadRestSnapshot, 5000);

    return () => {
      clearTimeout(reconnectTimer);
      clearInterval(pollTimer);
      ws?.close();
    };
  }, [page, statusFilter, typeFilter, searchQuery]);

  async function handleRetry(e, taskId) {
    e.stopPropagation();
    await api.retryTask(taskId);
    loadRestSnapshot();
  }

  async function handleCancel(e, taskId) {
    e.stopPropagation();
    await api.cancelTask(taskId);
    loadRestSnapshot();
  }

  function handleLogout() {
    setAuthToken(null);
    setUser(null);
  }

  const byStatus = stats.by_status || {};
  const totalPages = Math.max(1, Math.ceil((tasksData.total || 0) / 15));

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-logo">DT</div>
          <div>
            <div className="brand-title">Distributed Task Processing System</div>
            <div className="brand-sub">FastAPI · Celery · Redis · PostgreSQL</div>
          </div>
        </div>

        <div className="topbar-right">
          <span className={`pill ${wsConnected ? "live" : ""}`}>
            <span className="dot" />
            {wsConnected ? "Live WebSocket" : "REST Polling"}
          </span>

          <span className={`pill ${health?.status === "healthy" ? "live" : "degraded"}`}>
            <span className="dot" />
            System: {health?.status || "checking"}
          </span>

          {user ? (
            <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
              <span className="pill">@{user.username}</span>
              <button className="btn btn-sm" onClick={handleLogout}>
                Sign Out
              </button>
            </div>
          ) : (
            <button className="btn btn-sm" onClick={() => setShowAuthModal(true)}>
              Sign In
            </button>
          )}

          <button
            className="btn btn-primary btn-sm"
            onClick={() => setActiveTab("submit")}
          >
            + New Task
          </button>
        </div>
      </header>

      <nav className="nav-tabs">
        <button
          className={`tab-btn ${activeTab === "overview" ? "active" : ""}`}
          onClick={() => setActiveTab("overview")}
        >
          Overview &amp; Tasks
        </button>
        <button
          className={`tab-btn ${activeTab === "submit" ? "active" : ""}`}
          onClick={() => setActiveTab("submit")}
        >
          Submit Job
        </button>
        <button
          className={`tab-btn ${activeTab === "workers" ? "active" : ""}`}
          onClick={() => setActiveTab("workers")}
        >
          Workers &amp; Queues
        </button>
        <button
          className={`tab-btn ${activeTab === "schedules" ? "active" : ""}`}
          onClick={() => setActiveTab("schedules")}
        >
          Scheduled Jobs
        </button>
      </nav>

      <main className="main-content">
        {activeTab === "overview" && (
          <>
            <div className="kpi-grid">
              <div className="card">
                <div className="kpi-label">Total Jobs</div>
                <div className="kpi-value">{stats.total || 0}</div>
              </div>
              <div className="card">
                <div className="kpi-label">Queued</div>
                <div className="kpi-value" style={{ color: "#60a5fa" }}>
                  {byStatus.queued || 0}
                </div>
              </div>
              <div className="card">
                <div className="kpi-label">Running</div>
                <div className="kpi-value" style={{ color: "#22d3ee" }}>
                  {byStatus.running || 0}
                </div>
              </div>
              <div className="card">
                <div className="kpi-label">Completed</div>
                <div className="kpi-value" style={{ color: "#34d399" }}>
                  {byStatus.completed || 0}
                </div>
              </div>
              <div className="card">
                <div className="kpi-label">Failed / Retrying</div>
                <div className="kpi-value" style={{ color: "#f87171" }}>
                  {(byStatus.failed || 0) + (byStatus.retrying || 0)}
                </div>
              </div>
              <div className="card">
                <div className="kpi-label">Active Workers</div>
                <div className="kpi-value" style={{ color: "#c084fc" }}>
                  {liveWorkers.worker_count ?? 0}
                </div>
              </div>
            </div>

            <div className="card">
              <div className="section-header">
                <h3 className="section-title">Task Queue &amp; Execution History</h3>
                <div className="filters-row">
                  <input
                    className="input"
                    placeholder="Search task name..."
                    value={searchQuery}
                    onChange={(e) => {
                      setSearchQuery(e.target.value);
                      setPage(1);
                    }}
                  />
                  <select
                    className="select"
                    value={statusFilter}
                    onChange={(e) => {
                      setStatusFilter(e.target.value);
                      setPage(1);
                    }}
                  >
                    <option value="">All Statuses</option>
                    <option value="queued">Queued</option>
                    <option value="running">Running</option>
                    <option value="retrying">Retrying</option>
                    <option value="completed">Completed</option>
                    <option value="failed">Failed</option>
                  </select>
                  <select
                    className="select"
                    value={typeFilter}
                    onChange={(e) => {
                      setTypeFilter(e.target.value);
                      setPage(1);
                    }}
                  >
                    <option value="">All Types</option>
                    <option value="email">Email</option>
                    <option value="bulk_email">Bulk Email</option>
                    <option value="report_generation">PDF Report</option>
                    <option value="image_processing">Image Processing</option>
                    <option value="data_import">Data Import</option>
                    <option value="data_export">Data Export</option>
                  </select>
                  <button className="btn btn-sm" onClick={loadRestSnapshot}>
                    Refresh
                  </button>
                </div>
              </div>

              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Task</th>
                      <th>Type</th>
                      <th>Status</th>
                      <th>Progress</th>
                      <th>Priority</th>
                      <th>Worker</th>
                      <th>Created</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {tasksData.tasks.length === 0 ? (
                      <tr>
                        <td
                          colSpan="8"
                          style={{ textAlign: "center", color: "var(--text-muted)", padding: "2rem" }}
                        >
                          No tasks found. Click <strong>+ New Task</strong> to submit one!
                        </td>
                      </tr>
                    ) : (
                      tasksData.tasks.map((task) => (
                        <tr
                          key={task.id}
                          className="clickable"
                          onClick={() => setSelectedTaskId(task.id)}
                        >
                          <td>
                            <div style={{ fontWeight: 600 }}>{task.name}</div>
                            <div style={{ fontSize: "0.73rem", color: "var(--text-muted)" }}>
                              {task.id.slice(0, 8)}...
                            </div>
                          </td>
                          <td>{task.task_type}</td>
                          <td>
                            <span className={`badge badge-${task.status}`}>{task.status}</span>
                          </td>
                          <td style={{ minWidth: "130px" }}>
                            <div className="progress-track">
                              <div
                                className="progress-fill"
                                style={{ width: `${task.progress ?? 0}%` }}
                              />
                            </div>
                            <div style={{ fontSize: "0.72rem", color: "var(--text-muted)", marginTop: "2px" }}>
                              {task.progress ?? 0}%
                            </div>
                          </td>
                          <td>{task.priority}</td>
                          <td style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
                            {task.worker_id || "—"}
                          </td>
                          <td style={{ fontSize: "0.78rem", color: "var(--text-muted)" }}>
                            {new Date(task.created_at).toLocaleTimeString()}
                          </td>
                          <td>
                            <div style={{ display: "flex", gap: "0.35rem" }}>
                              {task.output_file_path && task.status === "completed" && (
                                <a
                                  className="btn btn-primary btn-sm"
                                  href={api.getDownloadUrl(task.id)}
                                  target="_blank"
                                  rel="noreferrer"
                                  onClick={(e) => e.stopPropagation()}
                                >
                                  Download
                                </a>
                              )}
                              {(task.status === "failed" || task.status === "completed") && (
                                <button
                                  className="btn btn-sm"
                                  onClick={(e) => handleRetry(e, task.id)}
                                >
                                  Retry
                                </button>
                              )}
                              {task.status !== "completed" && task.status !== "failed" && (
                                <button
                                  className="btn btn-danger btn-sm"
                                  onClick={(e) => handleCancel(e, task.id)}
                                >
                                  Cancel
                                </button>
                              )}
                            </div>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>

              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  marginTop: "1rem",
                  fontSize: "0.82rem",
                  color: "var(--text-muted)",
                }}
              >
                <span>
                  Page {page} of {totalPages} ({tasksData.total} total)
                </span>
                <div style={{ display: "flex", gap: "0.5rem" }}>
                  <button
                    className="btn btn-sm"
                    disabled={page <= 1}
                    onClick={() => setPage((p) => p - 1)}
                  >
                    Previous
                  </button>
                  <button
                    className="btn btn-sm"
                    disabled={page >= totalPages}
                    onClick={() => setPage((p) => p + 1)}
                  >
                    Next
                  </button>
                </div>
              </div>
            </div>
          </>
        )}

        {activeTab === "submit" && (
          <TaskSubmitPanel
            onTaskCreated={(created) => {
              loadRestSnapshot();
              setSelectedTaskId(created.id);
            }}
          />
        )}

        {activeTab === "workers" && (
          <WorkersTab liveWorkers={liveWorkers} liveQueues={liveQueues} />
        )}

        {activeTab === "schedules" && (
          <SchedulesTab
            onTaskTriggered={() => {
              loadRestSnapshot();
              setActiveTab("overview");
            }}
          />
        )}
      </main>

      {selectedTaskId && (
        <TaskDetailDrawer
          taskId={selectedTaskId}
          onClose={() => setSelectedTaskId(null)}
          onActionDone={loadRestSnapshot}
        />
      )}

      {showAuthModal && (
        <AuthModal
          onClose={() => setShowAuthModal(false)}
          onAuthenticated={(u) => setUser(u)}
        />
      )}
    </div>
  );
}
