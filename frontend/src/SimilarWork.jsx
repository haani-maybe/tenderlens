import { useState } from "react";
import { api, json } from "./api.js";

// Asks the model which contracts look similar to a "similar work" requirement. Advice only: the verdict stays as it is.
export default function SimilarWork({ tenderId, firmId, index }) {
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function compare() {
    setError(""); setBusy(true);
    try { setResult(await api(`/tenders/${tenderId}/eligibility/${firmId}/similar`, json("POST", { index }))); }
    catch (err) { setError(err.message); }
    setBusy(false);
  }

  return (
    <div>
      <button type="button" className="linkish" onClick={compare} disabled={busy}>
        {busy ? "Comparing…" : "Compare with my contracts (sends contract titles to the AI provider)"}
      </button>
      {error && <div className="err" role="alert">{error}</div>}
      {result && result.contracts.length === 0 && <div className="muted">Your firm has no contracts recorded.</div>}
      {result && result.contracts.length > 0 && (
        <>
          <div className="muted">Suggestions only. You decide whether the work is of a similar nature.</div>
          <ul>
            {result.contracts.map((c, i) => (
              <li key={i} className="muted">
                <strong>{c.similar === null ? "No opinion" : c.similar ? "Looks similar" : "Looks different"}</strong>: {c.title}
                {c.value_pkr ? `, Rs. ${c.value_pkr.toLocaleString()}` : ", value not stated"}
                {c.meets_value === false && " (below the required value)"}
                {" · from "}{c.source === "profile" ? "your profile" : c.source}
                <div>{c.reason}</div>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
