const API_BASE = import.meta.env.VITE_API_BASE || "";

export function getAuthToken() {
  return localStorage.getItem("dtps_token");
}

export function setAuthToken(token) {
  if (token) {
    localStorage.setItem("dtps_token", token);
  } else {
    localStorage.removeItem("dtps_token");
  }
}

async function request(path, options = {}) {
  const token = getAuthToken();
  const headers = { ...(options.headers || {}) };
  if (!(options.body instanceof FormData) && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (res.status === 204) return null;

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || `Request failed (${res.status})`);
  }
  return data;
}

export const api = {
  // Health
  getHealth: () => request("/api/v1/health"),

  // Auth
  register: (payload) =>
    request("/api/v1/auth/register", { method: "POST", body: JSON.stringify(payload) }),
  login: (payload) =>
    request("/api/v1/auth/login", { method: "POST", body: JSON.stringify(payload) }),
  me: () => request("/api/v1/auth/me"),

  // Tasks
  listTasks: (params = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") qs.set(k, v);
    });
    return request(`/api/v1/tasks/?${qs.toString()}`);
  },
  getTask: (id) => request(`/api/v1/tasks/${id}`),
  getTaskLogs: (id) => request(`/api/v1/tasks/${id}/logs`),
  getTaskStats: () => request("/api/v1/tasks/stats"),
  createTask: (payload) =>
    request("/api/v1/tasks/", { method: "POST", body: JSON.stringify(payload) }),
  uploadTaskFile: (formData) =>
    request("/api/v1/tasks/upload", { method: "POST", body: formData }),
  cancelTask: (id) => request(`/api/v1/tasks/${id}/cancel`, { method: "POST" }),
  retryTask: (id) => request(`/api/v1/tasks/${id}/retry`, { method: "POST" }),
  getDownloadUrl: (id) => `${API_BASE}/api/v1/tasks/${id}/download`,

  // Workers & Queues
  getWorkers: () => request("/api/v1/workers/"),
  getQueues: () => request("/api/v1/workers/queues"),

  // Schedules
  listSchedules: () => request("/api/v1/schedules/"),
  createSchedule: (payload) =>
    request("/api/v1/schedules/", { method: "POST", body: JSON.stringify(payload) }),
  updateSchedule: (id, payload) =>
    request(`/api/v1/schedules/${id}`, { method: "PATCH", body: JSON.stringify(payload) }),
  triggerSchedule: (id) =>
    request(`/api/v1/schedules/${id}/trigger`, { method: "POST" }),
  deleteSchedule: (id) =>
    request(`/api/v1/schedules/${id}`, { method: "DELETE" }),
};

export function getMonitorWebSocketUrl() {
  if (import.meta.env.VITE_WS_URL) {
    return import.meta.env.VITE_WS_URL;
  }
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}/ws/monitor`;
}
