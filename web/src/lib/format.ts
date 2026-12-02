export const pct = (v: number | null | undefined) => (v == null ? "–" : `${Math.round(v * 100)} %`);

export const num = (v: number | null | undefined, digits = 2) =>
  v == null ? "–" : v.toLocaleString("de-DE", { minimumFractionDigits: digits, maximumFractionDigits: digits });

export const kickoff = (iso: string) =>
  new Date(iso).toLocaleString("de-DE", {
    weekday: "short",
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Europe/Berlin",
  });

export const teamHref = (name: string) => `/team/${encodeURIComponent(name)}`;

/** Zeitspanne in Millisekunden kurz auf Deutsch: „40 Min.“, „5 Std.“, „3 Tage“. */
export const span = (ms: number) => {
  const min = Math.max(0, Math.round(ms / 60000));
  if (min < 60) return `${min} Min.`;
  const h = Math.round(min / 60);
  if (h < 48) return `${h} Std.`;
  const d = Math.round(h / 24);
  return `${d} ${d === 1 ? "Tag" : "Tage"}`;
};
