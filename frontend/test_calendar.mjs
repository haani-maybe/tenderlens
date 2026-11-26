// Run: node test_calendar.mjs
import assert from "node:assert/strict";
import { events, googleUrl, ics, nextDay } from "./src/calendar.js";

assert.equal(nextDay("2026-12-31"), "2027-01-01");
assert.equal(nextDay("2028-02-28"), "2028-02-29");

const title = "Supply of laptops; servers, and a very long description of networking equipment for the ministry — lot 2";
const all = events({ tenderId: 7, title, url: "https://epms.ppra.gov.pk/x", closing: "2026-12-15", daysToClose: 14,
  preBid: "2026-12-08", daysToPreBid: 7 });
assert.deepEqual(all.map((e) => [e.kind, e.date]), [["pre-bid", "2026-12-08"], ["closing", "2026-12-15"]]);

// past or unknown dates produce no entry
assert.equal(events({ tenderId: 7, title, closing: "2026-11-01", daysToClose: -3, preBid: null }).length, 0);
assert.equal(events({ tenderId: 7, title, closing: "2026-12-01", daysToClose: 0 }).length, 1);

const url = new URL(googleUrl(all[1]));
assert.equal(url.host, "calendar.google.com");
assert.equal(url.searchParams.get("dates"), "20261215/20261216");
assert.equal(url.searchParams.get("text"), `Tender closes: ${title}`);

const file = ics(all, new Date("2026-12-01T10:20:30.456Z"));
assert.ok(file.startsWith("BEGIN:VCALENDAR\r\n") && file.endsWith("END:VCALENDAR\r\n"));
assert.equal(file.match(/BEGIN:VEVENT/g).length, 2);
assert.ok(file.includes("DTSTAMP:20261201T102030Z"));
assert.ok(file.includes("DTSTART;VALUE=DATE:20261215") && file.includes("DTEND;VALUE=DATE:20261216"));
const encoder = new TextEncoder();
for (const line of file.split("\r\n")) assert.ok(encoder.encode(line).length <= 75, `too long: ${line}`);
const unfolded = file.replace(/\r\n /g, "");
assert.ok(unfolded.includes(`SUMMARY:Tender closes: ${title.replace(";", "\\;").replace(",", "\\,")}`));
assert.ok(unfolded.includes("in the document.\\nhttps://epms.ppra.gov.pk/x"));
console.log("calendar ok");
