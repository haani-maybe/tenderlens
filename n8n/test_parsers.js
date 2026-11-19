const assert = require("assert");
const fs = require("fs");
const { parseListing, parseDetail } = require("./parsers");

const items = parseListing(fs.readFileSync(__dirname + "/fixtures/listing.html", "utf8"));
assert.strictEqual(items.length, 3, "three rows");
const a = items[0];
assert.match(a.source_id, /^TS\d+E$/);
assert.ok(a.title.length > 3, "title");
assert.ok(a.agency.length > 3, "agency");
assert.ok(a.sector.length > 2, "sector");
assert.match(a.closing, /\d{4}/, "closing date");
assert.ok(a.detail_url.startsWith("https://epms.ppra.gov.pk/public/tenders/tender-details/"));

const pdf = parseDetail(fs.readFileSync(__dirname + "/fixtures/detail.html", "utf8"));
assert.ok(pdf && pdf.startsWith("https://epms.ppra.gov.pk/pdf?file="), "tender document link");
assert.strictEqual(parseDetail("<html>no links</html>"), null);
console.log("parsers ok", JSON.stringify(a), pdf.slice(0, 60));
