import { Card } from "@/components/Card";
import { TeamLogo } from "@/components/TeamLogo";
import type { KickbaseSquadGame, KickbaseSquadPoints as Data } from "@/lib/api";
import { num } from "@/lib/format";
import { shortName } from "@/lib/teams";

/** Punkte eines Spieltags farbig: ab 150 stark, unter 50 schwach, ohne Einsatz grau. */
function Cell({ g }: { g?: KickbaseSquadGame }) {
  if (!g) return <span className="text-muted">·</span>;
  if (!g.minuten) return <span className="text-muted" title="ohne Einsatz">{g.punkte || "–"}</span>;
  const cls = g.punkte >= 150 ? "bg-home text-white dark:text-black" : g.punkte < 50 ? "text-away" : "";
  const title = `${g.heim === false ? "bei " : ""}${g.gegner ?? ""} · ${g.minuten} Min.`;
  return (
    <span className={`inline-block min-w-9 rounded px-1 ${cls}`} title={title}>
      {g.punkte}
    </span>
  );
}

/** Saisonpunkte des eigenen Kaders: je Spieler gesamt, im Schnitt und je Spieltag, darunter die Kadersumme. */
export function KickbaseSquadPoints({ d }: { d: Data }) {
  if (!d.spieler.length) return null;
  const days = d.spieltage;
  return (
    <Card className="space-y-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h2 className="whitespace-nowrap text-sm font-medium">Punkte meiner Spieler {d.saison ? `(${d.saison})` : ""}</h2>
        <p className="text-xs text-muted tabular">
          {num(d.summe.punkte, 0)} Punkte gesamt · Ø {num(d.summe.schnitt_je_spieler, 0)} je Spieler
        </p>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm tabular [&_td]:whitespace-nowrap [&_th]:whitespace-nowrap">
          <thead className="text-xs text-muted">
            <tr className="border-b border-border">
              <th className="py-2 pr-2 text-left">Spieler</th>
              <th className="px-2 py-2 text-right" title="Einsätze mit Spielminuten">Sp.</th>
              <th className="px-2 py-2 text-right">Punkte</th>
              <th className="px-2 py-2 text-right" title="Punkte je Einsatz">Ø</th>
              <th className="px-2 py-2 text-right" title="Schnitt der letzten fünf Einsätze">Ø 5</th>
              {days.map((m) => (
                <th key={m} className="px-1 py-2 text-right font-normal" title={`${m}. Spieltag`}>
                  {m}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {d.spieler.map((p) => (
              <tr key={p.kb_id} className="border-b border-border">
                <td className="py-1.5 pr-2">
                  <span className="inline-flex items-center gap-1.5">
                    <span className="w-7 text-xs text-muted">{p.position}</span>
                    {p.team_name && <TeamLogo name={p.team_name} size={14} />}
                    <span title={p.team_name ? shortName(p.team_name) : undefined}>{p.name}</span>
                    {!p.aufgestellt && <span className="text-xs text-muted">Bank</span>}
                  </span>
                </td>
                <td className="px-2 py-1.5 text-right">{p.einsaetze}</td>
                <td className="px-2 py-1.5 text-right font-semibold">{num(p.punkte, 0)}</td>
                <td className="px-2 py-1.5 text-right">{num(p.schnitt, 0)}</td>
                <td className="px-2 py-1.5 text-right">{num(p.schnitt_letzte5, 0)}</td>
                {days.map((m) => (
                  <td key={m} className="px-1 py-1.5 text-right">
                    <Cell g={p.spiele[String(m)]} />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
          <tfoot className="text-xs text-muted">
            <tr>
              <td className="py-2 pr-2">Kader gesamt</td>
              <td />
              <td className="px-2 py-2 text-right font-semibold text-foreground">{num(d.summe.punkte, 0)}</td>
              <td colSpan={2} />
              {days.map((m) => (
                <td key={m} className="px-1 py-2 text-right">
                  {num(d.summe.je_spieltag[String(m)] ?? null, 0)}
                </td>
              ))}
            </tr>
          </tfoot>
        </table>
      </div>
      <p className="text-xs text-muted">{d.hinweis} Je Spieltag: ab 150 Punkten hervorgehoben, unter 50 rot.</p>
    </Card>
  );
}
