// Generates workflows/reminders_daily.json. Run: node build_reminders.js
// Every morning: ask the backend which tracked tenders need a deadline email, send each one, then tell the backend it was sent.
// The SMTP credential is attached in n8n (same one the ingestion alert uses); it is not stored in this file.
const fs = require("fs");
const token = { sendHeaders: true, headerParameters: { parameters: [{ name: "X-Ingest-Token", value: "={{ $env.INGEST_TOKEN }}" }] } };

const nodes = [
  { id: "schedule", name: "Every day 07:00", type: "n8n-nodes-base.scheduleTrigger", typeVersion: 1.2, position: [0, 0],
    parameters: { rule: { interval: [{ field: "cronExpression", expression: "0 7 * * *" }] } } },
  { id: "due", name: "Due reminders", type: "n8n-nodes-base.httpRequest", typeVersion: 4.2, position: [220, 0],
    parameters: { method: "GET", url: "={{ $env.BACKEND_URL }}/admin/reminders/due", ...token, options: { timeout: 60000 } },
    retryOnFail: true, maxTries: 3, waitBetweenTries: 5000 },
  { id: "email", name: "Send reminder", type: "n8n-nodes-base.emailSend", typeVersion: 2.1, position: [440, 0],
    parameters: { fromEmail: "={{ $env.ALERT_EMAIL_FROM }}", toEmail: "={{ $json.to }}", subject: "={{ $json.subject }}",
      emailFormat: "text", text: "={{ $json.body }}", options: {} },
    credentials: {}, notes: "Attach the SMTP credential in n8n before enabling." },
  { id: "sent", name: "Mark sent", type: "n8n-nodes-base.httpRequest", typeVersion: 4.2, position: [660, 0],
    parameters: { method: "POST", url: "={{ $env.BACKEND_URL }}/admin/reminders/sent", ...token, sendBody: true, specifyBody: "json",
      jsonBody: "={{ JSON.stringify({ watch_id: $('Due reminders').item.json.watch_id, days_left: $('Due reminders').item.json.days_left, kind: $('Due reminders').item.json.kind }) }}",
      options: { timeout: 60000 } } },
];
const chain = nodes.map((n) => n.name);
const connections = {};
chain.forEach((n, i) => { if (i < chain.length - 1) connections[n] = { main: [[{ node: chain[i + 1], type: "main", index: 0 }]] }; });

fs.mkdirSync(__dirname + "/workflows", { recursive: true });
fs.writeFileSync(__dirname + "/workflows/reminders_daily.json", JSON.stringify(
  { name: "TenderLens — deadline reminders", nodes, connections, settings: { executionOrder: "v1", timezone: "Asia/Karachi" }, active: false }, null, 2));
console.log("wrote workflows/reminders_daily.json");
