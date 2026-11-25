// Generates workflows/ppra_daily.json. Run: node build_workflow.js
// The parser source is embedded so the Code nodes run exactly the code tested in test_parsers.js.
const fs = require("fs");
const parsers = fs.readFileSync(__dirname + "/parsers.js", "utf8").replace(/module\.exports[\s\S]*$/, "");

const http = (name, position, extra) => ({
  id: name.toLowerCase().replace(/\W+/g, "-"), name, type: "n8n-nodes-base.httpRequest", typeVersion: 4.2, position, ...extra,
});
const code = (name, position, js) => ({
  id: name.toLowerCase().replace(/\W+/g, "-"), name, type: "n8n-nodes-base.code", typeVersion: 2, position,
  parameters: { mode: "runOnceForAllItems", jsCode: js },
});
const UA = { sendHeaders: true, headerParameters: { parameters: [{ name: "User-Agent", value: "TenderLens/0.1 (daily notice check)" }] } };
const polite = { batching: { batch: { batchSize: 1, batchInterval: 3000 } }, response: { response: { responseFormat: "text" } } };

const nodes = [
  { id: "schedule", name: "Every day 06:00", type: "n8n-nodes-base.scheduleTrigger", typeVersion: 1.2, position: [0, 0],
    parameters: { rule: { interval: [{ field: "cronExpression", expression: "0 6 * * *" }] } } },
  code("Listing pages", [220, 0], "return [1, 2, 3].map((page) => ({ json: { page } }));"),
  http("Fetch listing", [440, 0], { parameters: { method: "GET", url: "=https://epms.ppra.gov.pk/public/tenders/active-tenders?page={{ $json.page }}",
    ...UA, options: polite }, retryOnFail: true, maxTries: 3, waitBetweenTries: 5000 }),
  code("Parse listing", [660, 0], parsers + `
const seen = new Set();
const out = [];
for (const item of $input.all()) {
  for (const t of parseListing(item.json.data || "")) {
    if (!seen.has(t.source_id)) { seen.add(t.source_id); out.push({ json: t }); }
  }
}
return out;`),
  http("Fetch detail", [880, 0], { parameters: { method: "GET", url: "={{ $json.detail_url }}", ...UA, options: polite },
    retryOnFail: true, maxTries: 3, waitBetweenTries: 5000, onError: "continueRegularOutput" }),
  code("Parse detail", [1100, 0], parsers + `
const listing = $("Parse listing").all();
const out = [];
$input.all().forEach((item, i) => {
  const pdf_url = item.json.data ? parseDetail(item.json.data) : null;
  if (pdf_url) out.push({ json: { ...listing[i].json, pdf_url } });
});
return out;`),
  http("Send to TenderLens", [1320, 0], { parameters: { method: "POST", url: "={{ $env.BACKEND_URL }}/ingest/tenders",
    sendHeaders: true, headerParameters: { parameters: [{ name: "X-Ingest-Token", value: "={{ $env.INGEST_TOKEN }}" }] },
    sendBody: true, specifyBody: "json", jsonBody: "={{ JSON.stringify({ source: \"ppra\", ...$json }) }}", options: { timeout: 300000, batching: { batch: { batchSize: 1, batchInterval: 1000 } } } },
    retryOnFail: true, maxTries: 2, waitBetweenTries: 10000, onError: "continueRegularOutput" }),
  code("Summarise", [1540, 0], `
const results = $input.all().map((i) => i.json);
const listed = $("Parse listing").all().length;
const withPdf = $("Parse detail").all().length;
const failed = results.filter((r) => r.error).length;
const duplicates = results.filter((r) => r.duplicate === true).length;
const added = results.filter((r) => r.duplicate === false).length;
const problems = [];
if (listed === 0) problems.push("No tenders parsed from the PPRA listing (site layout may have changed or site is down).");
if (failed > 0) problems.push(failed + " tender(s) failed to ingest; they will be retried tomorrow.");
return [{ json: { listed, withPdf, noDocument: listed - withPdf, added, duplicates, failed, problems, alert: problems.length > 0 } }];`),
  { id: "if", name: "Problems?", type: "n8n-nodes-base.if", typeVersion: 2, position: [1760, 0], parameters: {
    conditions: { options: { version: 2, caseSensitive: true, typeValidation: "strict" }, combinator: "and",
      conditions: [{ id: "c1", leftValue: "={{ $json.alert }}", rightValue: true, operator: { type: "boolean", operation: "true", singleValue: true } }] } } },
  { id: "email", name: "Email alert", type: "n8n-nodes-base.emailSend", typeVersion: 2.1, position: [1980, -80], parameters: {
    fromEmail: "={{ $env.ALERT_EMAIL_FROM }}", toEmail: "={{ $env.ALERT_EMAIL_TO }}", subject: "TenderLens ingestion needs attention",
    emailFormat: "text", text: "={{ $json.problems.join(\"; \") + \" | listed=\" + $json.listed + \" added=\" + $json.added + \" duplicates=\" + $json.duplicates + \" failed=\" + $json.failed }}", options: {} },
    credentials: {}, notes: "Attach an SMTP credential (e.g. Gmail app password) in n8n before enabling." },
];

const chain = ["Every day 06:00", "Listing pages", "Fetch listing", "Parse listing", "Fetch detail", "Parse detail",
  "Send to TenderLens", "Summarise", "Problems?"];
const connections = {};
chain.forEach((n, i) => {
  if (i < chain.length - 1) connections[n] = { main: [[{ node: chain[i + 1], type: "main", index: 0 }]] };
});
connections["Problems?"] = { main: [[{ node: "Email alert", type: "main", index: 0 }], []] };

fs.mkdirSync(__dirname + "/workflows", { recursive: true });
fs.writeFileSync(__dirname + "/workflows/ppra_daily.json", JSON.stringify(
  { name: "TenderLens — PPRA daily ingestion", nodes, connections, settings: { executionOrder: "v1", timezone: "Asia/Karachi" }, active: false }, null, 2));
console.log("wrote workflows/ppra_daily.json");
