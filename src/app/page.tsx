import { Suspense } from "react";
import { EngineStatus } from "@/components/engine-status";
import { EngineStatusSkeleton } from "@/components/engine-status-skeleton";
import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";

const EXPERIMENTS = [
  {
    name: "Naming game",
    detail: "Agents invent names for a thing and a shared convention can emerge.",
  },
  {
    name: "Majority / consensus",
    detail: "Binary opinions, optional committed minority, tipping points.",
  },
  {
    name: "Public goods",
    detail: "Same search task under individual reward versus shared reward.",
  },
  {
    name: "Competing incentives",
    detail: "Different payoffs for the agreed outcome, neighbor-only or global talk.",
  },
];

export default function LabPage() {
  return (
    <div className="flex flex-1 flex-col">
      <header className="border-b">
        <div className="mx-auto flex w-full max-w-5xl flex-col gap-3 px-4 py-6 sm:flex-row sm:items-end sm:justify-between sm:px-6">
          <div className="flex flex-col gap-2">
            <p className="text-xs font-medium tracking-[0.18em] text-muted-foreground uppercase">
              Agent Swarm Study Lab
            </p>
            <h1 className="font-heading text-2xl font-medium tracking-tight sm:text-3xl">
              Watch how swarms talk, bargain, and settle
            </h1>
            <p className="max-w-2xl text-sm leading-6 text-muted-foreground sm:text-base">
              A lab for communication, incentives, and emergence from 3 to 100
              agents. The engine can start the four starter experiments in mock
              mode. Configure, watch, replay, and compare controls come next.
            </p>
          </div>
          <Badge variant="outline">Experiments</Badge>
        </div>
      </header>

      <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col gap-8 px-4 py-8 sm:px-6">
        <section className="flex flex-col gap-4">
          <div>
            <h2 className="font-heading text-lg font-medium">Engine status</h2>
            <p className="text-sm text-muted-foreground">
              Mock mode works with no keys. Live OpenAI and Mistral calls need
              keys on the FastAPI process.
            </p>
          </div>
          <Suspense fallback={<EngineStatusSkeleton />}>
            <EngineStatus />
          </Suspense>
        </section>

        <Separator />

        <section className="flex flex-col gap-4">
          <div>
            <h2 className="font-heading text-lg font-medium">Starter experiments</h2>
            <p className="text-sm text-muted-foreground">
              These four studies run on the engine now. The exploration controls
              for configure, watch, replay, and compare will land here.
            </p>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            {EXPERIMENTS.map((experiment) => (
              <Card key={experiment.name}>
                <CardHeader>
                  <CardTitle>{experiment.name}</CardTitle>
                  <CardDescription>{experiment.detail}</CardDescription>
                </CardHeader>
                <CardContent className="text-muted-foreground">
                  Runnable through the engine API. Scale presets: 3, 8, 20, 50,
                  and 100 agents.
                </CardContent>
              </Card>
            ))}
          </div>
        </section>
      </main>
    </div>
  );
}
