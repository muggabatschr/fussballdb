"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import type { KickbaseStatus } from "@/lib/api";

const time = (iso: string) =>
  new Date(iso).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit", timeZone: "Europe/Berlin" });

/** Markt, Kader und Budget per Klick neu von Kickbase holen. Kickbase hat Abruflimits: die API lässt das
 * höchstens alle 2 Minuten zu (letzter Abruf steht in der Datenbank), bis dahin ist der Knopf gesperrt und
 * zählt herunter. */
export function KickbaseRefresh({ status }: { status: KickbaseStatus }) {
  const router = useRouter();
  const [next, setNext] = useState(status.naechster_abruf ?? null);
  const [stand, setStand] = useState(status.markt_stand ?? null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (!next) return;
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [next]);

  const wait = next ? Math.max(0, Math.ceil((Date.parse(next) - now) / 1000)) : 0;

  async function refresh() {
    setBusy(true);
    setError(null);
    try {
      const res = await fetch("/api/kickbase/aktualisieren", { method: "POST" });
      const body = await res.json().catch(() => ({}));
      if (body.naechster_abruf !== undefined) setNext(body.naechster_abruf);
      if (body.markt_stand) setStand(body.markt_stand);
      if (res.ok) router.refresh();
      else if (res.status !== 429) setError(body.detail ?? "Abruf fehlgeschlagen.");
    } catch {
      setError("Abruf fehlgeschlagen.");
    } finally {
      setBusy(false);
      setNow(Date.now());
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
      <button
        type="button"
        onClick={refresh}
        disabled={busy || wait > 0}
        className="rounded-lg border border-border bg-surface px-3 py-1.5 text-sm text-foreground disabled:opacity-50"
        title="Markt, Kader und Budget jetzt neu von Kickbase holen (höchstens alle 2 Minuten)"
      >
        {busy ? "Lade …" : "Aktualisieren"}
      </button>
      <span suppressHydrationWarning>
        {stand ? `Markt, Kader und Budget von ${time(stand)} Uhr` : "Noch nicht abgerufen"}
        {wait > 0 && ` · wieder möglich in ${wait >= 60 ? `${Math.floor(wait / 60)}:${String(wait % 60).padStart(2, "0")} Min.` : `${wait} Sek.`}`}
      </span>
      {error && <span className="text-away">{error}</span>}
    </div>
  );
}
