// Dates as people read them, and "today" in the company's time zone.
export function formatDate(iso: string | null | undefined, timeZone?: string): string {
  if (!iso) return "—";
  const day = /^\d{4}-\d{2}-\d{2}$/.test(iso);
  return new Intl.DateTimeFormat("en-GB", { year: "numeric", month: "short", day: "2-digit", timeZone: day ? "UTC" : timeZone })
    .format(new Date(day ? `${iso}T00:00:00Z` : iso)).replace("Sept", "Sep");
}

export function todayIn(timeZone: string): string {
  return new Intl.DateTimeFormat("en-CA", { year: "numeric", month: "2-digit", day: "2-digit", timeZone }).format(new Date());
}

/** Whole days from today to a date: negative when it has passed. */
export function daysUntil(date: string, timeZone: string): number {
  return Math.round((Date.parse(`${date.slice(0, 10)}T00:00:00Z`) - Date.parse(`${todayIn(timeZone)}T00:00:00Z`)) / 86400000);
}

export function dueText(date: string, timeZone: string): string {
  const n = daysUntil(date, timeZone);
  if (n < 0) return `${-n} ${n === -1 ? "day" : "days"} overdue`;
  return n === 0 ? "due today" : n === 1 ? "due tomorrow" : `due in ${n} days`;
}

/** The moment a day starts (or the next one, with end) in the company's time zone, as the API wants it. */
export function dayEdge(date: string, timeZone: string, end = false): string {
  const wanted = Date.parse(`${date}T00:00:00Z`) + (end ? 86400000 : 0);
  let guess = wanted;
  for (let i = 0; i < 2; i++) {
    const p = Object.fromEntries(new Intl.DateTimeFormat("en-GB", { timeZone, hourCycle: "h23", year: "numeric", month: "2-digit",
      day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" }).formatToParts(new Date(guess)).map((x) => [x.type, x.value]));
    guess += wanted - Date.parse(`${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}:${p.second}Z`);
  }
  return new Date(guess).toISOString();
}
