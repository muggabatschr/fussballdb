"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense } from "react";

// match: weitere Pfade, die zum Bereich gehören (Unterseiten, die man von dort aus öffnet)
const nav = [
  { href: "/", label: "Spieltag", match: ["/spieltag", "/spiel", "/2bl", "/pokal", "/brasilien", "/tipps", "/tipprunden"] },
  { href: "/tabelle", label: "Tabelle", match: [] },
  { href: "/cl", label: "CL", match: [] },
  { href: "/chat", label: "Chat", match: [] },
  { href: "/kickbase", label: "Kickbase", match: [] },
];

const under = (path: string, base: string) => path === base || path.startsWith(`${base}/`);

/** Hauptnavigation; der aktive Bereich ist hervorgehoben (Schrift in Vordergrundfarbe, Linie darunter). Der Pfad
 * ist Laufzeitwissen: bis er da ist, steht die Navigation ohne Hervorhebung da (Suspense-Fallback). */
export function MainNav() {
  return (
    <Suspense fallback={<Links path={null} />}>
      <Current />
    </Suspense>
  );
}

function Current() {
  return <Links path={usePathname() ?? "/"} />;
}

function Links({ path }: { path: string | null }) {
  return (
    <nav className="flex shrink-0 gap-4 text-sm text-muted">
      {nav.map((n) => {
        const active = path == null ? false : n.href === "/" ? path === "/" || n.match.some((m) => under(path, m)) : under(path, n.href);
        return (
          <Link
            key={n.href}
            href={n.href}
            aria-current={active ? "page" : undefined}
            className={`-mb-px border-b-2 pb-0.5 hover:text-foreground ${
              active ? "border-foreground font-medium text-foreground" : "border-transparent"
            }`}
          >
            {n.label}
          </Link>
        );
      })}
    </nav>
  );
}
