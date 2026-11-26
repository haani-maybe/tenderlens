// Calendar entries for a tender's dates. All-day events: the day is read reliably, the time and venue are not, so the
// description tells the person to check them. No sign-in or API key: a Google Calendar link, or an .ics file.

const compact = (iso) => iso.replaceAll("-", "");
export const nextDay = (iso) => new Date(Date.parse(`${iso}T00:00:00Z`) + 86400000).toISOString().slice(0, 10);

// Upcoming events only. daysTo* come from the server, which counts in Pakistan time.
export function events({ tenderId, title, url, closing, daysToClose, preBid, daysToPreBid }) {
  const link = url ? `\n${url}` : "";
  const out = [];
  if (preBid && daysToPreBid >= 0) {
    out.push({ kind: "pre-bid", label: "Pre-bid meeting", date: preBid, uid: `tender-${tenderId}-pre-bid@tenderlens`,
      title: `Pre-bid meeting: ${title}`, details: `Check the time and venue in the tender document.${link}` });
  }
  if (closing && daysToClose >= 0) {
    out.push({ kind: "closing", label: "Closing date", date: closing, uid: `tender-${tenderId}-closing@tenderlens`,
      title: `Tender closes: ${title}`, details: `Check the closing time on PPRA or in the document.${link}` });
  }
  return out;
}

export function googleUrl(e) {
  const q = new URLSearchParams({ action: "TEMPLATE", text: e.title,
    dates: `${compact(e.date)}/${compact(nextDay(e.date))}`, details: e.details });
  return `https://calendar.google.com/calendar/render?${q}`;
}

const escape = (s) => s.replace(/\\/g, "\\\\").replace(/;/g, "\\;").replace(/,/g, "\\,").replace(/\r?\n/g, "\\n");

// iCalendar lines are at most 75 bytes; a longer one continues on the next line after a space.
function fold(line) {
  const bytes = new TextEncoder();
  const parts = [""];
  let size = 0;
  for (const ch of line) {
    const n = bytes.encode(ch).length;
    if (size + n > 75) { parts.push(" "); size = 1; }
    parts[parts.length - 1] += ch;
    size += n;
  }
  return parts.join("\r\n");
}

export function ics(list, now = new Date()) {
  const stamp = now.toISOString().replace(/[-:]/g, "").replace(/\.\d+/, "");
  const lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//TenderLens//EN"];
  for (const e of list) {
    lines.push("BEGIN:VEVENT", `UID:${e.uid}`, `DTSTAMP:${stamp}`, `DTSTART;VALUE=DATE:${compact(e.date)}`,
      `DTEND;VALUE=DATE:${compact(nextDay(e.date))}`, `SUMMARY:${escape(e.title)}`, `DESCRIPTION:${escape(e.details)}`,
      "BEGIN:VALARM", "ACTION:DISPLAY", "TRIGGER:-P1D", `DESCRIPTION:${escape(e.title)}`, "END:VALARM", "END:VEVENT");
  }
  lines.push("END:VCALENDAR");
  return lines.map(fold).join("\r\n") + "\r\n";
}
