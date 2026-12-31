"use client";

import { AgentProfiles, profileValues, type Profiles } from "./agent-profiles";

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
  OutputConstraint,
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
  stagedReview: boolean;
  minContributors: number;
  repairRounds: number;
  panelSize: number;
  constraints: OutputConstraint[];
  paceTokens: boolean;
  callsPerTurn: string;
  finalBarrier: boolean;
  focusWork: boolean;
  freshBoard: boolean;
  trackChanges: boolean;
  responseRound: boolean;
  peerCritique: boolean;
  finalCheck: boolean;
  retainUpdates: boolean;
  projectBoard: boolean;
  shareTrials: boolean;
  evidenceBoard: boolean;
  runtimeGuide: boolean;
  finalWriter: string;
  recallPages: boolean;
  fileLeads: Record<string,string>;
  speakPolicy: SpeakPolicy;
  concurrency: number;
  committedFraction: number;
  nAgents: number;
  promptCondition: PromptCondition;
  purpose: LabPurpose;
  modelMix: string;
  mentorEnabled: boolean;
  leadId: string;
  profiles: Profiles;
  startingWeights?: [number, number];
  tokenLimit: string;
  replyLimit: string;
  costLimit: string;
  brief: string;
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

function grantsInTeam(grants: Record<string, string[]>, count: number, allowWait = true, allowContext = true, allowReview = true) {
  const entries = Object.entries(grants)
    .filter(([id]) => agentInTeam(id, count))
    .map(([id, names]) => [id, names.filter((name) =>
      (allowWait || name !== "work_wait") && (allowContext || name !== "context_read") && (allowReview || name !== "peer_check")
    )]);
  return entries.length ? Object.fromEntries(entries) : undefined;
}

function defaultModel(catalog: ExperimentCatalog, experiment: ExperimentId, provider: ProviderName) {
  return (experiment === "capstone_roundup" && catalog.strict_capstone_models?.[provider])
    || (provider === "mistral" ? "mistral-small-2603" : catalog.cheap_models[provider]);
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
    rounds: experiment==="fuel_economy" ? 2 : experiment==="storyboard" ? 4 : experiment==="newsletter" ? 5 : spec?.live_only ? 9 : presetRow?.rounds ?? (spec?.defaults.prompt_condition ? 8 : 6),
    scheduling: "rounds",
    stagedReview: false,
    minContributors: 0,
    repairRounds: 0,
    panelSize: 0,
    constraints: [],
    paceTokens: false,
    callsPerTurn: "",
    finalBarrier: false,
    focusWork: false,
    freshBoard: false,
    trackChanges: false,
    responseRound: false,
    peerCritique: false,
    finalCheck: false,
    retainUpdates: false,
    projectBoard: false,
    shareTrials: false,
    evidenceBoard: false,
    runtimeGuide: false,
    finalWriter: "",
    recallPages: false,
    fileLeads: {},
    speakPolicy: "all",
    concurrency: 8,
    committedFraction: presetRow?.committed_fraction ?? 0,
    nAgents: spec?.runner === "teamwork" ? (spec.default_n_agents ?? 10) : preset,
    promptCondition: spec?.defaults.prompt_condition ?? "implicit",
    purpose: "experiment",
    modelMix: experiment === "capstone_roundup" ? "luna_sol" : "",
    mentorEnabled: ["capstone_roundup", "lunchbox_design"].includes(experiment),
    leadId: "",
    profiles: {},
    tokenLimit: "",
    replyLimit: "",
    costLimit: "",
    brief: "",
    toolGrants: {},
    skillGrants: {},
    documents: [],
  };
}

export function ConfigForm({
  catalog,
  status,
  initialStudy = "naming_game",
  startingWeights, initialSeed = 7,
}: {
  initialStudy?: string;
  startingWeights?: [number, number]; initialSeed?: number;
  catalog: ExperimentCatalog;
  status: LabStatus;
}) {
  const router = useRouter();
  const initialProvider = status.mock_mode ? "mock"
    : initialStudy !== "capstone_roundup" && status.providers.some(p => p.name==="anthropic" && p.available) ? "anthropic"
    : status.providers.some(p => p.name==="openai" && p.available) ? "openai"
    : status.providers.some(p => p.name==="mistral" && p.available) ? "mistral" : status.default_provider;
  const [form, setForm] = useState<FormState>(() =>
    ({...defaultsFor(catalog, initialStudy, 8, initialProvider), startingWeights, seed: initialSeed}),
  );
  const [quote, setQuote] = useState<{payload: StartRunPayload; result: EstimateResponse} | null>(null);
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
  const liveRounds = form.provider !== "mock" && form.scheduling === "rounds";
  const canStage = liveRounds && form.rounds >= 2 && !!spec?.review_files?.length;
  const reviewEnabled = !spec?.review_when_staged || (canStage && form.stagedReview);
  const canRequireContributions = !!spec?.contribution_pattern && form.provider !== "mock";
  const tools = (spec?.tools ?? []).filter((tool) =>
    (tool.name !== "work_wait" || form.scheduling === "independent") && (tool.name !== "peer_check" || reviewEnabled));
  if (form.profiles[capabilityAgent]?.trial?.trim() && !tools.some(t => t.name === "skill_read")) {
    tools.push({name: "skill_read", scope:"private", effect:"local_read", default_enabled:true, version:"1", description:"Read trial instructions"});
  }
  if (hasDocuments && form.documents.some((doc) => !doc.audience.trim() || documentAudience(doc.audience).includes(capabilityAgent))) {
    tools.push({ name: "context_read", scope: "private", effect: "local_read", description: "Read assigned run documents", default_enabled: true, version: "1" });
  }
  const skills = spec?.skills ?? [];
  const documentError = hasDocuments && (form.documents.some((doc) => !doc.title.trim() || !doc.content.trim())
    ? "Give each run document a title and text."
    : form.documents.some((doc) => documentAudience(doc.audience).some((id) => !agentInTeam(id, form.nAgents)))
      ? "Use agent IDs from this run, or leave the audience blank to share with everyone."
      : null);
  const knownAgent = agentInTeam(capabilityAgent, form.nAgents);
  const strictCapstone = form.experiment === "capstone_roundup" && form.provider !== "mock";
  const canFocus = reviewEnabled && form.provider !== "mock" && !!spec?.review_files?.length;
  const canPanel = canStage && form.stagedReview && form.rounds >= 3 && form.repairRounds > 0 && form.nAgents >= 5;
  const canPace = liveRounds && !!spec?.supports_token_pacing;
  const canTrack = !!spec?.supports_change_requests && form.provider !== "mock";
  const canBarrier = canTrack && form.scheduling === "independent" && form.nAgents >= 2
    && form.rounds >= 2 && form.speakPolicy === "all";
  const canShareEvidence = canTrack && !!spec?.supports_evidence_board;
  const canFinish = canTrack && liveRounds && !canFocus && !(canStage && form.stagedReview);
  const canRespond = canFinish && form.trackChanges && !form.finalWriter && form.rounds >= 2
    && form.nAgents >= 2 && form.speakPolicy === "all";
  const canProject = canTrack && liveRounds;
  const canShareTrials = canProject && !!spec?.supports_trial_sharing
    && (form.topology === "broadcast_board" || form.topology === "fully_connected");
  const canCritique = canRespond && form.responseRound && form.rounds >= 3;
  const canCheck = canCritique && form.peerCritique && !!spec?.supports_final_check && !form.mentorEnabled && form.rounds >= 4;
  const payload: StartRunPayload = useMemo(
    () => ({
      experiment: form.experiment,
      preset: teamwork ? undefined : form.preset,
      n_agents: teamwork ? form.nAgents : form.preset,
      topology: form.topology,
      incentive: form.incentive,
      provider: form.provider,
      model: form.model || null,
      staged_review: (canStage && form.stagedReview) || undefined,
      min_contributors: canRequireContributions && form.minContributors ? form.minContributors : undefined,
      repair_rounds: canStage && form.stagedReview && form.repairRounds
        ? Math.min(form.repairRounds, form.rounds - 2) : undefined,
      dispute_panel_size: canPanel && form.panelSize ? Math.min(form.panelSize, form.nAgents - 3) : undefined,
      output_constraints: reviewEnabled && form.constraints.length ? form.constraints : undefined,
      file_leads: canFocus && Object.keys(form.fileLeads).length
        ? Object.fromEntries(Object.entries(form.fileLeads).filter(([,id]) => agentInTeam(id, form.nAgents))) : undefined,
      final_writer: canFinish && form.finalWriter && agentInTeam(form.finalWriter, form.nAgents) ? form.finalWriter : undefined,
      context_policy: (canBarrier && form.finalBarrier) || (canTrack && !!form.callsPerTurn)
        || (canProject && (form.projectBoard || form.retainUpdates)) || (canShareTrials && form.shareTrials)
        || (canShareEvidence && form.evidenceBoard) || (canPace && form.paceTokens) || (canTrack && (form.trackChanges || form.freshBoard || form.runtimeGuide)) || (canFocus && (form.focusWork || form.recallPages))
        ? {pace_tokens:canPace && form.paceTokens, focus_work:canFocus && form.focusWork,
           final_barrier:canBarrier && form.finalBarrier,
           calls_per_turn:canTrack && form.callsPerTurn ? Number(form.callsPerTurn) : undefined,
           fresh_board:canTrack && form.freshBoard, track_changes:canTrack && form.trackChanges,
           evidence_board:canShareEvidence && form.evidenceBoard,
           response_round:canRespond && form.responseRound,
           peer_critique:canCritique && form.peerCritique,
           final_check:canCheck && form.finalCheck,
           retain_updates:canProject && form.retainUpdates,
           project_board:canProject && form.projectBoard,
           share_trials:canShareTrials && form.shareTrials,
           runtime_guide:canTrack && form.runtimeGuide,
           recall_pages:canFocus && form.recallPages} : undefined,
      require_roundup_evidence: strictCapstone || undefined,
      luna_responses: strictCapstone && form.provider === "openai" && form.model === "gpt-6-luna" ? true : undefined,
      seed: form.seed,
      starting_weights: form.startingWeights,
      budget_usd: form.costLimit ? Number(form.costLimit) : undefined,
      agent_models: teamwork && form.provider!=="mock" && !strictCapstone ? profileValues(form.profiles, "model", form.nAgents) : undefined,
      budget_tokens: form.tokenLimit ? Number(form.tokenLimit) : undefined,
      max_tokens: form.provider !== "mock" && form.replyLimit ? Number(form.replyLimit) : undefined,
      agent_max_tokens: teamwork && form.provider!=="mock" && !strictCapstone
        ? Object.fromEntries(Object.entries(profileValues(form.profiles, "replyLimit", form.nAgents) ?? {})
            .map(([actor,limit])=>[actor,Number(limit)])) : undefined,
      shared_brief: teamwork ? form.brief.trim() || undefined : undefined,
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
      secondary_incentives: teamwork ? profileValues(form.profiles, "incentive", form.nAgents) : undefined,
      trial_skills: teamwork ? profileValues(form.profiles, "trial", form.nAgents) : undefined,
      agent_goals: teamwork ? profileValues(form.profiles, "goal", form.nAgents) : undefined,
      agent_behavior: teamwork ? profileValues(form.profiles, "preference", form.nAgents) : undefined,
      tool_permissions: teamwork ? grantsInTeam(form.toolGrants, form.nAgents, form.scheduling === "independent", hasDocuments, reviewEnabled) : undefined,
      agent_skills: teamwork ? grantsInTeam(form.skillGrants, form.nAgents) : undefined,
      context_documents: hasDocuments ? form.documents.map(({id, title, content, audience: recipients}) => ({
        id, title: title.trim(), content, agents: recipients.trim() ? documentAudience(recipients) : undefined,
      })) : undefined,
    }),
    [form, teamwork, strictCapstone, hasDocuments, canStage, canPace, canBarrier, canPanel, canFocus, canTrack, canShareEvidence, canFinish, canRespond, canCritique, canCheck, canProject, canShareTrials, reviewEnabled, canRequireContributions],
  );

  const estimate = quote?.payload === payload ? quote.result : null;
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
          setQuote({ payload, result: next });
        }
      } catch (err) {
        if (!cancelled) {
          setQuote(null);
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
    if (form.provider !== "mock" && (!estimate?.provider_ready || documentError || estimating)) return;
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

  const modelSummary = estimate?.model_counts
    ? Object.entries(estimate.model_counts).map(([model,n])=>n+" × "+model).join(" · ")
    : estimate?.estimate.model;
  const recent = estimate?.recent_usage;

  function handleStart() {
    if (form.provider !== "mock") {
      setConfirmOpen(true);
      return;
    }
    void launch();
  }

  function updateConstraint(path: string, change?: Partial<OutputConstraint>) {
    setForm(current => {
      const others = current.constraints.filter(rule => rule.path !== path);
      const rule = current.constraints.find(rule => rule.path === path)
        ?? {path, unit:"words" as const, minimum:0, maximum:500};
      return {...current, constraints:change ? [...others, {...rule, ...change}] : others};
    });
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
              {(teamwork ? [1, 2, 3, 5, 6, 7, 8, 10, 20, 50, 100, 250, 500, 1000].filter((size) => size <= populationMax) : SCALE_PRESETS).map((preset) => (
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
                  {status.providers.filter(p => !spec?.live_only || p.name !== "mock").map((provider) => (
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
                list={form.provider==="mistral" && !strictCapstone ? "mistral-models" : undefined}
                value={form.model}
                onChange={(event) =>
                  setForm((current) => ({ ...current, model: event.target.value }))
                }
              />
              <datalist id="mistral-models">
                {["mistral-small-2603","mistral-5-0-nano","mistral-5-0-flash","mistral-large-latest"].map(name=><option key={name} value={name}/>)}
              </datalist>
              {payload.agent_models && <div className="rounded-md border p-2 text-xs">
                {Object.keys(payload.agent_models).length} agents override the run model in Individual profiles.
                <button type="button" className="ml-2 underline" onClick={()=>setForm(current=>({...current,
                  profiles:Object.fromEntries(Object.entries(current.profiles).map(([who,p])=>[who,{...p,model:undefined}]))
                }))}>Use run model for everyone</button>
              </div>}
              {strictCapstone ? (
                <p className="text-xs text-muted-foreground">
                  Live capstones require a verified model and support up to 8,000,000 tokens. Enter gpt-6-luna for the counted Responses route on a verified account.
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
              <p className="text-xs text-muted-foreground">{tools.some(t => t.name === "firecrawl_search")
                ? "Firecrawl available · grant one paid public search per agent session. Credits billed separately."
                : "Set FIRECRAWL_API_KEY on the engine and restart to enable per-agent Firecrawl search."}</p>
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
                        ? "Explicit coordination"
                        : "Implicit: hint at coordination"
                    }
                  </SelectValue>
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="implicit">Implicit: hint at coordination</SelectItem>
                  <SelectItem value="explicit">Explicit coordination</SelectItem>
                </SelectContent>
              </Select>
              <p className="text-xs text-muted-foreground">
                Neither condition assigns who researches, writes, edits, or builds slides.
              </p>
            </Field>
          ) : null}

          {teamwork ? (
            <>
              {strictCapstone && <p className="text-sm">Live roundup review requires retrieved links, dated sources from all four quarters including December, and peer approval before the blog phase. Enable source_reference and peer_check for the team.</p>}
              {!strictCapstone && form.experiment === "capstone_roundup" && form.nAgents === 10 ? <Field label="Model mix">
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
              {["capstone_roundup", "lunchbox_design", "product_3d"].includes(form.experiment) && <Field label="Mentor">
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
              </Field>}
              <Field label="Optional lead">
                <Input
                  value={form.leadId}
                  placeholder="a000, or leave blank"
                  onChange={(event) =>
                    setForm((current) => ({ ...current, leadId: event.target.value.trim() }))
                  }
                />
              </Field>
              {form.startingWeights && <div className="rounded-lg bg-teal-50 p-3 text-sm">
                Starting policy · {form.startingWeights.join(", ")} · test seed {form.seed}
                <button type="button" className="ml-3 underline" onClick={() => setForm(current => ({...current, startingWeights: undefined}))}>Clear</button>
              </div>}
              <Field label="Shared work brief">
                <textarea rows={3} maxLength={1200} className="w-full rounded-md border p-3 text-sm" value={form.brief}
                  placeholder="Describe the objective, constraints and what a useful result looks like."
                  onChange={e => setForm(current => ({...current, brief: e.target.value}))}/>
                <p className="text-xs text-muted-foreground">Use Open collective goal for custom projects. The selected study still defines the output checks. Scripted runs use fixed examples.</p>
              </Field>
              {form.experiment==="fuel_economy" ? <p className="text-sm">Use the 1970–78 cars to predict fuel economy and calibrate 90% intervals on 1979–80. Choose an editor for report.md. The validation winner faces 60 unseen cars from 1981–82.</p> : form.experiment==="storyboard" ? <p className="text-sm text-muted-foreground">Give the team a story in the brief. It draws a shared cast and six pixel panels, then reviews them for continuity.</p> : form.experiment==="newsletter" ? <p className="text-sm text-muted-foreground">Create one pitch and three reader editions. Assign distinct reader perspectives or let the agents choose. Two reviewers and a revision are needed for acceptance.</p> : spec?.live_only && <p className="text-sm text-muted-foreground">The team must plan, compare evidence, build one consistent product and revise after feedback. Two peers must approve across the current files. Rounds and budget set the upper limits.</p>}
              {canRequireContributions && <Field label="Minimum contributors">
                <Input type="number" min={0} max={form.nAgents} aria-label="Minimum contributors"
                  value={form.minContributors}
                  onChange={e=>{const value=Math.max(0, Math.floor(Number(e.target.value)||0));
                    setForm(current=>({...current,minContributors:value}));}}/>
                <p className="text-xs text-muted-foreground">Set 0 to disable. Each writer can submit one valid <code>{spec?.contribution_pattern}</code>.
                  The team sees missing submissions. The goal requires at least this many distinct writers.</p>
              </Field>}
              {canFinish && <Field label="Final writer">
                <select aria-label="Final writer" className="w-full rounded-md border bg-background p-2 text-sm"
                  value={payload.final_writer ?? ""} onChange={e => setForm(current => ({...current, finalWriter:e.target.value}))}>
                  <option value="">Everyone in parallel</option>
                  {Array.from({length:form.nAgents},(_,i)=>"a"+String(i).padStart(3,"0")).map(id=>
                    <option key={id} value={id}>{id} finishes last</option>)}
                </select>
                <p className="text-xs text-muted-foreground">In the last round, this writer starts after teammates finish. Uses the existing turn and budget. Requires shared read and write access.</p>
              </Field>}
              {canFocus && <details className="rounded-lg border p-3 text-sm">
                <summary className="cursor-pointer font-medium">Public drafting leads · {Object.keys(payload.file_leads ?? {}).length} assigned</summary>
                <p className="my-2 text-xs text-muted-foreground">Show teammates who is drafting each file during open work. This guidance leaves permissions and private goals unchanged. Unassigned files stay open for negotiation.</p>
                {spec?.review_files?.map(path => <label key={path} className="flex items-center justify-between gap-2 border-t py-2 text-xs">
                  <span className="min-w-0 break-all">{path}</span>
                  <select className="rounded border p-2" aria-label={path+" drafting lead"} value={payload.file_leads?.[path] ?? ""}
                    onChange={e => setForm(current=>({...current,fileLeads:{...current.fileLeads,[path]:e.target.value}}))}>
                    <option value="">Team decides</option>
                    {Array.from({length:form.nAgents},(_,i)=>"a"+String(i).padStart(3,"0")).map(id=>
                      <option key={id} value={id}>{id}</option>)}
                  </select>
                </label>)}
              </details>}
              {reviewEnabled && !!spec?.review_files?.length && <details className="rounded-lg border p-3 text-sm">
                <summary className="cursor-pointer font-medium">Output size checks · {form.constraints.length} enabled</summary>
                <p className="my-2 text-xs text-muted-foreground">These limits apply to the complete file, including headings. Words are separated by whitespace. A failed check blocks acceptance.</p>
                {spec.review_files.map(path => {
                  const rule = form.constraints.find(r => r.path === path);
                  return <div key={path} className="border-t py-2">
                    <label className="flex items-center gap-2 font-mono text-xs">
                      <input type="checkbox" checked={!!rule}
                        onChange={e => updateConstraint(path, e.target.checked ? {} : undefined)}/>{path}
                    </label>
                    {rule && <div className="mt-2 grid grid-cols-2 gap-2 text-xs sm:grid-cols-3">
                      <label>Count<select className="mt-1 block h-9 w-full rounded-md border px-1" aria-label={path+" unit"} value={rule.unit}
                        onChange={e=>updateConstraint(path,{unit:e.target.value as OutputConstraint["unit"]})}>
                        <option value="words">Words</option><option value="characters">Characters</option><option value="lines">Lines</option>
                      </select></label>
                      {(["minimum","maximum"] as const).map(key=><label key={key} className="capitalize">{key}
                        <Input aria-label={path+" "+key} type="number" min={key==="minimum"?0:1} value={rule[key]}
                          onChange={e=>updateConstraint(path,{[key]:Number(e.target.value)})}/>
                      </label>)}
                      {(rule.maximum<1 || rule.minimum<0 || rule.minimum>rule.maximum) &&
                        <span className="col-span-full text-red-700">Choose a valid range with a positive maximum.</span>}
                    </div>}
                  </div>;
                })}
              </details>}
              <AgentProfiles product={form.experiment==="startup_studio"?"prototype.html":form.experiment==="calendar_studio"?"calendar.html":undefined} mix={form.provider!=="mock" && !strictCapstone} count={form.nAgents} profiles={form.profiles}
                onChange={profiles => setForm(current => ({...current, profiles}))} />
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
              {canBarrier && <label className="flex items-start gap-2 rounded-md border p-3 text-sm">
                <input type="checkbox" className="mt-1" checked={form.finalBarrier}
                  onChange={e => setForm(current => ({...current, finalBarrier:e.target.checked}))}/>
                <span>Wait for peers before the final turn<br/><span className="text-xs text-muted-foreground">Earlier turns stay independent. No extra turns or budget are added.</span></span>
              </label>}
              {canTrack && <Field label="Model replies per action turn">
                <input type="number" min={1} step={1} placeholder="Use normal turn limits" className="w-full rounded-md border bg-background p-2"
                  value={form.callsPerTurn} onChange={e => setForm(current => ({...current, callsPerTurn:e.target.value}))}/>
                <p className="text-xs text-muted-foreground">Optional maximum. Tool batches finish before yielding. Global spending limits still apply.</p>
              </Field>}
              {canFocus && <label className="flex items-start gap-2 rounded-md border p-3 text-sm">
                <input type="checkbox" className="mt-1" checked={form.focusWork}
                  onChange={e => setForm(current => ({...current, focusWork: e.target.checked}))}/>
                <span>Focus prompts on the current task<br/><span className="text-xs text-muted-foreground">Experimental. Separate team gaps from personal assignments. Ask reviewers to test the team’s promises against the files.</span></span>
              </label>}
              {canFocus && <label className="flex items-start gap-2 rounded-md border p-3 text-sm">
                <input type="checkbox" className="mt-1" checked={form.recallPages}
                  onChange={e => setForm(current => ({...current, recallPages: e.target.checked}))}/>
                <span>Recall relevant passages<br/><span className="text-xs text-muted-foreground">Experimental. Keep excerpts matching the task or objections from earlier shared pages read this turn. Uses the existing evidence allowance. Independent panels use their own quotes.</span></span>
              </label>}
              {canTrack && <label className="flex items-start gap-2 rounded-md border p-3 text-sm">
                <input type="checkbox" className="mt-1" checked={form.runtimeGuide}
                  onChange={e => setForm(current => ({...current, runtimeGuide: e.target.checked}))}/>
                <span>Include runtime guide<br/><span className="text-xs text-muted-foreground">Explain strategy, workspace boundaries, memory and collaboration in each agent’s prompt. Grant context_focus separately to let an agent summarize its own notes.</span></span>
              </label>}
              {canProject && <label className="flex items-start gap-2 rounded-md border p-3 text-sm">
                <input type="checkbox" className="mt-1" checked={form.projectBoard}
                  onChange={e => setForm(current => ({...current, projectBoard: e.target.checked}))}/>
                <span>Show project progress to agents<br/><span className="text-xs text-muted-foreground">Include recent shared outputs, authors, rounds and open claim counts in prompts for agents with file access.</span></span>
              </label>}
              {canProject && <label className="flex items-start gap-2 rounded-md border p-3 text-sm">
                <input type="checkbox" className="mt-1" checked={form.retainUpdates}
                  onChange={e => setForm(current => ({...current, retainUpdates: e.target.checked}))}/>
                <span>Retain addressed updates<br/><span className="text-xs text-muted-foreground">Use spare prompt space for earlier messages across senders. Requires inbox_read. Original dates and citation IDs stay visible.</span></span>
              </label>}
              {canProject && spec?.supports_trial_sharing && <label className="flex items-start gap-2 rounded-md border p-3 text-sm">
                <input type="checkbox" className="mt-1" disabled={!canShareTrials} checked={canShareTrials && form.shareTrials}
                  onChange={e => setForm(current => ({...current, shareTrials: e.target.checked}))}/>
                <span>Share trial results before submission<br/><span className="text-xs text-muted-foreground">
                  {canShareTrials ? "Disclose measured parameters, scores and repeat counts from private trials to teammates with the same measurement tool."
                    : "Choose a broadcast board or fully connected team to share trials."}
                </span></span>
              </label>}
              {canShareEvidence && <label className="flex items-start gap-2 rounded-md border p-3 text-sm">
                <input type="checkbox" className="mt-1" checked={form.evidenceBoard}
                  onChange={e => setForm(current => ({...current, evidenceBoard: e.target.checked}))}/>
                <span>Share measured results<br/><span className="text-xs text-muted-foreground">After each agent submits, show them current public scores, repeated choices and source files to inspect. This option alone keeps private trials private.</span></span>
              </label>}
              {canTrack && <label className="flex items-start gap-2 rounded-md border p-3 text-sm">
                <input type="checkbox" className="mt-1" checked={form.trackChanges}
                  onChange={e => setForm(current => ({...current, trackChanges: e.target.checked}))}/>
                <span>Track change requests<br/><span className="text-xs text-muted-foreground">Let peers flag a specific draft for its author. Keep open requests visible and show decisions and cited revisions in the message stream.</span></span>
              </label>}
              {canTrack && form.trackChanges && <label className="flex items-start gap-2 rounded-md border p-3 text-sm">
                <input type="checkbox" className="mt-1" disabled={!canRespond}
                  checked={canRespond && form.responseRound}
                  onChange={e => setForm(current => ({...current, responseRound: e.target.checked}))}/>
                <span>Prioritize replies in the final round<br/><span className="text-xs text-muted-foreground">
                  {canRespond ? "Close new requests before the last round. Authors with current requests go first, then others can inspect revisions. Uses existing turns and budget."
                    : "Requires two or more agents, at least two synchronized rounds with all speakers, and no final writer or review gate."}
                </span></span>
              </label>}
              {canRespond && form.responseRound && <label className="flex items-start gap-2 rounded-md border p-3 text-sm">
                <input type="checkbox" className="mt-1" disabled={!canCritique} checked={canCritique && form.peerCritique}
                  onChange={e => setForm(current => ({...current, peerCritique: e.target.checked}))}/>
                <span>Assign independent draft checks<br/><span className="text-xs text-muted-foreground">
                  {canCritique ? "Reserve the last two rounds for critique and response. Reviewers can challenge a draft or pass. Rechecks depend on when revisions arrive."
                    : "Requires at least three rounds for drafting, critique and response."}
                </span></span>
              </label>}
              {canCritique && form.peerCritique && spec?.supports_final_check && <label className="flex items-start gap-2 rounded-md border p-3 text-sm">
                <input type="checkbox" className="mt-1" disabled={!canCheck} checked={canCheck && form.finalCheck}
                  onChange={e => setForm(current => ({...current, finalCheck: e.target.checked}))}/>
                <span>Reserve a read-only final check<br/><span className="text-xs text-muted-foreground">Requires four rounds and no mentor. Critique and response move one round earlier. Reviewers receive current files after all writes stop. The verdict is separate from the task score.</span></span>
              </label>}
              {canTrack && <label className="flex items-start gap-2 rounded-md border p-3 text-sm">
                <input type="checkbox" className="mt-1" checked={form.freshBoard}
                  onChange={e => setForm(current => ({...current, freshBoard: e.target.checked}))}/>
                <span>Reduce repeated board updates<br/><span className="text-xs text-muted-foreground">Experimental. Encourage private decision notes. After a valid reply, retire full updates for agents who can reopen the inbox. Excerpts stay eligible.</span></span>
              </label>}
              {canStage && <label className="flex items-start gap-2 rounded-md border p-3 text-sm">
                <input type="checkbox" className="mt-1" checked={form.stagedReview}
                  onChange={e => setForm(current => ({...current, stagedReview: e.target.checked}))}/>
                <span>Stage the final review<br/><span className="text-xs text-muted-foreground">Let authors finish first when separate reviewers are available. Reviewers then check the latest files with editing disabled. No extra turns.</span></span>
              </label>}
              {canStage && form.stagedReview && form.rounds >= 3 && <Field label="Rounds reserved for corrections">
                <Input type="number" min={0} max={form.rounds - 2} aria-label="Rounds reserved for corrections"
                  value={Math.min(form.repairRounds, form.rounds - 2)}
                  onChange={e => {
                    const value = Math.floor(Number(e.target.value) || 0);
                    setForm(current => ({...current, repairRounds: Math.max(0, Math.min(value, current.rounds - 2))}));
                  }}/>
                <p className="text-xs text-muted-foreground">
                  Included in the {form.rounds} rounds. After review, authors can resolve objections and peers
                  recheck the affected files. Zero ends the run after review.
                </p>
              </Field>}
              {canPanel && <Field label="Split decisions">
                <select aria-label="Split decisions" className="w-full rounded-md border bg-background p-2 text-sm"
                  value={Math.min(form.panelSize, form.nAgents - 3)}
                  onChange={e => setForm(current => ({...current, panelSize: Number(e.target.value)}))}>
                  <option value={0}>Keep every objection open</option>
                  {Array.from({length:form.nAgents - 4}, (_,i) =>
                    <option key={i} value={i+2}>Require {i+2} independent reviewers</option>)}
                </select>
                <p className="text-xs text-muted-foreground">
                  After final rechecks, unused peers can resolve a split vote. Every panelist must cite the file
                  and approve to dismiss objections. Missing votes keep them open. The same run budget applies.
                </p>
              </Field>}
              {canPace && <label className="flex items-start gap-2 rounded-md border p-3 text-sm">
                <input type="checkbox" className="mt-1" checked={form.paceTokens}
                  onChange={e => setForm(current => ({...current, paceTokens: e.target.checked}))}/>
                <span>Pace token use<br/><span className="text-xs text-muted-foreground">Share the remaining tokens across rounds and speakers. An agent yields if another typical call would exceed its share. The run budget still applies.</span></span>
              </label>}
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

          <Field label="Estimated model cost cap (USD)">
            <Input type="number" min="0.01" step="0.01" value={form.costLimit}
              placeholder={estimate?.config.budget_usd ? String(estimate.config.budget_usd) : "Study default"}
              onChange={e => setForm(current => ({...current, costLimit:e.target.value}))}/>
            <p className="text-xs text-muted-foreground">Local model rates. External tool credits are separate.</p>
          </Field>
          {form.provider !== "mock" && <Field label="Output tokens per reply">
            <Input type="number" aria-label="Output tokens per reply" min={payload.luna_responses ? 16 : 8} step={1}
              max={strictCapstone ? 4096 : 16384} value={form.replyLimit}
              placeholder={estimate ? "Study default · " + estimate.config.max_tokens.toLocaleString() : "Study default"}
              onChange={e => setForm(current=>({...current,replyLimit:e.target.value}))}/>
            <p className="text-xs text-muted-foreground">Each model call can generate up to this many tokens. Larger limits reserve more of the shared budget per call. {strictCapstone ? "Roundup maximum 4,096." : "Lab maximum 16,384. Provider limits may be lower."}</p>
          </Field>}
          <Field label="Run token limit">
            <Input type="number" min={1} step={1} max={strictCapstone ? 8000000 : undefined} value={form.tokenLimit}
              placeholder={estimate ? "Study default · " + estimate.config.budget_tokens.toLocaleString() : "Study default"}
              onChange={e => setForm(current => ({...current, tokenLimit: e.target.value}))}/>
            <div className="flex flex-wrap gap-2">
              {[0, 400000, 1000000, 2000000, 4000000, 8000000].map(n =>
                <button type="button" className="rounded-md border px-2 py-1 text-xs" key={n}
                  onClick={() => setForm(current => ({...current, tokenLimit: n ? String(n) : ""}))}>
                  {!n ? "Default" : n < 1000000 ? "400k" : n/1000000 + "M"}
                </button>)}
            </div>
            <p className="text-xs text-muted-foreground">Shared across agents and phases. The round limit and dollar cap still apply.</p>
          </Field>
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
            disabled={!!documentError || (!!spec?.live_only && form.provider === "mock") || starting || !!estimateError || (form.provider !== "mock" && (!providerStatus?.available || estimating || !estimate?.provider_ready))}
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
              <Metric label="Run token limit" value={estimate.config.budget_tokens.toLocaleString()} />
              {estimate.config.context_policy?.final_barrier && <Metric label="Final turn" value="After peers" />}
              {estimate.config.context_policy?.calls_per_turn && <Metric label="Replies per turn" value={String(estimate.config.context_policy.calls_per_turn)} />}
              {estimate.config.context_policy?.recall_pages && <Metric label="Passage recall" value="Enabled" />}
              {estimate.config.context_policy?.response_round && <Metric label="Last round" value={estimate.config.context_policy?.final_check ? "Read-only check" : "Authors first"} />}
              {estimate.config.context_policy?.peer_critique && <Metric label="Draft checks" value="Peer review" />}
              {estimate.config.context_policy?.share_trials && <Metric label="Trial visibility" value="Shared" />}
              {estimate.config.context_policy?.project_board && <Metric label="Project progress" value="In prompts" />}
              {estimate.config.context_policy?.track_changes && <Metric label="Change requests" value="Enabled" />}
              {estimate.config.final_writer && <Metric label="Final writer" value={estimate.config.final_writer} />}
              {form.provider !== "mock" && <Metric label="Output per reply" value={estimate.config.max_tokens.toLocaleString()} />}
              {!!Object.keys(estimate.config.agent_max_tokens ?? {}).length && <p className="text-xs break-words">
                Reply overrides · {Object.entries(estimate.config.agent_max_tokens ?? {}).map(([id,n])=>id+" · "+n.toLocaleString()).join(", ")}
              </p>}
              <Metric label="Dollar cap" value={estimate.config.budget_usd ? formatUsd(estimate.config.budget_usd) : "Off"} />
              <Metric label="Calls" value={String(estimate.estimate.estimated_calls)} />
              <Metric
                label="Tokens"
                value={estimate.estimate.estimated_tokens.toLocaleString()}
              />
              <Metric
                label="USD"
                value={formatUsd(estimate.estimate.estimated_usd)}
              />
              <div className="rounded-md border p-3 text-xs">
                <p className="font-medium">Assigned models</p>
                <p className="mt-1 break-words">{modelSummary}</p>
              </div>
              {recent && <div className="rounded-md bg-muted p-3 text-xs">
                <p className="font-medium">Measured in {recent.count} recent live {recent.count===1?"run":"runs"}</p>
                <p className="mt-1">{recent.min.toLocaleString()}–{recent.max.toLocaleString()} tokens · {recent.exhausted} exhausted a budget.</p>
                <p className="mt-1 text-muted-foreground">Same study, team size and round limit. Includes early stops. Tools, prompts and models may differ.</p>
              </div>}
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
                ? `${modelSummary} · about ${estimate.estimate.estimated_calls} calls, ${estimate.estimate.estimated_tokens.toLocaleString()} tokens, ${formatUsd(estimate.estimate.estimated_usd)}.`
                : "Confirm the live provider and estimated cost before the swarm starts."}
            </DialogDescription>
              {payload.agent_models && <p className="break-words text-sm">Agent overrides · {Object.entries(payload.agent_models).map(([who,m])=>who+" "+m).join(" · ")}</p>}
              {estimate && <p className="break-words text-sm">Output per reply · {estimate.config.max_tokens.toLocaleString()} tokens
                {Object.entries(estimate.config.agent_max_tokens ?? {}).map(([id,limit])=>
                  <span key={id}> · {id} up to {limit.toLocaleString()}</span>)}</p>}
            {hasDocuments ? (
              <p className="text-sm text-muted-foreground">Document excerpts that agents read may be sent to their assigned providers and recorded in the run trace.</p>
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
            <Button type="button" onClick={() => void launch()} disabled={starting || !!documentError || estimating || !estimate?.provider_ready}>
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
