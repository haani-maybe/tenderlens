import { useEffect, useState } from "react";
import { api, setUnauthorizedHandler, token } from "./api.js";
import Documents from "./Documents.jsx";
import FirmPanel from "./FirmPanel.jsx";
import Login from "./Login.jsx";
import Shortlist from "./Shortlist.jsx";
import TenderView from "./TenderView.jsx";
import Tracked from "./Tracked.jsx";

const store = {
  get: () => { try { return Number(localStorage.getItem("firmId")) || null; } catch { return null; } },
  set: (v) => { try { v ? localStorage.setItem("firmId", v) : localStorage.removeItem("firmId"); } catch { /* private mode */ } },
};

export default function App() {
  const [email, setEmail] = useState(token.get() ? "…" : "");  // "" = logged out
  const logout = () => { token.set(""); store.set(null); setFirmId(null); setFirms([]); setTab("firm"); setTenderId(null); setUploadId(null); setEmail(""); };
  useEffect(() => {
    setUnauthorizedHandler(() => { token.set(""); setEmail(""); });
    if (token.get()) api("/auth/me").then((m) => setEmail(m.email)).catch(() => {});
  }, []);
  const [firmId, setFirmId] = useState(store.get());
  const [firms, setFirms] = useState([]);
  const loadFirms = () => api("/firms").then(setFirms).catch(() => {});
  useEffect(() => { if (email) loadFirms(); }, [email]);
  const firm = firms.find((x) => x.id === firmId);
  const [tab, setTab] = useState(firmId ? "shortlist" : "firm");
  const [tenderId, setTenderId] = useState(null); // tender open from the shortlist
  const [uploadId, setUploadId] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const pickFirm = (id) => { setFirmId(id); store.set(id); setTenderId(null); setUploadId(null); if (id) setTab("shortlist"); };

  async function upload(e) {
    const file = e.target.files[0];
    if (!file) return;
    setBusy(true); setError(""); setUploadId(null);
    try {
      const form = new FormData();
      form.append("file", file);
      setUploadId((await api("/tenders", { method: "POST", body: form })).id);
    } catch (err) { setError(err.message); }
    setBusy(false);
  }

  return (
    <main>
      <h1>TenderLens</h1>
      <div className="muted">Find the tenders you can bid on, and why. A person decides every bid.</div>
      {!email ? <Login onLogin={setEmail} /> : <>
      <div className="muted">Signed in as {email} · <a href="#" onClick={(e) => { e.preventDefault(); logout(); }}>Log out</a></div>
      <nav className="tabs">
        {[["shortlist", "Shortlist"], ["upload", "Check a tender"], ["tracked", "Tracked"], ["firm", "Firm"]].map(([k, label]) => (
          <button key={k} className={tab === k ? "active" : ""} onClick={() => { setTab(k); setTenderId(null); }}>{label}</button>
        ))}
      </nav>

      {firm && tab !== "firm" && <div className="muted">Working as <strong>{firm.name}</strong> (change on the Firm tab)</div>}

      {tab === "firm" && <FirmPanel firmId={firmId} firms={firms} onChanged={loadFirms} onSelect={pickFirm} />}
      {tab === "firm" && firm && <Documents firmId={firm.id} firmName={firm.name} />}

      {tab === "shortlist" && (tenderId ? (
        <>
          <p><button onClick={() => setTenderId(null)}>← Back to shortlist</button></p>
          <TenderView tenderId={tenderId} firmId={firmId} />
        </>
      ) : <Shortlist firmId={firmId} onOpen={setTenderId} />)}

      {tab === "tracked" && (tenderId ? (
        <>
          <p><button onClick={() => setTenderId(null)}>← Back to tracked</button></p>
          {firmId ? <TenderView tenderId={tenderId} firmId={firmId} /> : <div className="card muted">Choose a firm on the Firm tab to see eligibility.</div>}
        </>
      ) : <Tracked onOpen={setTenderId} />)}

      {tab === "upload" && (
        !firmId ? <div className="card muted">Choose a firm on the Firm tab first.</div> : (
          <>
            <div className="card">
              <h3>Upload a tender PDF</h3>
              <input type="file" accept="application/pdf" disabled={busy} onChange={upload} />
              {busy && <div className="muted">Reading tender…</div>}
              {error && <div className="err">{error}</div>}
            </div>
            {uploadId && <TenderView tenderId={uploadId} firmId={firmId} />}
          </>
        )
      )}
      </>}
    </main>
  );
}
