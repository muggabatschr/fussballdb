import type { PlayerForm, PlayerFormRow } from "@/lib/api";
import { num } from "@/lib/format";
import { shortName } from "@/lib/teams";
import { TeamName } from "./TeamName";

/** FotMob-Note farbig: ab 7,5 stark, unter 6,5 schwach. */
function Note({ v, big = false }: { v: number | null; big?: boolean }) {
  if (v == null) return <span className="inline-block w-7 text-center text-muted">–</span>;
  const cls = v >= 7.5 ? "bg-home text-white dark:text-black" : v < 6.5 ? "bg-away text-white dark:text-black" : "border border-border";
  return (
    <span className={`inline-block rounded px-1 text-center tabular ${big ? "w-10 font-semibold" : "w-7 text-[11px]"} ${cls}`}>
      {num(v, 1)}
    </span>
  );
}

function Rows({ rows, kb, xg }: { rows: PlayerFormRow[]; kb: boolean; xg: boolean }) {
  return rows.map((p) => (
    <tr key={p.name} className="border-b border-border last:border-0">
      <td className="px-3 py-1.5">
        <span className="mr-1.5 inline-block w-7 text-xs text-muted">{p.position ?? ""}</span>
        {p.name}
      </td>
      <td className="px-2 py-1.5 text-center">
        <Note v={p.note} big />
      </td>
      <td className="px-2 py-1.5">
        <span className="flex gap-0.5">
          {p.noten.map((n, i) => (
            <Note key={i} v={n} />
          ))}
        </span>
      </td>
      <td className="px-2 py-1.5 text-right" title={`${p.startelf}× Startelf`}>
        {p.einsaetze}
      </td>
      <td className="px-2 py-1.5 text-right">{p.minuten}</td>
      <td className="px-2 py-1.5 text-right">{p.tore || ""}</td>
      <td className="px-2 py-1.5 text-right">{p.vorlagen || ""}</td>
      {kb && <td className="px-2 py-1.5 text-right">{p.kb_punkte ?? "–"}</td>}
      {xg && <td className="px-3 py-1.5 text-right">{p.xg == null ? "–" : `${num(p.xg, 1)} / ${num(p.xa ?? 0, 1)}`}</td>}
    </tr>
  ));
}

/** Formstärkste Spieler eines Teams (Chat-Werkzeug get_player_form): Note im Schnitt und je Spiel, älteste links. */
export function PlayerFormTable({ f }: { f: PlayerForm }) {
  const main = f.spieler.filter((p) => !p.wenig_einsaetze);
  const rest = f.spieler.filter((p) => p.wenig_einsaetze);
  const kb = f.spieler.some((p) => p.kb_punkte != null);
  const xg = f.spieler.some((p) => p.xg != null);
  const head = (
    <thead className="text-left text-xs text-muted">
      <tr className="border-b border-border">
        <th className="px-3 py-2">Spieler</th>
        <th className="px-2 py-2 text-center">Note</th>
        <th className="px-2 py-2" title={f.spiele.map((g) => `${g.heim ? "" : "bei "}${g.gegner} ${g.ergebnis}`).join(" · ")}>
          je Spiel
        </th>
        <th className="px-2 py-2 text-right">Sp.</th>
        <th className="px-2 py-2 text-right">Min.</th>
        <th className="px-2 py-2 text-right">T</th>
        <th className="px-2 py-2 text-right">V</th>
        {kb && <th className="px-2 py-2 text-right" title="Kickbase-Punkte je Bundesliga-Einsatz">KB</th>}
        {xg && <th className="px-3 py-2 text-right">xG / xA</th>}
      </tr>
    </thead>
  );
  return (
    <div className="space-y-2">
      <p className="flex items-center gap-2 text-xs text-muted">
        <TeamName name={f.team} /> Form der Spieler
      </p>
      <p className="text-xs text-muted">
        Spiele (älteste zuerst):{" "}
        {f.spiele.map((g) => `${g.heim ? "" : "bei "}${shortName(g.gegner)} ${g.ergebnis}`).join(" · ")}
      </p>
      <div className="overflow-x-auto rounded-lg border border-border bg-surface">
        <table className="w-full text-sm tabular [&_td]:whitespace-nowrap">
          {head}
          <tbody>
            <Rows rows={main} kb={kb} xg={xg} />
          </tbody>
        </table>
      </div>
      {rest.length > 0 && (
        <details className="text-xs text-muted">
          <summary className="cursor-pointer">Seltener eingesetzt ({rest.length})</summary>
          <div className="mt-2 overflow-x-auto rounded-lg border border-border bg-surface text-foreground">
            <table className="w-full text-sm tabular [&_td]:whitespace-nowrap">
              {head}
              <tbody>
                <Rows rows={rest} kb={kb} xg={xg} />
              </tbody>
            </table>
          </div>
        </details>
      )}
      <p className="text-xs text-muted">{f.hinweis}</p>
    </div>
  );
}
