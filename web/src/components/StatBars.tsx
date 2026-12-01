import type { MatchStats } from "@/lib/api";
import { num } from "@/lib/format";

type Stats = { home: Partial<MatchStats>; away: Partial<MatchStats> };

const STAT_ROWS: [keyof MatchStats, string, number, boolean][] = [
  // Schlüssel, Beschriftung, Nachkommastellen, weniger = besser
  ["possession", "Ballbesitz %", 1, false],
  ["xg", "xG", 2, false],
  ["shots", "Schüsse", 0, false],
  ["shots_on_target", "aufs Tor", 0, false],
  ["big_chances", "Großchancen", 0, false],
  ["corners", "Ecken", 0, false],
  ["ppda", "PPDA", 1, true],
  ["fouls", "Fouls", 0, true],
  ["yellow_cards", "Gelb", 0, true],
  ["red_cards", "Rot", 0, true],
  ["xpts", "xPts", 2, false],
  ["duels_won_pct", "Zweikämpfe gewonnen %", 1, false],
  ["passes", "Pässe", 0, false],
  ["pass_pct", "Passquote %", 1, false],
  ["distance_km", "Laufleistung km", 1, false],
  ["sprints", "Sprints", 0, false],
];

const rowsOf = (s: Stats) => STAT_ROWS.filter(([k]) => s.home[k] != null && s.away[k] != null);

/** vor 2000/01 gibt es nur Tore, ohne xG keine PPDA: nur Zeilen mit Werten. */
export const hasStats = (s: Stats) => rowsOf(s).length > 0;

/** Spielstatistik als Balken Heim gegen Gast, der bessere Wert fett (Spielseite und Chat). */
export function StatBars({ s }: { s: Stats }) {
  return (
    <ul className="space-y-2 text-sm tabular">
      {rowsOf(s).map(([k, label, digits, lessIsBetter]) => {
        const h = Number(s.home[k]);
        const a = Number(s.away[k]);
        const total = h + a || 1;
        const better = h === a ? null : (h > a) !== lessIsBetter ? "home" : "away";
        return (
          <li key={k}>
            <div className="flex justify-between text-xs">
              <span className={better === "home" ? "font-semibold" : "text-muted"}>{num(h, digits)}</span>
              <span className="text-muted">{label}</span>
              <span className={better === "away" ? "font-semibold" : "text-muted"}>{num(a, digits)}</span>
            </div>
            <div className="mt-0.5 flex h-1.5 gap-0.5 overflow-hidden rounded-full">
              <div className="bg-home" style={{ width: `${(100 * h) / total}%` }} />
              <div className="bg-away" style={{ width: `${(100 * a) / total}%` }} />
            </div>
          </li>
        );
      })}
    </ul>
  );
}
