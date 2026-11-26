import { useEffect, useState } from "react";
import { api, json } from "./api.js";

const empty = { name: "", sectors: "", ntn: "", epads_registered: false, atl_active: false, years_experience: 0,
  staff_count: 0, turnover: "2023:0, 2024:0, 2025:0", contracts: "" };

// "2023:5000000, 2024:7000000" -> {"2023": 5000000, ...}; throws a readable message on bad input.
function parseTurnover(s) {
  const out = {};
  for (const part of s.split(",").map((p) => p.trim()).filter(Boolean)) {
    const [y, v] = part.split(":").map((x) => x.trim());
    const n = Number((v || "").replace(/_/g, ""));
    if (!/^\d{4}$/.test(y || "") || !Number.isFinite(n) || v === "" || v === undefined || n < 0) {
      throw new Error(`Turnover entry "${part}" should look like 2024:5000000`);
    }
    out[y] = n;
  }
  return out;
}
// one contract per line: "title, value_pkr"
function parseContracts(s) {
  return s.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => {
    const i = l.lastIndexOf(",");
    const title = (i < 0 ? l : l.slice(0, i)).trim();
    const value = Number((i < 0 ? "" : l.slice(i + 1)).trim());
    if (!title || i < 0 || !Number.isFinite(value) || value < 0) {
      throw new Error(`Contract line "${l}" should look like: Supply of laptops, 2500000`);
    }
    return { title, value_pkr: value };
  });
}
const toForm = (firm) => ({
  name: firm.name || "", sectors: (firm.sectors || []).join(", "),
  epads_registered: !!firm.epads_registered, atl_active: !!firm.atl_active,
  ntn: firm.ntn || "", years_experience: firm.years_experience || 0, staff_count: firm.staff_count || 0,
  turnover: Object.entries(firm.turnover || {}).map(([y, v]) => `${y}:${v}`).join(", "),
  contracts: (firm.past_contracts || []).map((c) => `${c.title}, ${c.value_pkr}`).join("\n"),
});

export default function FirmPanel({ firmId, firms, onChanged, onSelect }) {
  const [f, setF] = useState(empty);
  const [editing, setEditing] = useState(null); // id of the firm being edited, or null for a new one
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => { if (editing && !firms.some((x) => x.id === editing)) { setEditing(null); setF(empty); } }, [firms, editing]);

  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });

  async function startEdit() {
    setError(""); setSaved("");
    try { setF(toForm(await api(`/firms/${firmId}`))); setEditing(firmId); }
    catch (err) { setError(err.message); }
  }
  function cancelEdit() { setEditing(null); setF(empty); setError(""); }

  async function remove() {
    const firm = firms.find((x) => x.id === firmId);
    if (!window.confirm(`Delete "${firm ? firm.name : "this firm"}"? This cannot be undone.`)) return;
    setError("");
    try { await api(`/firms/${firmId}`, { method: "DELETE" }); cancelEdit(); await onChanged(); onSelect(null); }
    catch (err) { setError(err.message); }
  }

  async function save(e) {
    e.preventDefault();
    setError(""); setSaved("");
    let body;
    try {
      body = {
        name: f.name.trim(),
        sectors: f.sectors.split(",").map((s) => s.trim()).filter(Boolean),
        epads_registered: f.epads_registered, atl_active: f.atl_active,
        years_experience: Math.max(0, Math.floor(Number(f.years_experience) || 0)),
        ntn: f.ntn.trim(), staff_count: Math.max(0, Math.floor(Number(f.staff_count) || 0)),
        turnover: parseTurnover(f.turnover), past_contracts: parseContracts(f.contracts),
      };
    } catch (err) { setError(err.message); return; }
    setBusy(true);
    try {
      if (editing) {
        await api(`/firms/${editing}`, json("PUT", body));
        setSaved("Profile updated.");
        setEditing(null); setF(empty);
        await onChanged();
      } else {
        const { id } = await api("/firms", json("POST", body));
        setF(empty);
        await onChanged();
        onSelect(id);
      }
    } catch (err) { setError(err.message); }
    setBusy(false);
  }

  return (
    <>
      <div className="card">
        <h3>Choose a firm</h3>
        {firms.length === 0 && <div className="muted">No firms yet. Create one below.</div>}
        <select aria-label="Firm" value={firmId || ""} onChange={(e) => { cancelEdit(); onSelect(Number(e.target.value) || null); }}>
          <option value="">Select…</option>
          {firms.map((x) => <option key={x.id} value={x.id}>{x.name} — {(x.sectors || []).join(", ")}</option>)}
        </select>
        {firmId && !editing && (
          <p>
            <button type="button" onClick={startEdit}>Edit this firm</button>{" "}
            <button type="button" onClick={remove}>Delete</button>
          </p>
        )}
        {saved && <div className="muted">{saved}</div>}
      </div>

      <form className="card" onSubmit={save}>
        <h3>{editing ? "Edit firm profile" : "New firm profile"}</h3>
        <label htmlFor="f-name">Firm name</label>
        <input id="f-name" type="text" required value={f.name} onChange={set("name")} />
        <label htmlFor="f-sectors">Sectors (comma-separated, e.g. IT equipment, software)</label>
        <input id="f-sectors" type="text" required value={f.sectors} onChange={set("sectors")} />
        <label htmlFor="f-years">Years of experience</label>
        <input id="f-years" type="number" min="0" value={f.years_experience} onChange={set("years_experience")} />
        <label htmlFor="f-staff">Number of staff</label>
        <input id="f-staff" type="number" min="0" value={f.staff_count} onChange={set("staff_count")} />
        <label htmlFor="f-ntn">NTN (optional)</label>
        <input id="f-ntn" type="text" maxLength="50" value={f.ntn} onChange={set("ntn")} />
        <label htmlFor="f-turnover">Turnover by year, PKR (year:amount, comma-separated)</label>
        <input id="f-turnover" type="text" value={f.turnover} onChange={set("turnover")} />
        <label htmlFor="f-contracts">Past contracts (one per line: title, value in PKR)</label>
        <textarea id="f-contracts" rows="3" value={f.contracts} onChange={set("contracts")} />
        <label><input type="checkbox" checked={f.epads_registered} onChange={set("epads_registered")} /> Registered on EPADS</label>
        <label><input type="checkbox" checked={f.atl_active} onChange={set("atl_active")} /> On FBR Active Taxpayers List</label>
        <p>
          <button type="submit" disabled={busy}>{editing ? "Save changes" : "Save profile"}</button>{" "}
          {editing && <button type="button" onClick={cancelEdit}>Cancel</button>}
        </p>
        {error && <div className="err" role="alert">{error}</div>}
      </form>
    </>
  );
}
