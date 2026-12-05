import React, { useState } from "react";
import { api, setAuthToken } from "./api";

export default function AuthModal({ onClose, onAuthenticated }) {
  const [mode, setMode] = useState("login");
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const resp =
        mode === "login"
          ? await api.login({ username, password })
          : await api.register({ username, email, password });
      setAuthToken(resp.access_token);
      onAuthenticated(resp.user);
      onClose();
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="section-header">
          <h3 className="section-title">
            {mode === "login" ? "Sign In" : "Create Account"}
          </h3>
          <button className="btn btn-sm" onClick={onClose}>
            Close
          </button>
        </div>

        {error && <div className="alert alert-error">{error}</div>}

        <form onSubmit={handleSubmit}>
          <div className="field" style={{ marginBottom: "0.75rem" }}>
            <label>{mode === "login" ? "Username or Email" : "Username"}</label>
            <input
              className="input"
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="e.g. operator1"
            />
          </div>

          {mode === "register" && (
            <div className="field" style={{ marginBottom: "0.75rem" }}>
              <label>Email</label>
              <input
                className="input"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="operator@example.com"
              />
            </div>
          )}

          <div className="field" style={{ marginBottom: "1rem" }}>
            <label>Password</label>
            <input
              className="input"
              type="password"
              required
              minLength={6}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Minimum 6 characters"
            />
          </div>

          <button
            className="btn btn-primary"
            style={{ width: "100%", marginBottom: "0.75rem" }}
            disabled={loading}
          >
            {loading
              ? "Please wait..."
              : mode === "login"
              ? "Sign In"
              : "Register & Sign In"}
          </button>
        </form>

        <div style={{ textAlign: "center", fontSize: "0.82rem", color: "var(--text-muted)" }}>
          {mode === "login" ? (
            <>
              Need an account?{" "}
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => setMode("register")}
              >
                Register
              </button>
            </>
          ) : (
            <>
              Already registered?{" "}
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => setMode("login")}
              >
                Sign In
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
