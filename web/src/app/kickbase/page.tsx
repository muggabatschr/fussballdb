import { Suspense } from "react";
import { ErrorBox } from "@/components/Card";
import { getKickbaseLineup, getKickbaseProjections, getKickbaseSquadPoints, getKickbaseStatus, load } from "@/lib/api";
import { KickbaseLogin } from "./KickbaseLogin";
import { KickbaseLineup } from "./KickbaseLineup";
import { KickbaseRefresh } from "./KickbaseRefresh";
import { KickbaseSquadPoints } from "./KickbaseSquadPoints";
import { KickbaseTable } from "./KickbaseTable";

async function Content({ searchParams }: { searchParams: PageProps<"/kickbase">["searchParams"] }) {
  const sp = await searchParams;
  const matchdays = Math.min(Math.max(Number(sp.spieltage) || 1, 1), 5);
  const res = await load(() => Promise.all([getKickbaseProjections(matchdays), getKickbaseLineup(), getKickbaseStatus(), getKickbaseSquadPoints()]));
  if (!res.ok) return <ErrorBox message={res.error} />;
  const [rows, lineup, status, squadPoints] = res.data;
  return (
    <div className="space-y-4">
      <KickbaseLogin initial={status} />
      {status.angemeldet && <KickbaseRefresh status={status} />}
      {status.angemeldet && <KickbaseLineup l={lineup} />}
      {status.angemeldet && <KickbaseSquadPoints d={squadPoints} />}
      <KickbaseTable rows={rows} matchdays={matchdays} swaps={status.angemeldet ? lineup.tausch ?? [] : []} />
    </div>
  );
}

export default function Page(props: PageProps<"/kickbase">) {
  return (
    <div className="space-y-4">
      <div>
        <h1 className="whitespace-nowrap text-xl font-semibold">Kickbase</h1>
        <p className="text-sm text-muted">
          Erwartete Einsätze, Tore, Vorlagen und Zu-null-Chancen je Spieler für die nächsten Spieltage, aus xG/xA,
          Startelf-Quote, Ausfällen und der Prognose für jedes Spiel.
        </p>
      </div>
      <Suspense fallback={<p className="text-muted">Berechne Projektion …</p>}>
        <Content searchParams={props.searchParams} />
      </Suspense>
    </div>
  );
}
