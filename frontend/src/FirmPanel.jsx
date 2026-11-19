import { useEffect, useState } from "react";
import { api, json } from "./api.js";

const empty = { name: "", sectors: "", epads_registered: false, atl_active: false, years_experience: 0,
  turnover: "2023:0, 2024:0, 2025:0", contracts: "" };

function parseTurnover(s) {
  return Object.fromEntries(
    s.split(",").map((p) => p.trim().split(":")).filter((p) => p.length === 2).map(([y, v]) => [y.trim(), Number(v)])
  );
}
// one contract per line: "title, value_pkr"
function parseContracts(s) {
  return s.split("\n").filter(Boolean).map((l) => {
    const [title, value] = l.split(",");
    return { title: title.trim(), value_pkr: Number(value) };
  });
}

export default function FirmPanel({ firmId, onSelect }) {
  const [firms, setFirms] = useState([]);
  const [f, setF] = useState(empty);
  const [error, setError] = useState("");

  const load = () => api("/firms").then(setFirms).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });

  async function save(e) {
    e.preventDefault();
    setError("");
    try {
      const { id } = await api("/firms", json("POST", {
        name: f.name,
        sectors: f.sectors.split(",").map((s) => s.trim()).filter(Boolean),
        epads_registered: f.epads_registered, atl_active: f.atl_active,
        years_experience: Number(f.years_experience),
        turnover: parseTurnover(f.turnover), past_contracts: parseContracts(f.contracts),
      }));
      setF(empty);
      await load();
      onSelect(id);
    } catch (err) { setError(err.message); }
  }

  return (
    <>
      <div className="card">
        <h3>Choose a firm</h3>
        {firms.length === 0 && <div className="muted">No firms yet. Create one below.</div>}
        <select value={firmId || ""} onChange={(e) => onSelect(Number(e.target.value) || null)}>
          <option value="">Select…</option>
          {firms.map((x) => <option key={x.id} value={x.id}>{x.name} — {(x.sectors || []).join(", ")}</option>)}
        </select>
      </div>

      <form className="card" onSubmit={save}>
        <h3>New firm profile</h3>
        <label>Firm name</label><input type="text" required value={f.name} onChange={set("name")} />
        <label>Sectors (comma-separated, e.g. IT equipment, software)</label>
        <input type="text" required value={f.sectors} onChange={set("sectors")} />
        <label>Years of experience</label>
        <input type="number" min="0" value={f.years_experience} onChange={set("years_experience")} />
        <label>Turnover by year, PKR (year:amount, comma-separated)</label>
        <input type="text" value={f.turnover} onChange={set("turnover")} />
        <label>Past contracts (one per line: title, value in PKR)</label>
        <textarea rows="3" value={f.contracts} onChange={set("contracts")} />
        <label><input type="checkbox" checked={f.epads_registered} onChange={set("epads_registered")} /> Registered on EPADS</label>
        <label><input type="checkbox" checked={f.atl_active} onChange={set("atl_active")} /> On FBR Active Taxpayers List</label>
        <p><button type="submit">Save profile</button></p>
        {error && <div className="err">{error}</div>}
      </form>
    </>
  );
}
