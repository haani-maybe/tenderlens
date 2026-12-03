import { useEffect, useState } from "react";
import { api, json } from "./api.js";
import CalendarLinks from "./CalendarLinks.jsx";
import DocLink, { STATE } from "./DocLink.jsx";
import SimilarWork from "./SimilarWork.jsx";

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
  const [tickError, setTickError] = useState("");

  useEffect(() => {
    setResult(null); setQa(null); setError(""); setAskError(""); setQuestion("");
    setWatchNote(""); setTickError("");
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

  // Identical wording shares a key, so every item with that key changes together.
  async function tick(key, done) {
    const set = (value) => setResult((r) => r && { ...r, checklist: { ...r.checklist,
      items: r.checklist.items.map((it) => (it.key === key ? { ...it, done: value } : it)) } });
    setTickError(""); set(done);
    try { await api(`/tenders/${tenderId}/checklist/${firmId}`, json("PUT", { key, done })); }
    catch (err) { set(!done); setTickError(err.message); }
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
  const cite = (field) => {
    const x = c.citations[field];
    return x && x.verified ? <> (<PageLink key={`${tenderId}-${field}`} tenderId={tenderId} page={x.page} />)</> : null;
  };

  return (
    <>
      <div className="card">
        <h3>{result.tender.title}</h3>
        <div className="muted">Tender #{tenderId}
          {result.tender.url && <> · <a href={result.tender.url} target="_blank" rel="noreferrer">Open on PPRA ↗</a></>}
        </div>
        <p>
          <button type="button" onClick={toggleWatch}>{watching ? "✓ Tracking (stop)" : "Track deadline"}</button>{" "}
          <span className="muted">{watchNote || (watching
            ? "You will get reminder emails before it closes and before any pre-bid meeting."
            : "Get reminder emails before it closes and before any pre-bid meeting.")}</span>
        </p>
        {c.closing_date
          ? <div><strong>Closes {c.closing_date}</strong> — {left(c.days_to_close)}{!c.document_closing_date && cite("closing_date")}</div>
          : <div className="muted">No closing date was found. Check the document.</div>}
        {c.document_closing_date && (
          <div className="err">The document says {c.document_closing_date}{cite("closing_date")}, but the PPRA listing says
            {" "}{c.closing_date}. Confirm the deadline on PPRA.</div>
        )}
        {c.pre_bid_meeting_date && (
          <div>Pre-bid meeting {c.pre_bid_meeting_date} — {until(c.days_to_pre_bid)}{cite("pre_bid_meeting_date")}</div>
        )}
        {c.procurement_method && <div className="muted">Procurement method: {c.procurement_method}{cite("procurement_method")}</div>}
        <CalendarLinks tenderId={tenderId} title={result.tender.title} url={result.tender.url} closing={c.closing_date}
          daysToClose={c.days_to_close} preBid={c.pre_bid_meeting_date} daysToPreBid={c.days_to_pre_bid} />

        <h4>Eligibility</h4>
        {verdicts.length === 0
          ? <div className="muted">No requirements were found automatically. Read the document yourself before deciding.</div>
          : <p className="muted">{count("not_met")} not met · {count("needs_review")} need review · {count("met")} met</p>}
        {verdicts.map((v) => (
          <div key={`${tenderId}-${firmId}-${v.index}`} className="item">
            <span className={`verdict ${v.verdict}`}>{LABEL[v.verdict]}</span> <strong>{v.criterion.text}</strong>
            <div className="muted">{v.reason}</div>
            <div className="quote">
              “{v.criterion.quote}” — <PageLink tenderId={tenderId} page={v.criterion.page} />
              {!v.criterion.verified && <div className="err">Quote not found on that page. Check it manually.</div>}
            </div>
            {v.evidence.map((d) => (
              <div key={d.id} className="muted">Your document: <DocLink firmId={firmId} doc={d} />
                {d.facts && d.facts.confirmed ? " — figures confirmed" : ""}</div>
            ))}
            {v.criterion.type === "similar_contracts" && v.criterion.verified &&
              <SimilarWork tenderId={tenderId} firmId={firmId} index={v.index} />}
          </div>
        ))}

        <h4>How bids are evaluated</h4>
        {c.evaluation_criteria.length === 0 && (
          <div className="muted">No evaluation criteria are recorded for this tender. Check the document.</div>
        )}
        <ul>
          {c.evaluation_criteria.map((x, i) => (
            <li key={`${tenderId}-${i}`}>{x.text} (<PageLink tenderId={tenderId} page={x.page} />)
              {/* the quote often carries the number that a short entry such as "Passing Marks" leaves out */}
              {x.quote.trim() !== x.text.trim() && <div className="quote">“{x.quote}”</div>}
              {!x.verified && <div className="err">Quote not found on that page. Check it manually.</div>}
            </li>
          ))}
        </ul>

        <h4>Checklist</h4>
        {c.items.length === 0 && <div className="muted">No documents were listed.</div>}
        {!c.bid_security_found && (
          <div className="muted">No bid security was found automatically. Check the document for one.</div>
        )}
        {c.items.length > 0 && (
          <p className="muted">
            {c.items.filter((it) => it.done).length} of {c.items.length} ticked off.
            {c.closing_date && c.days_to_close >= 0 && ` Have everything ready before ${c.closing_date}.`}
            {c.items.some((it) => it.status) && ` Your documents: ${have("valid")} on file, ${have("missing")} missing, ${
              have("expired") + have("expires_before_closing")} to renew. They are matched by type only, so check each one
              satisfies the clause.`}
          </p>
        )}
        {tickError && <div className="err" role="alert">{tickError}</div>}
        {c.items.map((it, i) => (
          <div key={`${tenderId}-${i}`} className="item">
            <input type="checkbox" checked={it.done} aria-label={`Prepared: ${it.text}`}
              onChange={(e) => tick(it.key, e.target.checked)} />{" "}
            {it.status && <><span className={`verdict ${STATE[it.status][1]}`}>{STATE[it.status][0]}</span>{" "}</>}
            <span className={it.done ? "done" : ""}>{it.text}</span>
            {it.page ? <> (<PageLink tenderId={tenderId} page={it.page} />)</> : ""}
            {it.verified === false && <div className="err">Quote not found on that page. Check it manually.</div>}
            {it.matches.map((m) => (
              <div key={m.type} className="muted">
                {m.type_label}:{" "}
                {m.document ? <><DocLink firmId={firmId} doc={m.document} />{m.status !== "valid" && ` — ${STATE[m.status][0].toLowerCase()}`}</>
                  : "none on file"}
              </div>
            ))}
          </div>
        ))}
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
