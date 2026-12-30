"use client";

import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { estimateRun, startRun } from "@/lib/lab-api";
import { formatUsd, PROVIDER_LABELS } from "@/lib/lab-format";
import type {
  EstimateResponse,
  ExperimentCatalog,
  ExperimentId,
  IncentiveKind,
  LabStatus,
  ProviderName,
  LabPurpose,
  PromptCondition,
  StartRunPayload,
  SchedulingMode,
  SpeakPolicy,
  TopologyName,
} from "@/lib/lab-types";
import { INCENTIVES, SCALE_PRESETS, TOPOLOGIES } from "@/lib/lab-types";
import { ErrorState } from "@/components/lab/states";

type ContextDraft = { id: string; title: string; content: string; audience: string };

type FormState = {
  experiment: ExperimentId;
  preset: number;
  topology: TopologyName;
  incentive: IncentiveKind;
  provider: ProviderName;
  model: string;
  seed: number;
  rounds: number;
  scheduling: SchedulingMode;
  speakPolicy: SpeakPolicy;
  concurrency: number;
  committedFraction: number;
  nAgents: number;
  promptCondition: PromptCondition;
  purpose: LabPurpose;
  modelMix: string;
  mentorEnabled: boolean;
  leadId: string;
  incentiveAgent: string;
  secondaryIncentive: string;
  agentGoalId: string;
  agentGoal: string;
  agentBehaviorId: string;
  agentBehavior: string;
  toolGrants: Record<string, string[]>;
  skillGrants: Record<string, string[]>;
  documents: ContextDraft[];
};

function agentInTeam(id: string, count: number) {
  return /^a\d{3}$/.test(id) && Number(id.slice(1)) < count;
}

function documentAudience(value: string) {
  return value.split(/[\s,]+/).filter(Boolean);
}

function grantsInTeam(grants: Record<string, string[]>, count: number, allowWait = true, allowContext = true) {
  const entries = Object.entries(grants)
    .filter(([id]) => agentInTeam(id, count))
    .map(([id, names]) => [id, names.filter((name) =>
      (allowWait || name !== "work_wait") && (allowContext || name !== "context_read")
    )]);
  return entries.length ? Object.fromEntries(entries) : undefined;
}

function defaultModel(catalog: ExperimentCatalog, experiment: ExperimentId, provider: ProviderName) {
  return (experiment === "capstone_roundup" && catalog.strict_capstone_models?.[provider])
    || catalog.cheap_models[provider];
}

function defaultsFor(
  catalog: ExperimentCatalog,
  experiment: ExperimentId,
  preset: number,
  provider: ProviderName,
): FormState {
  const spec = catalog.experiments.find((item) => item.id === experiment);
  const presetRow =
    spec?.presets.find((item) => item.n_agents === preset) ?? spec?.presets[1];
  return {
    experiment,
    preset,
    topology: (presetRow?.topology ?? spec?.defaults.topology ?? "ring") as TopologyName,
    incentive: (presetRow?.incentive ??
      spec?.defaults.incentive ??
      "shared") as IncentiveKind,
    provider,
    model: defaultModel(catalog, experiment, provider),
    seed: 7,
    rounds: presetRow?.rounds ?? (spec?.defaults.prompt_condition ? 8 : 6),
    scheduling: "rounds",
    speakPolicy: "all",
    concurrency: 8,
    committedFraction: presetRow?.committed_fraction ?? 0,
    nAgents: spec?.runner === "teamwork" ? (spec.default_n_agents ?? 10) : preset,
    promptCondition: spec?.defaults.prompt_condition ?? "implicit",
    purpose: "experiment",
    modelMix: experiment === "capstone_roundup" ? "luna_sol" : "",
    mentorEnabled: true,
    leadId: "",
    incentiveAgent: "",
    secondaryIncentive: "",
    agentGoalId: "",
    agentGoal: "",
    agentBehaviorId: "",
    agentBehavior: "",
    toolGrants: {},
    skillGrants: {},
    documents: [],
  };
}

export function ConfigForm({
  catalog,
  status,
}: {
  catalog: ExperimentCatalog;
  status: LabStatus;
}) {
  const router = useRouter();
  const initialProvider = status.mock_mode ? "mock" : status.default_provider;
  const [form, setForm] = useState<FormState>(() =>
    defaultsFor(catalog, "naming_game", 8, initialProvider),
  );
  const [estimate, setEstimate] = useState<EstimateResponse | null>(null);
  const [estimateError, setEstimateError] = useState<string | null>(null);
  const [estimating, setEstimating] = useState(false);
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [capabilityAgent, setCapabilityAgent] = useState("a000");
  const nextDocumentId = useRef(1);

  const spec = catalog.experiments.find((item) => item.id === form.experiment);
  const providerStatus = status.providers.find((item) => item.name === form.provider);

  const teamwork = spec?.runner === "teamwork";
  const populationMax = catalog.teamwork_population_max ?? 100;
  const hasDocuments = teamwork && form.documents.length > 0;
  const tools = (spec?.tools ?? []).filter((tool) => tool.name !== "work_wait" || form.scheduling === "independent");
  if (hasDocuments && form.documents.some((doc) => !doc.audience.trim() || documentAudience(doc.audience).includes(capabilityAgent))) {
    tools.push({ name: "context_read", description: "Read assigned run documents", default_enabled: true, version: "1" });
  }
  const skills = spec?.skills ?? [];
  const documentError = hasDocuments && (form.documents.some((doc) => !doc.title.trim() || !doc.content.trim())
    ? "Give each run document a title and text."
    : form.documents.some((doc) => documentAudience(doc.audience).some((id) => !agentInTeam(id, form.nAgents)))
      ? "Use agent IDs from this run, or leave the audience blank to share with everyone."
      : null);
  const knownAgent = agentInTeam(capabilityAgent, form.nAgents);
  const strictCapstone = form.experiment === "capstone_roundup" && form.provider !== "mock";
  const payload: StartRunPayload = useMemo(
    () => ({
      experiment: form.experiment,
      preset: teamwork ? undefined : form.preset,
      n_agents: teamwork ? form.nAgents : form.preset,
      topology: form.topology,
      incentive: form.incentive,
      provider: form.provider,
      model: form.model || null,
      seed: form.seed,
      rounds: form.rounds,
      scheduling: teamwork ? form.scheduling : "rounds",
      speak_policy: teamwork ? form.speakPolicy : undefined,
      concurrency: Math.min(form.concurrency, teamwork ? form.nAgents : form.preset),
      committed_fraction:
        form.experiment === "majority" ? form.committedFraction : undefined,
      prompt_condition: teamwork ? form.promptCondition : undefined,
      purpose: form.purpose,
      model_mix:
        teamwork && !strictCapstone && form.nAgents === 10 && form.modelMix ? form.modelMix : undefined,
      mentor_enabled: teamwork ? form.mentorEnabled : undefined,
      lead_id: teamwork && form.leadId ? form.leadId : undefined,
      secondary_incentives:
        teamwork && form.incentiveAgent && form.secondaryIncentive
          ? { [form.incentiveAgent]: form.secondaryIncentive }
          : undefined,
      agent_goals:
        teamwork && form.agentGoalId && form.agentGoal
          ? { [form.agentGoalId]: form.agentGoal }
          : undefined,
      agent_behavior:
        teamwork && form.agentBehaviorId && form.agentBehavior
          ? { [form.agentBehaviorId]: form.agentBehavior }
          : undefined,
      tool_permissions: teamwork ? grantsInTeam(form.toolGrants, form.nAgents, form.scheduling === "independent", hasDocuments) : undefined,
      agent_skills: teamwork ? grantsInTeam(form.skillGrants, form.nAgents) : undefined,
      context_documents: hasDocuments ? form.documents.map(({id, title, content, audience: recipients}) => ({
        id, title: title.trim(), content, agents: recipients.trim() ? documentAudience(recipients) : undefined,
      })) : undefined,
    }),
    [form, teamwork, strictCapstone, hasDocuments],
  );

  useEffect(() => {
    if (documentError) return;
    let cancelled = false;
    const handle = window.setTimeout(async () => {
      setEstimating(true);
      setEstimateError(null);
      try {
        const next = await estimateRun({
          ...payload,
          context_documents: payload.context_documents?.map((doc) => ({ ...doc, content: "Run document" })),
        });
        if (!cancelled) {
          setEstimate(next);
        }
      } catch (err) {
        if (!cancelled) {
          setEstimate(null);
          setEstimateError(
            err instanceof Error ? err.message : "Could not estimate cost.",
          );
        }
      } finally {
        if (!cancelled) {
          setEstimating(false);
        }
      }
    }, 200);
    return () => {
      cancelled = true;
      window.clearTimeout(handle);
    };
  }, [payload, documentError]);

  function applyExperiment(experiment: ExperimentId) {
    setCapabilityAgent("a000");
    setForm((current) => ({
      ...defaultsFor(catalog, experiment, current.preset, current.provider),
      seed: current.seed,
    }));
  }

  function setCapabilityGrant(kind: "toolGrants" | "skillGrants", names?: string[]) {
    if (!knownAgent) return;
    setForm((current) => {
      const grants = { ...current[kind] };
      if (names === undefined) delete grants[capabilityAgent];
      else grants[capabilityAgent] = names;
      return { ...current, [kind]: grants };
    });
  }

  function applyPreset(preset: number) {
    const next = defaultsFor(catalog, form.experiment, preset, form.provider);
    setForm((current) => ({
      ...current,
      preset,
      nAgents: preset,
      rounds: next.rounds,
    }));
  }

  async function launch() {
    setStarting(true);
    setStartError(null);
    try {
      const run = await startRun(payload);
      router.push(`/runs/${run.id}`);
    } catch (err) {
      setStartError(err instanceof Error ? err.message : "Could not start the run.");
      setConfirmOpen(false);
    } finally {
      setStarting(false);
    }
  }

  function handleStart() {
    if (form.provider !== "mock") {
      setConfirmOpen(true);
      return;
    }
    void launch();
  }

  function updateDocument(id: string, change: Partial<ContextDraft>) {
    setForm((current) => ({
      ...current, documents: current.documents.map((doc) => doc.id === id ? { ...doc, ...change } : doc),
    }));
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1.4fr)_minmax(18rem,0.8fr)]">
      <Card>
        <CardHeader>
          <CardTitle>Configure a run</CardTitle>
          <CardDescription>
            Pick a study, population, and communication rules. Mock mode needs no
            keys.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-5">
          <div className="grid gap-2 sm:grid-cols-2">
            {catalog.experiments.map((experiment) => (
              <button
                key={experiment.id}
                type="button"
                onClick={() => applyExperiment(experiment.id)}
                className={`rounded-xl border p-3 text-left ${
                  form.experiment === experiment.id
                    ? "border-foreground bg-muted"
                    : "hover:bg-muted/60"
                }`}
              >
                <div className="font-medium">{experiment.name}</div>
                <p className="mt-1 text-xs leading-5 text-muted-foreground">
                  {experiment.summary}
                </p>
              </button>
            ))}
          </div>

          <div className="flex flex-col gap-2">
            <Label>Population</Label>
            <div className="flex flex-wrap gap-2">
              {(teamwork ? [1, 2, 3, 8, 10, 20, 50, 100, 250, 500, 1000].filter((size) => size <= populationMax) : SCALE_PRESETS).map((preset) => (
                <Button
                  key={preset}
                  type="button"
                  variant={(teamwork ? form.nAgents : form.preset) === preset ? "default" : "outline"}
                  onClick={() => applyPreset(preset)}
                >
                  {preset.toLocaleString()}
                </Button>
              ))}
            </div>
            {teamwork ? (
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Agent count">
                  <Input
                    type="number"
                    min={1}
                    max={populationMax}
                    step={1}
                    aria-label="Agent count"
                    value={form.nAgents}
                    onChange={(event) => {
                      const value = Math.min(populationMax, Math.max(1, Math.trunc(Number(event.target.value)) || 1));
                      setForm((current) => ({ ...current, nAgents: value }));
                    }}
                  />
                </Field>
                <Field label="Participation">
                  <select
                    aria-label="Participation"
                    className="h-9 w-full rounded-md border bg-background px-2 text-sm"
                    value={form.speakPolicy}
                    onChange={(event) => {
                      const speakPolicy = event.target.value as SpeakPolicy;
                      setForm((current) => ({ ...current, speakPolicy }));
                    }}
                  >
                    <option value="all">All agents each step</option>
                    <option value="round_robin">One agent per step</option>
                    <option value="random_subset">Rotating subset</option>
                  </select>
                </Field>
              </div>
            ) : null}
            {!teamwork && form.preset >= 50 ? (
              <p className="text-xs text-muted-foreground">
                N=50 and N=100 default to short messages, cheap models, and a
                budget.
              </p>
            ) : null}
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Model provider">
              <Select
                value={form.provider}
                onValueChange={(value) => {
                  if (!value) return;
                  const provider = value as ProviderName;
                  setForm((current) => ({
                    ...current,
                    provider,
                    model: defaultModel(catalog, current.experiment, provider),
                  }));
                }}
              >
                <SelectTrigger className="w-full">
                  <SelectValue>
                    {(value: ProviderName | null) =>
                      value ? PROVIDER_LABELS[value] : "Choose a provider"
                    }
                  </SelectValue>
                </SelectTrigger>
                <SelectContent>
                  {status.providers.map((provider) => (
                    <SelectItem key={provider.name} value={provider.name}>
                      {PROVIDER_LABELS[provider.name]}
                      {provider.available ? "" : " · unavailable"}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
            <Field label="Model">
              <Input
                value={form.model}
                onChange={(event) =>
                  setForm((current) => ({ ...current, model: event.target.value }))
                }
              />
              {strictCapstone ? (
                <p className="text-xs text-muted-foreground">
                  Live capstone is limited to 1,000,000 tokens and requires a verified model snapshot. Luna/Sol mixes are unavailable.
                </p>
              ) : null}
            </Field>
            <Field label="Topology">
              <Select
                value={form.topology}
                onValueChange={(value) => {
                  if (!value) return;
                  setForm((current) => ({
                    ...current,
                    topology: value as TopologyName,
                  }));
                }}
              >
                <SelectTrigger className="w-full">
                  <SelectValue>
                    {(value: TopologyName | null) =>
                      TOPOLOGIES.find((item) => item.value === value)?.label ??
                      "Choose a topology"
                    }
                  </SelectValue>
                </SelectTrigger>
                <SelectContent>
                  {TOPOLOGIES.map((topology) => (
                    <SelectItem key={topology.value} value={topology.value}>
                      {topology.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
            <Field label="Incentive">
              <Select
                value={form.incentive}
                onValueChange={(value) => {
                  if (!value) return;
                  setForm((current) => ({
                    ...current,
                    incentive: value as IncentiveKind,
                  }));
                }}
              >
                <SelectTrigger className="w-full">
                  <SelectValue>
                    {(value: IncentiveKind | null) =>
                      INCENTIVES.find((item) => item.value === value)?.label ??
                      "Choose an incentive"
                    }
                  </SelectValue>
                </SelectTrigger>
                <SelectContent>
                  {INCENTIVES.map((incentive) => (
                    <SelectItem key={incentive.value} value={incentive.value}>
                      {incentive.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </Field>
            <Field label="Seed">
              <Input
                type="number"
                value={form.seed}
                onChange={(event) =>
                  setForm((current) => ({
                    ...current,
                    seed: Number(event.target.value) || 0,
                  }))
                }
              />
            </Field>
            <Field label="Rounds">
              <Input
                type="number"
                min={1}
                max={200}
                value={form.rounds}
                onChange={(event) =>
                  setForm((current) => ({
                    ...current,
                    rounds: Math.max(1, Number(event.target.value) || 1),
                  }))
                }
              />
            </Field>
          </div>

          {teamwork && tools.length ? (
            <details className="space-y-3 rounded-xl border p-3">
              <summary className="cursor-pointer text-sm font-medium">Agent capabilities</summary>
              <Field label="Agent ID">
                <Input aria-label="Agent capability ID" value={capabilityAgent}
                  onChange={(event) => setCapabilityAgent(event.target.value.trim())} />
              </Field>
              {knownAgent ? (
                <div className="grid gap-4 sm:grid-cols-2">
                  <CapabilityChecklist
                    label="Tools"
                    items={tools.map((tool) => ({ ...tool, label: tool.default_enabled ? tool.name : `${tool.name} (opt-in)` }))}
                    enabled={form.toolGrants[capabilityAgent] ?? tools.filter((tool) => tool.default_enabled).map((tool) => tool.name)}
                    onChange={(names) => setCapabilityGrant("toolGrants", names)}
                  />
                  <CapabilityChecklist
                    label="Skills"
                    items={skills.map((skill) => ({ ...skill, label: `${skill.name} · v${skill.version}` }))}
                    enabled={form.skillGrants[capabilityAgent] ?? skills.map((skill) => skill.name)}
                    onChange={(names) => setCapabilityGrant("skillGrants", names)}
                  />
                </div>
              ) : <p className="text-xs text-muted-foreground">Enter an ID in this population, such as a000.</p>}
            </details>
          ) : null}

          {teamwork ? (
            <Field label="Prompt condition">
              <Select
                value={form.promptCondition}
                onValueChange={(value) => {
                  if (!value) return;
                  setForm((current) => ({
                    ...current,
                    promptCondition: value as PromptCondition,
                  }));
                }}
              >
                <SelectTrigger className="w-full">
                  <SelectValue>
                    {(value: PromptCondition | null) =>
                      value === "explicit"
                        ? "Explicit: coordinate and deliver a deck"
                        : "Implicit: hint at coordination"
                    }
                  </SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="implicit">Implicit: hint at coordination</SelectItem>
                  <SelectItem value="explicit">Explicit: coordinate and deliver a deck</SelectItem>
                </SelectContent>
              </Select>
              <p className="text-xs text-muted-foreground">
                Neither condition assigns who researches, writes, edits, or builds slides.
              </p>
            </Field>
          ) : null}

          {teamwork ? (
            <>
              {!strictCapstone ? <Field label="Model mix">
                <Select
                  value={form.modelMix}
                  onValueChange={(value) => {
                    if (!value) return;
                    setForm((current) => ({ ...current, modelMix: value }));
                  }}
                >
                  <SelectTrigger className="w-full">
                    <SelectValue>
                      {(value: string | null) =>
                        value === "luna_sol_mistral"
                          ? "7 Luna, 2 Sol, 1 Mistral"
                          : "8 Luna and 2 Sol"
                      }
                    </SelectValue>
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="luna_sol">8 Luna and 2 Sol</SelectItem>
                    <SelectItem value="luna_sol_mistral">7 Luna, 2 Sol, 1 Mistral</SelectItem>
                  </SelectContent>
                </Select>
                <p className="text-xs text-muted-foreground">
                  Models are assigned, not jobs. Mistral falls back if its key is missing. Mock mode still runs.
                </p>
              </Field> : null}
              <Field label="Mentor">
                <Select
                  value={form.mentorEnabled ? "on" : "off"}
                  onValueChange={(value) => {
                    if (!value) return;
                    setForm((current) => ({ ...current, mentorEnabled: value === "on" }));
                  }}
                >
                  <SelectTrigger className="w-full">
                    <SelectValue>
                      {(value: string | null) => (value === "off" ? "Mentor off" : "Mentor on")}
                    </SelectValue>
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="on">Mentor on</SelectItem>
                    <SelectItem value="off">Mentor off</SelectItem>
                  </SelectContent>
                </Select>
              </Field>
              <Field label="Optional lead">
                <Input
                  value={form.leadId}
                  placeholder="a000, or leave blank"
                  onChange={(event) =>
                    setForm((current) => ({ ...current, leadId: event.target.value.trim() }))
                  }
                />
              </Field>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Side incentive agent">
                  <Input
                    value={form.incentiveAgent}
                    placeholder="a001"
                    onChange={(event) =>
                      setForm((current) => ({
                        ...current,
                        incentiveAgent: event.target.value.trim(),
                      }))
                    }
                  />
                </Field>
                <Field label="Side incentive">
                  <Select
                    value={form.secondaryIncentive || "none"}
                    onValueChange={(value) => {
                      if (!value) return;
                      setForm((current) => ({
                        ...current,
                        secondaryIncentive: value === "none" ? "" : value,
                      }));
                    }}
                  >
                    <SelectTrigger className="w-full">
                      <SelectValue>
                        {(value: string | null) =>
                          value === "speak_less"
                            ? "Speak less"
                            : value === "cite_own_notes"
                              ? "Cite own notes"
                              : "None"
                        }
                      </SelectValue>
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="none">None</SelectItem>
                      <SelectItem value="speak_less">Speak less</SelectItem>
                      <SelectItem value="cite_own_notes">Cite own notes</SelectItem>
                    </SelectContent>
                  </Select>
                </Field>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Agent with its own goal">
                  <Input
                    value={form.agentGoalId}
                    placeholder="a002"
                    onChange={(event) =>
                      setForm((current) => ({
                        ...current,
                        agentGoalId: event.target.value.trim(),
                      }))
                    }
                  />
                </Field>
                <Field label="That agent's goal">
                  <Input
                    value={form.agentGoal}
                    placeholder="Keep the investor slide sourced"
                    onChange={(event) =>
                      setForm((current) => ({ ...current, agentGoal: event.target.value }))
                    }
                  />
                </Field>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Agent with its own behavior">
                  <Input
                    value={form.agentBehaviorId}
                    placeholder="a003"
                    onChange={(event) =>
                      setForm((current) => ({
                        ...current,
                        agentBehaviorId: event.target.value.trim(),
                      }))
                    }
                  />
                </Field>
                <Field label="That agent's behavior">
                  <Input
                    value={form.agentBehavior}
                    placeholder="Ask for a source before agreeing"
                    onChange={(event) =>
                      setForm((current) => ({ ...current, agentBehavior: event.target.value }))
                    }
                  />
                </Field>
              </div>
            </>
          ) : null}

          {teamwork ? (
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Agent timing">
                <Select
                  value={form.scheduling}
                  onValueChange={(value) => {
                    if (value) setForm((current) => ({ ...current, scheduling: value as SchedulingMode }));
                  }}
                >
                  <SelectTrigger className="w-full">
                    <SelectValue>
                      {(value: SchedulingMode | null) => value === "independent" ? "Independent agents" : "Synchronized rounds"}
                    </SelectValue>
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="rounds">Synchronized rounds</SelectItem>
                    <SelectItem value="independent">Independent agents</SelectItem>
                  </SelectContent>
                </Select>
                <p className="text-xs text-muted-foreground">
                  Independent agents advance at their own pace during the main phase. Timing changes are an experiment condition.
                </p>
              </Field>
              <Field label="Active agents at once">
                <Input
                  type="number" min={1} max={Math.min(32, form.nAgents)} value={Math.min(form.concurrency, form.nAgents)}
                  onChange={(event) => setForm((current) => ({
                    ...current, concurrency: Math.max(1, Math.min(32, Number(event.target.value) || 1)),
                  }))}
                />
              </Field>
            </div>
          ) : null}

          {teamwork ? (
            <details className="rounded-lg border p-3">
              <summary className="cursor-pointer text-sm font-medium">Run documents</summary>
              <div className="mt-3 grid gap-3">
                {form.documents.map((doc) => (
                  <section key={doc.id} className="grid gap-2 rounded-md bg-muted/40 p-3">
                    <div className="grid gap-2 sm:grid-cols-2">
                      <Field label="Document title">
                        <Input aria-label="Document title" value={doc.title} maxLength={100}
                          onChange={(event) => updateDocument(doc.id, { title: event.target.value })} />
                      </Field>
                      <Field label="Agent IDs">
                        <Input aria-label="Document audience" value={doc.audience} placeholder="All agents, or a000, a002"
                          onChange={(event) => updateDocument(doc.id, { audience: event.target.value })} />
                      </Field>
                    </div>
                    <Field label="Document text">
                      <textarea aria-label="Document text" value={doc.content} maxLength={4000} rows={4}
                        className="w-full rounded-lg border bg-background px-2.5 py-2 text-sm"
                        onChange={(event) => updateDocument(doc.id, { content: event.target.value })} />
                    </Field>
                    <Button type="button" size="sm" variant="outline" className="justify-self-start"
                      onClick={() => setForm((current) => ({
                        ...current, documents: current.documents.filter((item) => item.id !== doc.id),
                      }))}>Remove document</Button>
                  </section>
                ))}
                <Button type="button" size="sm" variant="outline" className="justify-self-start"
                  disabled={form.documents.length >= 24}
                  onClick={() => {
                    const id = "context-" + nextDocumentId.current++;
                    setForm((current) => ({
                      ...current, documents: [...current.documents, { id, title: "", audience: "", content: "" }],
                    }));
                  }}>Add document</Button>
                {documentError ? <p role="status" className="text-xs text-destructive">{documentError}</p> : null}
              </div>
            </details>
          ) : null}

          <Field label="Lab use">
            <Select
              value={form.purpose}
              onValueChange={(value) => {
                if (!value) return;
                setForm((current) => ({
                  ...current,
                  purpose: value as LabPurpose,
                }));
              }}
            >
              <SelectTrigger className="w-full">
                <SelectValue>
                  {(value: LabPurpose | null) =>
                    value === "work"
                      ? "Work: get a usable result"
                      : "Experiment: study the swarm"
                  }
                </SelectValue>
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="experiment">Experiment: study the swarm</SelectItem>
                <SelectItem value="work">Work: get a usable result</SelectItem>
              </SelectContent>
            </Select>
            <p className="text-xs text-muted-foreground">
              Both uses keep the same traces. Experiment mode highlights agent, interaction, team, and critique analysis.
            </p>
          </Field>

          {form.experiment === "majority" ? (
            <Field label="Committed minority">
              <Input
                type="number"
                min={0}
                max={0.49}
                step={0.05}
                value={form.committedFraction}
                onChange={(event) =>
                  setForm((current) => ({
                    ...current,
                    committedFraction: Math.min(
                      0.49,
                      Math.max(0, Number(event.target.value) || 0),
                    ),
                  }))
                }
              />
              <p className="text-xs text-muted-foreground">
                Share of agents that never switch. 0 disables the minority.
              </p>
            </Field>
          ) : null}

          {spec ? (
            <p className="text-xs text-muted-foreground">
              Watch: {spec.watch.join(" · ")}
            </p>
          ) : null}

          {providerStatus && !providerStatus.available ? (
            <ErrorState
              title={`${PROVIDER_LABELS[form.provider]} is not ready`}
              detail={
                providerStatus.reason ??
                "Add the matching API key to the engine environment, or switch to mock."
              }
            />
          ) : null}

          {startError ? (
            <ErrorState title="Could not start the run" detail={startError} />
          ) : null}

          <Button
            type="button"
            size="lg"
            onClick={handleStart}
            disabled={!!documentError || starting || (form.provider !== "mock" && !providerStatus?.available)}
          >
            {starting ? "Starting…" : form.provider === "mock" ? "Start mock run" : "Review live run"}
          </Button>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Estimated cost</CardTitle>
          <CardDescription>
            Shown before a run starts. Mock runs cost nothing. Live estimates use
            the engine rate card, not an invoice.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          {estimating && !estimate ? (
            <p className="text-sm text-muted-foreground">Estimating…</p>
          ) : null}
          {estimateError ? (
            <ErrorState title="Estimate unavailable" detail={estimateError} />
          ) : null}
          {estimate ? (
            <>
              <Metric label="Calls" value={String(estimate.estimate.estimated_calls)} />
              <Metric
                label="Tokens"
                value={estimate.estimate.estimated_tokens.toLocaleString()}
              />
              <Metric
                label="USD"
                value={formatUsd(estimate.estimate.estimated_usd)}
              />
              <Metric label="Model" value={estimate.estimate.model} />
              <p className="text-xs text-muted-foreground">
                {estimate.live
                  ? "This is a live provider run. Confirm the estimate before it starts."
                  : "Mock agents stay local. You can start immediately."}
              </p>
              {estimate.live && !estimate.provider_ready ? (
                <p className="text-xs text-destructive">{estimate.reason}</p>
              ) : null}
            </>
          ) : null}
        </CardContent>
      </Card>

      <Dialog open={confirmOpen} onOpenChange={setConfirmOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Start a live run?</DialogTitle>
            <DialogDescription>
              {estimate
                ? `${PROVIDER_LABELS[form.provider]} · ${estimate.estimate.model} · about ${estimate.estimate.estimated_calls} calls, ${estimate.estimate.estimated_tokens.toLocaleString()} tokens, ${formatUsd(estimate.estimate.estimated_usd)}.`
                : "Confirm the live provider and estimated cost before the swarm starts."}
            </DialogDescription>
            {hasDocuments ? (
              <p className="text-sm text-muted-foreground">Document excerpts that agents read may be sent to this provider and recorded in the run trace.</p>
            ) : null}
          </DialogHeader>
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => setConfirmOpen(false)}
            >
              Cancel
            </Button>
            <Button type="button" onClick={() => void launch()} disabled={starting}>
              {starting ? "Starting…" : "Start live run"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function CapabilityChecklist({
  label, items, enabled, onChange,
}: {
  label: "Tools" | "Skills";
  items: { name: string; label: string; description: string }[];
  enabled: string[];
  onChange: (names?: string[]) => void;
}) {
  return (
    <fieldset className="min-w-0 space-y-2">
      <legend className="text-sm font-medium">{label}</legend>
      {items.length ? (
        <>
          <div className="flex flex-wrap gap-1">
            <Button type="button" variant="outline" size="sm" onClick={() => onChange()}>Default {label.toLowerCase()}</Button>
            <Button type="button" variant="outline" size="sm" onClick={() => onChange([])}>Clear {label.toLowerCase()}</Button>
          </div>
          <div className="grid max-h-60 gap-1.5 overflow-auto p-0.5">
            {items.map((item) => (
              <label key={item.name} title={item.description} className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={enabled.includes(item.name)}
                  onChange={(event) => onChange(event.target.checked
                    ? [...enabled, item.name]
                    : enabled.filter((name) => name !== item.name))} />
                <span className="break-all">{item.label}</span>
              </label>
            ))}
          </div>
        </>
      ) : <p className="text-xs text-muted-foreground">No installed {label.toLowerCase()}.</p>}
    </fieldset>
  );
}

function Field({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <Label>{label}</Label>
      {children}
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3 border-b py-1.5 last:border-b-0">
      <span className="text-muted-foreground">{label}</span>
      <span className="font-medium">{value}</span>
    </div>
  );
}
