"use client";

import { useState } from "react";
import type { MatchChance, MatchEvent } from "@/lib/api";
import { num } from "@/lib/format";
import { shortName } from "@/lib/teams";
import { TeamName } from "./TeamName";

const SYMBOL: Record<MatchEvent["art"], string> = {
  tor: "⚽",
  eigentor: "⚽",
  rot: "🟥",
  gelbrot: "🟥",
  elfmeter_vergeben: "✕",
};
const LABEL: Record<MatchEvent["art"], string> = {
  tor: "Tor",
  eigentor: "Eigentor",
  rot: "Rote Karte",
  gelbrot: "Gelb-Rot",
  elfmeter_vergeben: "Elfmeter vergeben",
};

/** Spielminute zur Anzeige: FotMob führt die Nachspielzeit als Bruchteile hinter der 45. bzw. 90. Minute. */
function minuteLabel(m: number): string {
  if (m > 45 && m < 46) return "45+";
  if (m > 90) return "90+";
  return `${Math.floor(m)}.`;
}

const RESULT: Record<MatchChance["ergebnis"], string> = {
  tor: "Tor",
  gehalten: "gehalten",
  geblockt: "geblockt",
  vorbei: "vorbei",
  pfosten: "Pfosten",
};

/** Schlüssel einer Minute: Nachspielzeit der Halbzeiten zusammengefasst (Momentum 45.5 ↔ Chance 45+2). */
const momentumKey = (m: number) => (m > 90 ? "90+" : m > 45 && m < 46 ? "45+" : String(Math.floor(m)));
const chanceKey = (c: MatchChance) => (c.nachspiel && (c.minute === 45 || c.minute === 90) ? `${c.minute}+` : String(c.minute));
const chanceText = (c: MatchChance) =>
  `${c.minute}${c.nachspiel ? `+${c.nachspiel}` : ""}. ${c.elfmeter ? "Elfmeter" : "Chance"}: ${c.spieler}, ${num(c.xg, 2)} xG, ${RESULT[c.ergebnis]}`;

/** Glatte Kurve durch die Punkte (Catmull-Rom als kubische Bézier-Stücke). */
function curve(pts: [number, number][]): string {
  return pts
    .slice(1)
    .map((p, i) => {
      const p0 = pts[Math.max(i - 1, 0)];
      const p1 = pts[i];
      const p3 = pts[Math.min(i + 2, pts.length - 1)];
      const c1 = [p1[0] + (p[0] - p0[0]) / 6, p1[1] + (p[1] - p0[1]) / 6];
      const c2 = [p[0] - (p3[0] - p1[0]) / 6, p[1] - (p3[1] - p1[1]) / 6];
      return `C${c1[0].toFixed(1)},${c1[1].toFixed(1)} ${c2[0].toFixed(1)},${c2[1].toFixed(1)} ${p[0].toFixed(1)},${p[1].toFixed(1)}`;
    })
    .join("");
}

/** Momentum über die Spielzeit wie bei FotMob als Welle: nach oben in der Farbe des Heimteams, wenn es drückt,
 * nach unten für den Gast (Wert -100 bis 100, leicht geglättet über die Nachbarminuten). Tore, Platzverweise und
 * vergebene Elfmeter stehen als Marken an der Zeitachse über bzw. unter dem Graphen, die Halbzeit als
 * gestrichelte Linie. Chancen ab 0,2 xG (ohne Tore und Elfmeter, die haben eigene Marken) stehen als Kreise direkt
 * über bzw. unter dem Graphen, größer je mehr xG. Beim Überfahren (Maus oder Finger) zeigt eine Linie die
 * Spielminute, wer gerade drückt und die Chancen dieser Minute. */
export function Momentum({
  data,
  events,
  chances,
  home,
  away,
}: {
  data: [number, number][];
  events: MatchEvent[];
  chances?: MatchChance[] | null;
  home: string;
  away: string;
}) {
  const [hover, setHover] = useState<number | null>(null); // Index in data
  const shots = chances ?? [];
  const end = Math.max(90, ...data.map(([m]) => m), ...events.map((e) => e.pos), ...shots.map((c) => c.pos));
  const W = 1000;
  const H = 200;
  const mid = H / 2;
  const x = (m: number) => ((m - 0.5) / end) * W;
  const y = (v: number) => mid - (Math.max(-100, Math.min(100, v)) / 100) * (mid - 4);
  const smooth = data.map(([m, v], i) => {
    const prev = data[i - 1]?.[1] ?? v;
    const next = data[i + 1]?.[1] ?? v;
    return [x(m), y((prev + 2 * v + next) / 4)] as [number, number];
  });
  const line = smooth.length ? `M${smooth[0][0].toFixed(1)},${smooth[0][1].toFixed(1)}${curve(smooth)}` : "";
  const area = smooth.length
    ? `M${smooth[0][0].toFixed(1)},${mid}L${smooth[0][0].toFixed(1)},${smooth[0][1].toFixed(1)}${curve(smooth)}` +
      `L${smooth[smooth.length - 1][0].toFixed(1)},${mid}Z`
    : "";
  const left = (m: number) => `${(Math.min(Math.max(m - 0.5, 0), end) / end) * 100}%`;
  const markers = (heim: boolean) =>
    events
      .filter((e) => e.heim === heim)
      .map((e, i) => (
        <span
          key={i}
          className={`absolute -translate-x-1/2 text-xs leading-none ${e.art === "eigentor" ? "opacity-60 grayscale" : ""}`}
          style={{ left: left(e.pos) }}
          title={`${e.minute}${e.nachspiel ? `+${e.nachspiel}` : ""}. ${LABEL[e.art]}: ${e.spieler}${
            e.stand ? ` (${e.stand[0]}:${e.stand[1]})` : ""
          }`}
        >
          {SYMBOL[e.art]}
        </span>
      ));
  // Kreise für Chancen ohne Tor (Tore und Elfmeter zeigen die Ereignis-Marken), Durchmesser 6 bis 14 px nach xG
  const chanceRow = (heim: boolean) =>
    shots.length > 0 && (
      <div className="relative h-3.5">
        {shots
          .filter((c) => c.heim === heim && c.ergebnis !== "tor" && !c.elfmeter)
          .map((c, i) => {
            const d = 6 + Math.min(1, (c.xg - 0.2) / 0.6) * 8;
            return (
              <span
                key={i}
                className={`absolute top-1/2 -translate-x-1/2 -translate-y-1/2 rounded-full border-[1.5px] ${
                  c.ergebnis === "pfosten" ? "bg-current" : ""
                }`}
                style={{ left: left(c.pos), width: d, height: d, color: heim ? "var(--home)" : "var(--away)" }}
                title={chanceText(c)}
              />
            );
          })}
      </div>
    );
  return (
    <div className="rounded-lg border border-border bg-surface p-3">
      <div className="flex items-center gap-2 text-xs">
        <span className="inline-block h-2 w-2 rounded-sm bg-home" />
        <TeamName name={home} short logoSize={14} link={false} />
      </div>
      <div className="relative mt-1 h-4">{markers(true)}</div>
      {chanceRow(true)}
      <div
        className="relative touch-pan-y"
        onPointerMove={(ev) => {
          if (!data.length) return;
          const r = ev.currentTarget.getBoundingClientRect();
          const m = ((ev.clientX - r.left) / r.width) * end + 0.5;
          let best = 0;
          data.forEach(([dm], i) => {
            if (Math.abs(dm - m) < Math.abs(data[best][0] - m)) best = i;
          });
          setHover(best);
        }}
        onPointerLeave={() => setHover(null)}
      >
        <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="block h-32 w-full sm:h-40" role="img" aria-label="Momentum über die Spielzeit">
          <defs>
            <linearGradient id="momentum-home" x1="0" x2="0" y1="0" y2={mid} gradientUnits="userSpaceOnUse">
              <stop offset="0" style={{ stopColor: "var(--home)", stopOpacity: 0.85 }} />
              <stop offset="1" style={{ stopColor: "var(--home)", stopOpacity: 0.15 }} />
            </linearGradient>
            <linearGradient id="momentum-away" x1="0" x2="0" y1={mid} y2={H} gradientUnits="userSpaceOnUse">
              <stop offset="0" style={{ stopColor: "var(--away)", stopOpacity: 0.15 }} />
              <stop offset="1" style={{ stopColor: "var(--away)", stopOpacity: 0.85 }} />
            </linearGradient>
            <clipPath id="momentum-top">
              <rect x={0} y={0} width={W} height={mid} />
            </clipPath>
            <clipPath id="momentum-bottom">
              <rect x={0} y={mid} width={W} height={mid} />
            </clipPath>
          </defs>
          <line x1={0} x2={W} y1={mid} y2={mid} className="stroke-border" strokeWidth={1} vectorEffect="non-scaling-stroke" />
          <line
            x1={(45 / end) * W}
            x2={(45 / end) * W}
            y1={0}
            y2={H}
            className="stroke-muted"
            strokeDasharray="4 4"
            strokeWidth={1}
            vectorEffect="non-scaling-stroke"
          />
          <g clipPath="url(#momentum-top)">
            <path d={area} fill="url(#momentum-home)" />
            <path d={line} fill="none" style={{ stroke: "var(--home)" }} strokeWidth={1.5} vectorEffect="non-scaling-stroke" />
          </g>
          <g clipPath="url(#momentum-bottom)">
            <path d={area} fill="url(#momentum-away)" />
            <path d={line} fill="none" style={{ stroke: "var(--away)" }} strokeWidth={1.5} vectorEffect="non-scaling-stroke" />
          </g>
        </svg>
        {hover != null && data[hover] && (
          <HoverLine
            m={data[hover][0]}
            v={data[hover][1]}
            left={left(data[hover][0])}
            home={home}
            away={away}
            chances={shots.filter((c) => chanceKey(c) === momentumKey(data[hover][0]))}
          />
        )}
      </div>
      {chanceRow(false)}
      <div className="relative mt-1 h-4">{markers(false)}</div>
      <div className="flex items-center gap-2 text-xs">
        <span className="inline-block h-2 w-2 rounded-sm bg-away" />
        <TeamName name={away} short logoSize={14} link={false} />
      </div>
      <div className="relative mt-1 h-4 text-[10px] text-muted tabular-nums">
        {[0, 15, 30, 45, 60, 75, 90].map((m) => (
          <span key={m} className={`absolute ${m ? "-translate-x-1/2" : ""}`} style={{ left: `${(m / end) * 100}%` }}>
            {m}′
          </span>
        ))}
      </div>
    </div>
  );
}

/** Senkrechte Linie an der überfahrenen Minute mit Beschriftung (Minute, drückendes Team und Wert). */
function HoverLine({
  m,
  v,
  left,
  home,
  away,
  chances,
}: {
  m: number;
  v: number;
  left: string;
  home: string;
  away: string;
  chances: MatchChance[];
}) {
  const who = v === 0 ? "ausgeglichen" : `${shortName(v > 0 ? home : away)} ${Math.abs(v)}`;
  const pct = parseFloat(left);
  return (
    <div className="pointer-events-none absolute inset-y-0" style={{ left }}>
      <div className="absolute inset-y-0 w-px bg-foreground/60" />
      <div
        className={`absolute top-0 whitespace-nowrap rounded border border-border bg-surface px-1.5 py-0.5 text-xs shadow-sm tabular-nums ${
          pct > 70 ? "right-1.5" : "left-1.5"
        }`}
      >
        <span className="font-medium">{minuteLabel(m)} Min.</span>{" "}
        <span className={v > 0 ? "text-home" : v < 0 ? "text-away" : "text-muted"}>{who}</span>
        {chances.map((c, i) => (
          <div key={i} className={c.heim ? "text-home" : "text-away"}>
            {c.elfmeter ? "Elfmeter" : c.ergebnis === "tor" ? "Tor" : "Chance"} {c.spieler} · {num(c.xg, 2)} xG
            {c.ergebnis !== "tor" ? ` · ${RESULT[c.ergebnis]}` : ""}
          </div>
        ))}
      </div>
    </div>
  );
}
