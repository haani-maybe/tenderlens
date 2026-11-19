// Parsers for epms.ppra.gov.pk pages. Used verbatim inside the n8n Code nodes (see build_workflow.js).
const BASE = "https://epms.ppra.gov.pk";

function text(s) {
  return (s || "").replace(/<[^>]+>/g, " ").replace(/&amp;/g, "&").replace(/\s+/g, " ").trim();
}

// Active-tenders listing -> [{source_id, title, agency, category, sector, closing, detail_url}]
function parseListing(html) {
  const out = [];
  for (const row of html.split(/(?=<tr class="cb-rt-main")/).slice(1)) {
    const id = (row.match(/tender-details\/([A-Z0-9]+)/) || [])[1];
    if (!id) continue;
    const title = text((row.match(/data-label="Tender Details">\s*<span>\s*<strong>([\s\S]*?)<\/strong>/) || [])[1]);
    const day = text((row.match(/data-label="Closing">\s*<strong[^>]*>([\s\S]*?)<\/strong>/) || [])[1]);
    const time = text((row.match(/data-label="Closing">[\s\S]*?<small[^>]*>([\s\S]*?)<\/small>/) || [])[1]);
    const agency = text((row.match(/Organization<\/span>\s*<span[^>]*>\s*<strong>([\s\S]*?)<\/strong>/) || [])[1]);
    const category = text((row.match(/Procurement Category<\/span>\s*<span[^>]*>\s*<span[^>]*>([\s\S]*?)<\/span>/) || [])[1]);
    const sector = text((row.match(/>Sector<\/span>\s*<span[^>]*>\s*<span[^>]*>([\s\S]*?)<\/span>/) || [])[1]);
    out.push({ source_id: id, title, agency, category, sector, closing: `${day} ${time}`.trim(),
               detail_url: `${BASE}/public/tenders/tender-details/${id}` });
  }
  return out;
}

// Tender detail page -> pdf_url of the bidding document (or null if none attached)
function parseDetail(html) {
  for (const m of html.matchAll(/<a\s[^>]*href="(\/pdf\?file=[^"]+)"[^>]*>([\s\S]*?)<\/a>/g)) {
    if (/tender document/i.test(text(m[2]))) return BASE + m[1];
  }
  return null;
}

module.exports = { parseListing, parseDetail, BASE };
