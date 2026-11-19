import { useEffect, useState } from "react";
import { api, json } from "./api.js";

const LABEL = { met: "Met", not_met: "Not met", needs_review: "Needs review" };

export default function TenderView({ tenderId, firmId }) {
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [question, setQuestion] = useState("");
  const [qa, setQa] = useState(null);

  useEffect(() => {
    setResult(null); setQa(null); setError("");
    api(`/tenders/${tenderId}/eligibility/${firmId}`).then(setResult).catch((e) => setError(e.message));
  }, [tenderId, firmId]);

  async function ask(e) {
    e.preventDefault();
    setError(""); setQa(null);
    try { setQa(await api(`/tenders/${tenderId}/ask`, json("POST", { question }))); }
    catch (err) { setError(err.message); }
  }

  if (error && !result) return <div className="card err">{error}</div>;
  if (!result) return <div className="card muted">Reading tender…</div>;

  return (
    <>
      <div className="card">
        <h3>Eligibility (tender #{tenderId})</h3>
        {result.verdicts.length === 0 && <div className="muted">No criteria found. Read the document manually.</div>}
        {result.verdicts.map((v, i) => (
          <div key={i} style={{ margin: "12px 0" }}>
            <span className={`verdict ${v.verdict}`}>{LABEL[v.verdict]}</span> <strong>{v.criterion.text}</strong>
            <div className="muted">{v.reason}</div>
            <div className="quote">
              “{v.criterion.quote}” — page {v.criterion.page}
              {!v.criterion.verified && " (quote not found on page — check manually)"}
            </div>
          </div>
        ))}
        <h4>Checklist</h4>
        <ul>{result.checklist.items.map((it, i) => <li key={i}>{it.text}{it.page ? ` (p. ${it.page})` : ""}</li>)}</ul>
        {result.checklist.closing_date && <p>Closes {result.checklist.closing_date} — {result.checklist.days_to_close} days left</p>}
        <div className="muted">Decision support only, not legal advice. You submit bids yourself on EPADS.</div>
      </div>

      <form className="card" onSubmit={ask}>
        <h3>Ask the tender</h3>
        <input type="text" placeholder="Is a joint venture allowed?" value={question} onChange={(e) => setQuestion(e.target.value)} />
        <p><button type="submit" disabled={question.length < 3}>Ask</button></p>
        {error && <div className="err">{error}</div>}
        {qa && (
          <div>
            <strong>{qa.answer}</strong>
            {qa.citations.map((c, i) => <div key={i} className="quote">“{c.quote}” — page {c.page}</div>)}
            <div className="muted">Answers come only from the document.</div>
          </div>
        )}
      </form>
    </>
  );
}
