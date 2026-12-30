import Link from "next/link";
import { Network } from "lucide-react";
import { Badge } from "@/components/ui/badge";

const LINKS = [
  { href: "/", label: "Configure" },
  { href: "/compare", label: "Compare" },
];

export function LabHeader({
  mockMode,
  engineOk,
}: {
  mockMode?: boolean;
  engineOk?: boolean;
}) {
  return (
    <header className="border-b bg-background/90 backdrop-blur">
      <div className="mx-auto flex w-full max-w-7xl flex-col gap-3 px-4 py-4 sm:flex-row sm:items-center sm:justify-between sm:px-6">
        <div className="flex flex-wrap items-center gap-2">
            <Link href="/" className="inline-flex items-center gap-2 font-heading text-lg font-semibold tracking-tight">
              <Network className="size-4 text-chart-1" aria-hidden />Swarm Study Lab
            </Link>
            {engineOk === false ? (
              <Badge variant="destructive">Engine offline</Badge>
            ) : mockMode ? (
              <Badge variant="secondary">Mock mode</Badge>
            ) : engineOk ? (
              <Badge>Live keys</Badge>
            ) : null}
        </div>
        <nav className="flex items-center gap-1" aria-label="Lab">
          {LINKS.map((link) => (
            <Link
              key={link.href}
              href={link.href}
              className="rounded-lg px-3 py-1.5 text-sm font-medium text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              {link.label}
            </Link>
          ))}
        </nav>
      </div>
    </header>
  );
}
