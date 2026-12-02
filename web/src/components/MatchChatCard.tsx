import Link from "next/link";
import type { MatchDetail } from "@/lib/api";
import { kickoff } from "@/lib/format";
import { shortName } from "@/lib/teams";
import { Card } from "./Card";
import { Momentum } from "./Momentum";
import { Pitch } from "./Pitch";
import { hasStats, StatBars } from "./StatBars";
import { TeamColors } from "./TeamColors";
import { TeamName } from "./TeamName";

export type MatchChatData = {
  wettbewerb: string;
  link: string;
  game: MatchDetail["game"];
  statistik: MatchDetail["statistik"];
  spielfeld: MatchDetail["spielfeld"];
  farben: MatchDetail["farben"];
};

/** Ein Spiel im Chat: Ergebnis, Momentum-Grafik, Spielstatistik und Aufstellung wie auf der Spielseite, kompakt.
 * Die Aufstellung ist eingeklappt, damit die Antwort kurz bleibt. */
export function MatchChatCard({ d }: { d: MatchChatData }) {
  const g = d.game;
  const page = d.spielfeld;
  const score = g.home_goals == null ? "–:–" : `${g.home_goals}:${g.away_goals}`;
  return (
    <TeamColors colors={d.farben}>
      <Card className="space-y-4">
        <div className="space-y-1">
          <p className="text-xs text-muted">
            {d.wettbewerb} · {kickoff(g.kickoff)}
            {g.finished ? "" : " · läuft"}
          </p>
          <div className="flex items-center justify-between gap-3">
            <TeamName name={g.home} />
            <span className="text-xl font-semibold tabular">{score}</span>
            <TeamName name={g.away} />
          </div>
        </div>

        {page?.momentum && (
          <div className="space-y-1.5">
            <h3 className="text-sm font-medium">Momentum</h3>
            <Momentum data={page.momentum} events={page.ereignisse} chances={page.chancen} home={g.home} away={g.away} />
            <p className="text-xs text-muted">
              Laut FotMob: Welle nach oben für {shortName(g.home)}, nach unten für {shortName(g.away)}.
            </p>
          </div>
        )}

        {d.statistik && hasStats(d.statistik) && (
          <div className="space-y-1.5">
            <h3 className="text-sm font-medium">Spielstatistik</h3>
            <StatBars s={d.statistik} />
          </div>
        )}

        {page?.aufstellung && (
          <details>
            <summary className="cursor-pointer text-sm font-medium">
              {page.art === "voraussichtlich" ? "Voraussichtliche Aufstellung" : "Aufstellung"}
              {page.aufstellung.home.formation && page.aufstellung.away.formation
                ? ` · ${page.aufstellung.home.formation} gegen ${page.aufstellung.away.formation}`
                : ""}
            </summary>
            <div className="mt-2">
              <Pitch home={page.aufstellung.home} away={page.aufstellung.away} homeName={g.home} awayName={g.away} />
            </div>
          </details>
        )}

        <Link href={d.link} className="text-xs text-muted underline">
          Spielseite öffnen
        </Link>
      </Card>
    </TeamColors>
  );
}
