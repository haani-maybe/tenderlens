// One-off batch ingest using the same parsers as the n8n workflow.
// Usage: node n8n/ingest_batch.js [--limit 100] [--pages 4] [--delay 3000] [--backend http://localhost:8000]
const { parseListing, parseDetail } = require("./parsers");
const args = Object.fromEntries(process.argv.slice(2).reduce((a, v, i, all) => (v.startsWith("--") ? [...a, [v.slice(2), all[i + 1]]] : a), []));
const LIMIT = +(args.limit || 100), PAGES = +(args.pages || 4), DELAY = +(args.delay || 3000);
const BACKEND = args.backend || "http://localhost:8000";
const TOKEN = process.env.INGEST_TOKEN || "change-me";
const UA = { "User-Agent": "TenderLens/0.1 (research batch)" };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function get(url) {
  for (let i = 0; i < 3; i++) {
    try { const r = await fetch(url, { headers: UA }); if (r.ok) return await r.text(); } catch {}
    await sleep(5000);
  }
  return null;
}

(async () => {
  let stats = { added: 0, duplicate: 0, noDoc: 0, failed: 0 };
  const seen = new Set();
  outer: for (let p = 1; p <= PAGES; p++) {
    const html = await get(`https://epms.ppra.gov.pk/public/tenders/active-tenders?page=${p}`);
    await sleep(DELAY);
    if (!html) { console.log(`page ${p}: could not fetch`); continue; }
    for (const t of parseListing(html)) {
      if (seen.has(t.source_id)) continue;
      seen.add(t.source_id);
      if (stats.added >= LIMIT) break outer;
      const detail = await get(t.detail_url);
      await sleep(DELAY);
      const pdf_url = detail && parseDetail(detail);
      if (!pdf_url) { stats.noDoc++; continue; }
      try {
        const r = await fetch(`${BACKEND}/ingest/tenders`, { method: "POST", signal: AbortSignal.timeout(300000),
          headers: { "Content-Type": "application/json", "X-Ingest-Token": TOKEN },
          body: JSON.stringify({ source: "ppra", ...t, pdf_url }) });
        const j = await r.json().catch(() => ({}));
        if (!r.ok) { stats.failed++; console.log(`FAIL ${t.source_id} ${r.status} ${JSON.stringify(j).slice(0, 120)}`); }
        else if (j.duplicate) stats.duplicate++;
        else { stats.added++; console.log(`+ ${t.source_id} [${j.status}] ${t.title.slice(0, 50)} | ${t.sector}`); }
      } catch (e) { stats.failed++; console.log(`FAIL ${t.source_id} ${e.message}`); }
    }
  }
  console.log("DONE", JSON.stringify(stats));
})();
