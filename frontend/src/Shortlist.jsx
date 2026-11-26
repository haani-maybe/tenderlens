import { useEffect, useState } from "react";
import { api } from "./api.js";

const LEVEL = { relevant: "Relevant", borderline: "Borderline" };

export default function Shortlist({ firmId, onOpen }) {
  const [rows, setRows] = useState(null);
  const [borderline, setBorderline] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!firmId) return;
    setRows(null); setError("");
    api(`/firms/${firmId}/shortlist?include_borderline=${borderline}`).then(setRows).catch((e) => setError(e.message));
  }, [firmId, borderline]);

  if (!firmId) return <div className="card muted">Choose a firm on the Firm tab first.</div>;
  if (error) return <div className="card err">{error}</div>;
  if (!rows) return <div className="card muted">Loading shortlist…</div>;

  return (
    <div>
      <div className="row">
        <strong>{rows.length} tender{rows.length === 1 ? "" : "s"}</strong>
        <label className="inline">
          <input type="checkbox" checked={borderline} onChange={(e) => setBorderline(e.target.checked)} /> include borderline
        </label>
      </div>
      <p className="muted">Tenders past their closing date are hidden.</p>
      {rows.length === 0 && (
        <div className="card muted">
          No open tender matches this firm's sectors yet. Check the sectors on the Firm tab, or wait for the next daily ingestion.
        </div>
      )}
      {rows.map((t) => (
        <div className="card" key={t.id}>
          <span className={`verdict ${t.level}`}>{LEVEL[t.level]}</span>{" "}
          <strong>{t.title}</strong>
          <div className="muted">
            {t.agency || "Unknown agency"}{t.closing ? ` · closes ${t.closing}` : ""}
          </div>
          <div className="chips">{t.reasons.map((r, i) => <span key={i} className="chip">{r}</span>)}</div>
          <p>
            <button onClick={() => onOpen(t.id)}>Check eligibility</button>{" "}
            {t.url && <a href={t.url} target="_blank" rel="noreferrer">Open on PPRA ↗</a>}
          </p>
          {t.status === "extraction_failed" && <div className="muted">Requirements could not be extracted. Read the document manually.</div>}
          {t.status === "ingested" && <div className="muted">Requirements are read when you open it (the first open takes a little longer).</div>}
        </div>
      ))}
    </div>
  );
}
