import { useState } from "react";
import { api, json, token } from "./api.js";

export default function Login({ onLogin }) {
  const [mode, setMode] = useState("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      const r = await api(`/auth/${mode}`, json("POST", { email, password }));
      token.set(r.token);
      onLogin(r.email);
    } catch (err) { setError(err.message); }
    setBusy(false);
  }

  return (
    <form className="card" onSubmit={submit}>
      <h3>{mode === "login" ? "Log in" : "Create an account"}</h3>
      <label>Email</label>
      <input type="text" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
      <label>Password {mode === "register" && <span className="muted">(8 or more characters)</span>}</label>
      <input type="password" value={password} onChange={(e) => setPassword(e.target.value)}
        autoComplete={mode === "login" ? "current-password" : "new-password"} style={{ width: "100%", boxSizing: "border-box", padding: 6 }} />
      {error && <div className="err">{error}</div>}
      <div className="row">
        <button type="submit" disabled={busy}>{mode === "login" ? "Log in" : "Register"}</button>
        <button type="button" onClick={() => { setMode(mode === "login" ? "register" : "login"); setError(""); }}>
          {mode === "login" ? "Need an account?" : "Have an account?"}
        </button>
      </div>
    </form>
  );
}
