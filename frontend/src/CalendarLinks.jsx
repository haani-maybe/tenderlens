import { events, googleUrl, ics } from "./calendar.js";

function save(list, name) {
  const url = URL.createObjectURL(new Blob([ics(list)], { type: "text/calendar;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// "Add to calendar" for a tender's upcoming dates; renders nothing when there are none. Props: see calendar.events.
export default function CalendarLinks(props) {
  const list = events(props);
  if (!list.length) return null;
  return (
    <p className="muted">
      Add to Google Calendar:{" "}
      {list.map((e) => (
        <span key={e.kind}><a href={googleUrl(e)} target="_blank" rel="noreferrer">{e.label} ↗</a>{" "}</span>
      ))}
      · <button type="button" className="linkish" onClick={() => save(list, `tender-${props.tenderId}.ics`)}>
        Download calendar file
      </button>
    </p>
  );
}
