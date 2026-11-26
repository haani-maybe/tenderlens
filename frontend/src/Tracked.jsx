import { useEffect, useState } from "react";
import { api } from "./api.js";
import CalendarLinks from "./CalendarLinks.jsx";

const when = (d) => (d == null ? "no closing date known" : d < 0 ? "closed" : d === 0 ? "closes today" : d === 1 ? "closes tomorrow" : `${d} days left`);

export default function Tracked({ onOpen }) {
  const [rows, setRows] = useState(null);
  const [error, setError] = useState("");

  const load = () => api("/watches").then(setRows).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  async function remove(id) {
    setError("");
    try { await api(`/tenders/${id}/watch`, { method: "DELETE" }); await load(); }
    catch (err) { setError(err.message); }
  }

  if (error && !rows) return <div className="card err">{error}</div>;
  if (!rows) return <div className="card muted">Loading…</div>;
  return (
    <div>
      <p className="muted">You get an email 7, 3 and 1 days before a tracked tender closes, and 3 and 1 days before its pre-bid
        meeting if the document gives one.</p>
      {error && <div className="err" role="alert">{error}</div>}
      {rows.length === 0 && <div className="card muted">Nothing tracked yet. Open a tender and press "Track deadline".</div>}
      {rows.map((w) => (
        <div className="card" key={w.tender_id}>
          <strong>{w.title}</strong>
          <div className="muted">
            {w.agency || "Unknown agency"} · {w.closing_date ? `closes ${w.closing_date} · ` : ""}
            <strong className={w.days_left != null && w.days_left <= 3 ? "err" : ""}>{when(w.days_left)}</strong>
          </div>
          {w.pre_bid_date && w.days_to_pre_bid >= 0 && <div className="muted">Pre-bid meeting {w.pre_bid_date}</div>}
          <CalendarLinks tenderId={w.tender_id} title={w.title} url={w.url} closing={w.closing_date}
            daysToClose={w.days_left} preBid={w.pre_bid_date} daysToPreBid={w.days_to_pre_bid} />
          <p>
            <button onClick={() => onOpen(w.tender_id)}>Open</button>{" "}
            <button onClick={() => remove(w.tender_id)}>Stop tracking</button>{" "}
            {w.url && <a href={w.url} target="_blank" rel="noreferrer">Open on PPRA ↗</a>}
          </p>
        </div>
      ))}
    </div>
  );
}
