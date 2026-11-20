import { useEffect, useState } from "react";
import { api, setUnauthorizedHandler, token } from "./api.js";
import FirmPanel from "./FirmPanel.jsx";
import Login from "./Login.jsx";
import Shortlist from "./Shortlist.jsx";
import TenderView from "./TenderView.jsx";

const store = {
  get: () => { try { return Number(localStorage.getItem("firmId")) || null; } catch { return null; } },
  set: (v) => { try { v ? localStorage.setItem("firmId", v) : localStorage.removeItem("firmId"); } catch { /* private mode */ } },
};

export default function App() {
  const [email, setEmail] = useState(token.get() ? "…" : "");  // "" = logged out
  const logout = () => { token.set(""); store.set(null); setFirmId(null); setTab("firm"); setTenderId(null); setUploadId(null); setEmail(""); };
  useEffect(() => {
    setUnauthorizedHandler(() => { token.set(""); setEmail(""); });
    if (token.get()) api("/auth/me").then((m) => setEmail(m.email)).catch(() => {});
  }, []);
  const [firmId, setFirmId] = useState(store.get());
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
        {[["shortlist", "Shortlist"], ["upload", "Check a tender"], ["firm", "Firm"]].map(([k, label]) => (
          <button key={k} className={tab === k ? "active" : ""} onClick={() => setTab(k)}>{label}</button>
        ))}
      </nav>

      {tab === "firm" && <FirmPanel firmId={firmId} onSelect={pickFirm} />}

      {tab === "shortlist" && (tenderId ? (
        <>
          <p><button onClick={() => setTenderId(null)}>← Back to shortlist</button></p>
          <TenderView tenderId={tenderId} firmId={firmId} />
        </>
      ) : <Shortlist firmId={firmId} onOpen={setTenderId} />)}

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
