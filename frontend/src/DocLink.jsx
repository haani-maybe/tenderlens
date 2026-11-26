import { useState } from "react";
import { download } from "./api.js";

export const STATE = {
  valid: ["On file", "met"], expires_before_closing: ["Expires before closing", "needs_review"],
  expired: ["Expired", "not_met"], missing: ["Missing", "not_met"],
};

// A document's name as a button that downloads it.
export default function DocLink({ firmId, doc }) {
  const [error, setError] = useState("");
  async function save() {
    setError("");
    try { await download(`/firms/${firmId}/documents/${doc.id}/file`, doc.filename); }
    catch (err) { setError(err.message); }
  }
  return (
    <>
      <button type="button" className="linkish" onClick={save}>{doc.title}</button>
      {doc.expires_on ? ` (expires ${doc.expires_on})` : ""}
      {error && <span className="err"> {error}</span>}
    </>
  );
}
