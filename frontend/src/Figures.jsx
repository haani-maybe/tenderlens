import { useState } from "react";
import { api, json } from "./api.js";

const describe = (f) => f.amount_pkr
  ? `${f.year}: turnover Rs. ${f.amount_pkr.toLocaleString()}`
  : `${f.title}${f.value_pkr ? `, Rs. ${f.value_pkr.toLocaleString()}` : ""}${f.year ? ` (${f.year})` : ""}`;

// Figures read from one document. They are used in verdicts only after the person confirms them here.
export default function Figures({ firmId, doc, onChange }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [unticked, setUnticked] = useState([]);
  const path = `/firms/${firmId}/documents/${doc.id}`;
  const facts = doc.facts;

  async function run(request) {
    setError(""); setBusy(true);
    try { await request(); setUnticked([]); await onChange(); }
    catch (err) { setError(err.message); }
    setBusy(false);
  }
  function read() {
    if (!window.confirm(`Send the text of "${doc.title}" to the AI provider to read its figures?`)) return;
    run(() => api(`${path}/read`, { method: "POST" }));
  }
  const keep = facts ? facts.items.map((f, i) => i).filter((i) => facts.items[i].verified && !unticked.includes(i)) : [];

  return (
    <div className="muted">
      {!facts && <button type="button" className="linkish" onClick={read} disabled={busy}>
        {busy ? "Reading…" : "Read figures from this file"}</button>}
      {facts && facts.items.length === 0 && <div>No figures were found in this file.</div>}
      {facts && facts.items.map((f, i) => (
        <div key={i}>
          <label>
            {!facts.confirmed && (
              <input type="checkbox" disabled={!f.verified} checked={f.verified && !unticked.includes(i)}
                onChange={(e) => setUnticked(e.target.checked ? unticked.filter((x) => x !== i) : [...unticked, i])} />
            )}{" "}
            {describe(f)}
          </label>
          <div className="quote">“{f.quote}” — page {f.page}
            {!f.verified && <span className="err"> Quote not found in the file, so this cannot be used.</span>}</div>
        </div>
      ))}
      {facts && (
        <div>
          {facts.confirmed ? "Confirmed by you; used when checking tenders. " : facts.items.length > 0 &&
            <><button type="button" disabled={busy || keep.length === 0}
              onClick={() => run(() => api(`${path}/facts`, json("PUT", { keep })))}>
              Confirm ticked figures</button>{" "}Check each against the file first. </>}
          <button type="button" className="linkish" disabled={busy}
            onClick={() => run(() => api(`${path}/facts`, { method: "DELETE" }))}>Discard figures</button>
        </div>
      )}
      {error && <div className="err" role="alert">{error}</div>}
    </div>
  );
}
