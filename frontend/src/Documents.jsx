import { useEffect, useRef, useState } from "react";
import { api } from "./api.js";
import DocLink, { STATE } from "./DocLink.jsx";
import Figures from "./Figures.jsx";

// The selected firm's certificates and statements. The person says what each one is; the files are not read.
export default function Documents({ firmId, firmName }) {
  const [data, setData] = useState(null);
  const [type, setType] = useState("");
  const [title, setTitle] = useState("");
  const [expires, setExpires] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const file = useRef(null);
  const current = useRef(firmId); // so a slow reply for one firm is not shown under another
  current.current = firmId;

  async function load() {
    try {
      const d = await api(`/firms/${firmId}/documents`);
      if (current.current === firmId) setData(d);
    } catch (err) { if (current.current === firmId) setError(err.message); }
  }
  useEffect(() => { setData(null); setError(""); setType(""); setTitle(""); setExpires(""); load(); }, [firmId]);

  async function add(e) {
    e.preventDefault();
    setError(""); setBusy(true);
    const form = new FormData();
    form.append("file", file.current.files[0]);
    form.append("doc_type", type);
    form.append("title", title);
    form.append("expires_on", expires);
    try {
      await api(`/firms/${firmId}/documents`, { method: "POST", body: form });
      file.current.value = ""; setType(""); setTitle(""); setExpires("");
      await load();
    } catch (err) { setError(err.message); }
    setBusy(false);
  }

  async function remove(doc) {
    if (!window.confirm(`Delete "${doc.title}"? This cannot be undone.`)) return;
    setError("");
    try { await api(`/firms/${firmId}/documents/${doc.id}`, { method: "DELETE" }); await load(); }
    catch (err) { setError(err.message); }
  }

  return (
    <form className="card" onSubmit={add}>
      <h3>Documents of {firmName}</h3>
      <div className="muted">Used to check tender requirements and your checklist, by the type and expiry date you give here.
        A file is sent to the AI provider only if you ask for its figures to be read (financial statements and experience
        certificates).</div>
      {data && data.documents.length === 0 && <p className="muted">No documents yet.</p>}
      {data && data.documents.map((d) => (
        <div className="item" key={d.id}>
          <span className={`verdict ${STATE[d.state][1]}`}>{d.state === "valid" ? "Current" : STATE[d.state][0]}</span>{" "}
          <DocLink firmId={firmId} doc={d} />
          <div className="muted">
            {d.type_label}{" · "}
            <button type="button" className="linkish" onClick={() => remove(d)}>Delete</button>
          </div>
          {d.readable && <Figures firmId={firmId} doc={d} onChange={load} />}
        </div>
      ))}
      <label htmlFor="d-type">Document type</label>
      <select id="d-type" required value={type} onChange={(e) => setType(e.target.value)}>
        <option value="">Select…</option>
        {data && data.types.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
      </select>
      <label htmlFor="d-title">Name (optional)</label>
      <input id="d-title" type="text" maxLength="200" value={title} onChange={(e) => setTitle(e.target.value)} />
      <label htmlFor="d-expires">Expiry date (leave empty if it does not expire)</label>
      <input id="d-expires" type="date" value={expires} onChange={(e) => setExpires(e.target.value)} />
      <label htmlFor="d-file">File (PDF, PNG or JPEG, up to 10 MB)</label>
      <input id="d-file" type="file" required ref={file} accept=".pdf,.png,.jpg,.jpeg" />
      <p><button type="submit" disabled={busy}>{busy ? "Adding…" : "Add document"}</button></p>
      {error && <div className="err" role="alert">{error}</div>}
    </form>
  );
}
