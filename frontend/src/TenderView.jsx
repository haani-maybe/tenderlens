import { useEffect, useState } from "react";
import { api, json } from "./api.js";
import DocLink, { STATE } from "./DocLink.jsx";

const LABEL = { met: "Met", not_met: "Not met", needs_review: "Needs review" };
const ORDER = { not_met: 0, needs_review: 1, met: 2 };
const left = (d) => (d < 0 ? "already closed" : d === 0 ? "closes today" : d === 1 ? "1 day left" : `${d} days left`);
const until = (d) => (d < 0 ? "already passed" : d === 0 ? "today" : d === 1 ? "tomorrow" : `in ${d} days`);

// "page 12" link that shows the page text under the quote, so the person can read the source.
function PageLink({ tenderId, page }) {
  const [text, setText] = useState(null);
  const [error, setError] = useState("");
  async function toggle() {
    if (text !== null) { setText(null); return; }
    setError("");
    try { setText((await api(`/tenders/${tenderId}/pages/${page}`)).text); }
    catch (err) { setError(err.message); }
  }
  return (
    <>
      <button type="button" className="linkish" onClick={toggle} aria-expanded={text !== null}>
        page {page} {text !== null ? "▲" : "▼"}
      </button>
      {error && <span className="err"> {error}</span>}
      {text !== null && <pre className="pagetext">{text.trim() || "(this page has no text)"}</pre>}
    </>
  );
}

export default function TenderView({ tenderId, firmId }) {
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [question, setQuestion] = useState("");
  const [qa, setQa] = useState(null);
  const [asking, setAsking] = useState(false);
  const [askError, setAskError] = useState("");
  const [watching, setWatching] = useState(false);
  const [watchNote, setWatchNote] = useState("");

  useEffect(() => {
    setResult(null); setQa(null); setError(""); setAskError(""); setQuestion("");
    setWatchNote("");
    api("/watches").then((w) => setWatching(w.some((x) => x.tender_id === tenderId))).catch(() => {});
    api(`/tenders/${tenderId}/eligibility/${firmId}`).then(setResult).catch((e) => setError(e.message));
  }, [tenderId, firmId]);

  async function toggleWatch() {
    setWatchNote("");
    try {
      if (watching) { await api(`/tenders/${tenderId}/watch`, { method: "DELETE" }); setWatching(false); }
      else { const r = await api(`/tenders/${tenderId}/watch`, { method: "POST" }); setWatching(true); setWatchNote(r.note || ""); }
    } catch (err) { setWatchNote(err.message); }
  }

  async function ask(e) {
    e.preventDefault();
    setAskError(""); setQa(null); setAsking(true);
    try { setQa(await api(`/tenders/${tenderId}/ask`, json("POST", { question: question.trim() }))); }
    catch (err) { setAskError(err.message); }
    setAsking(false);
  }

  if (error) return <div className="card err">{error}</div>;
  if (!result) return <div className="card muted">Reading tender…</div>;

  const verdicts = [...result.verdicts].sort((a, b) => ORDER[a.verdict] - ORDER[b.verdict]);
  const count = (k) => verdicts.filter((v) => v.verdict === k).length;
  const c = result.checklist;
  const have = (s) => c.items.filter((it) => it.status === s).length;

  return (
    <>
      <div className="card">
        <h3>Eligibility (tender #{tenderId})</h3>
        <p>
          <button type="button" onClick={toggleWatch}>{watching ? "✓ Tracking (stop)" : "Track deadline"}</button>{" "}
          <span className="muted">{watchNote || (watching ? "You will get reminder emails 7, 3 and 1 days before it closes." : "Get reminder emails before it closes.")}</span>
        </p>
        {c.closing_date
          ? <p><strong>Closes {c.closing_date}</strong> — {left(c.days_to_close)}</p>
          : <p className="muted">No closing date was found. Check the document.</p>}
        {c.document_closing_date && (
          <p className="err">The document says {c.document_closing_date}, but the PPRA listing says {c.closing_date}.
            Confirm the deadline on PPRA.</p>
        )}
        {c.pre_bid_meeting_date && <p>Pre-bid meeting {c.pre_bid_meeting_date} — {until(c.days_to_pre_bid)}</p>}
        {c.procurement_method && <p className="muted">Procurement method: {c.procurement_method}</p>}
        {verdicts.length === 0
          ? <div className="muted">No requirements were found automatically. Read the document yourself before deciding.</div>
          : <p className="muted">{count("not_met")} not met · {count("needs_review")} need review · {count("met")} met</p>}
        {verdicts.map((v, i) => (
          <div key={i} className="item">
            <span className={`verdict ${v.verdict}`}>{LABEL[v.verdict]}</span> <strong>{v.criterion.text}</strong>
            <div className="muted">{v.reason}</div>
            <div className="quote">
              “{v.criterion.quote}” — <PageLink tenderId={tenderId} page={v.criterion.page} />
              {!v.criterion.verified && <div className="err">Quote not found on that page. Check it manually.</div>}
            </div>
            {v.evidence.map((d) => (
              <div key={d.id} className="muted">Your document: <DocLink firmId={firmId} doc={d} /></div>
            ))}
          </div>
        ))}
        <h4>Checklist</h4>
        {c.items.length === 0 && <div className="muted">No documents were listed.</div>}
        {c.items.some((it) => it.status) && (
          <p className="muted">
            {have("valid")} on file · {have("missing")} missing · {have("expired") + have("expires_before_closing")} to renew.
            Documents are matched by type only, so check each one satisfies the clause. Items without a label were not matched.
          </p>
        )}
        <ul>
          {c.items.map((it, i) => (
            <li key={i}>
              {it.status && <><span className={`verdict ${STATE[it.status][1]}`}>{STATE[it.status][0]}</span>{" "}</>}
              {it.text}{it.page ? <> (<PageLink tenderId={tenderId} page={it.page} />)</> : ""}
              {it.matches.map((m) => (
                <div key={m.type} className="muted">
                  {m.type_label}:{" "}
                  {m.document ? <><DocLink firmId={firmId} doc={m.document} />{m.status !== "valid" && ` — ${STATE[m.status][0].toLowerCase()}`}</>
                    : "none on file"}
                </div>
              ))}
            </li>
          ))}
        </ul>
        <div className="muted">Decision support only, not legal advice. You submit bids yourself on EPADS.</div>
      </div>

      <form className="card" onSubmit={ask}>
        <h3>Ask the tender</h3>
        <label htmlFor="q" className="muted">Question about this document</label>
        <input id="q" type="text" placeholder="Is a joint venture allowed?" value={question}
          onChange={(e) => setQuestion(e.target.value)} />
        <p><button type="submit" disabled={asking || question.trim().length < 3}>{asking ? "Searching…" : "Ask"}</button></p>
        {askError && <div className="err" role="alert">{askError}</div>}
        {qa && (
          <div>
            <strong>{qa.answer}</strong>
            {qa.citations.map((q, i) => (
              <div key={i} className="quote">“{q.quote}” — <PageLink tenderId={tenderId} page={q.page} /></div>
            ))}
            <div className="muted">Answers come only from the document.</div>
          </div>
        )}
      </form>
    </>
  );
}
