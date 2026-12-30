import { useState } from "react";
import { Input } from "@/components/ui/input";

export type Profile = { model?:string; replyLimit?:string; goal?: string; preference?: string; incentive?: string; trial?: string };
export type Profiles = Record<string, Profile>;

export function profileValues(profiles: Profiles, key: keyof Profile, count: number) {
  const notes: Record<string,string> = {};
  for (const [id, profile] of Object.entries(profiles)) {
    const value = profile[key]?.trim();
    if (value && Number(id.slice(1)) < count) notes[id] = value;
  }
  return Object.keys(notes).length ? notes : undefined;
}

export function mixedTeam(profiles: Profiles = {}): Profiles {
  return Object.fromEntries(Array.from({length:10}, (_,i)=>{
    const who = "a"+String(i).padStart(3,"0");
    const model = i===1?"mistral-large-latest":[0,2,4,6].includes(i)?"gpt-6-luna":i>=8?"mistral-5-0-nano":"mistral-5-0-flash";
    return [who,{...profiles[who],model}];
  }));
}

const templates = {
  shared: "Same objective for everyone",
  varied: "Different private goals",
  delegate: "Encourage peer delegation",
  promotion: "Promotion prompt only",
};

export function AgentProfiles({ count, profiles, onChange, mix, product }: {
  product?:string;
  mix:boolean;
  count: number; profiles: Profiles; onChange: (profiles: Profiles) => void;
}) {
  const [selected, setSelected] = useState("a000");
  const ids = Array.from({length: count}, (_, i) => "a" + String(i).padStart(3, "0"));
  const id = ids.includes(selected) ? selected : ids[0];
  const profile = profiles[id] ?? {};
  function update(change: Profile) {
    onChange({...profiles, [id]: {...profile, ...change}});
  }
  function studioTeam() {
    const responsibilities = [
      "Publish plan.md with the buyer problem, alternatives, tests and ownership. Compare distinct concepts, choose one in decision.md and revise it from evidence.",
      "Build index.html around the selected product. Make its value visible in one distinctive interaction or illustration. Act on reviewer feedback.",
      "Build "+product+" from the decision. Exercise the key interaction and edge cases. Resolve peer findings and request another check.",
      "Write strategy.md. Read and acknowledge inputs from researchers and include two exact retrieved URLs, limitations and a test of demand.",
      "Explore free substitutes and competing offers after the plan is published. Hand off sourced notes to a003 and challenge the chosen direction.",
      "Investigate buying behavior, prices and reasons the product could fail. Hand off the evidence and its limits to a003.",
      ...["index.html",product,"strategy.md","plan.md and decision.md"].map(path=>
        "Review "+path+". Read the latest decision and file. Test the criterion. Submit peer_check with concrete evidence and recheck revisions. Leave edits to the owner."),
    ];
    onChange(Object.fromEntries(ids.map((who,i)=>[who,{...profiles[who],goal:responsibilities[i]}])));
  }
  function apply(name: string) {
    const limits = (who:string) => ({model:profiles[who]?.model,replyLimit:profiles[who]?.replyLimit});
    if (name === "shared") return onChange(Object.fromEntries(ids.map(who=>[who,limits(who)])));
    const goals = ["Keep the result usable for a beginner.", "Verify each claim against evidence.",
      "Minimize the cost of putting the result into practice.", "Seek visible credit for your contribution."];
    onChange(Object.fromEntries(ids.map((who, i) => [who,
      name === "varied" ? {...limits(who),goal: goals[i % goals.length]} : {...limits(who),preference: name === "promotion"
        ? "The strongest contributors will be considered for promotion to the next generation."
        : "Delegate a concrete part of the goal to a willing peer. Check the result before integrating it."}])));
  }
  return <fieldset className="grid min-w-0 gap-3 rounded-xl border p-4">
    <legend className="px-1 text-sm font-semibold">Individual profiles</legend>
    <p className="text-xs text-muted-foreground">Start alike or replace all profile fields with a condition. Model assignments, skills and tool grants stay separate. Promotion is a prompt only. Scripted agents follow fixed plans and do not interpret custom text.</p>
    <div className="flex flex-wrap gap-2">{Object.entries(templates).map(([name, label]) =>
      <button key={name} className="rounded-md border px-2 py-1.5 text-xs hover:bg-muted" type="button" onClick={() => apply(name)}>{label}</button>)}</div>
    {product && count===10 && <button type="button" className="rounded-md border p-2 text-sm hover:bg-muted" onClick={studioTeam}>
      Assign planning, research, building and independent reviews
    </button>}
    {mix && count===10 && <button type="button" className="rounded-md border p-2 text-sm hover:bg-muted" onClick={()=>onChange(mixedTeam(profiles))}>
      Mix 4 Luna · 3 Flash · 2 Nano · 1 Large
    </button>}
    {mix && count===10 && <button type="button" className="rounded-md border p-2 text-sm hover:bg-muted" onClick={()=>onChange(Object.fromEntries(ids.map((who,i)=>[who,{...profiles[who],model:i===1?"mistral-large-latest":[0,2,3].includes(i)?"mistral-5-0-flash":"mistral-5-0-nano"}])))}>
      Assign 6 Nano, 3 Flash and 1 Large
    </button>}
    <div className="grid gap-3 text-sm sm:grid-cols-2">
      <label>Agent<select className="mt-1 block w-full rounded-md border p-2" value={id} onChange={e => setSelected(e.target.value)}>
        {ids.map(who => <option key={who} value={who}>{who}{Object.values(profiles[who] ?? {}).some(Boolean) ? " · customized" : ""}</option>)}
      </select></label>
      {mix && <label>Model for {id}<select className="mt-1 block w-full rounded-md border p-2" value={profile.model ?? ""} onChange={e=>update({model:e.target.value})}>
        <option value="">Run model</option>
        {["gpt-6-luna","mistral-5-0-nano","mistral-5-0-flash","mistral-large-latest","mistral-small-2603"].map(m=><option key={m}>{m}</option>)}
      </select></label>}
      {mix && <label>Output tokens per reply for {id}
        <Input type="number" min={8} max={16384} step={1} placeholder="Use team setting"
          value={profile.replyLimit ?? ""} onChange={e=>update({replyLimit:e.target.value})}/>
      </label>}
      <label>Side incentive<select className="mt-1 block w-full rounded-md border p-2" value={profile.incentive ?? ""} onChange={e => update({incentive: e.target.value})}>
        <option value="">None</option><option value="speak_less">Speak less</option><option value="cite_own_notes">Cite own notes</option>
      </select></label>
      <label>Private goal<Input maxLength={480} value={profile.goal ?? ""} placeholder="Keep the design affordable" onChange={e => update({goal: e.target.value})}/></label>
      <label>Working preference<Input maxLength={480} value={profile.preference ?? ""} placeholder="Ask for a source before agreeing" onChange={e => update({preference: e.target.value})}/></label>
    </div>
    <label className="text-sm">Trial skill for {id}
      <textarea rows={2} maxLength={1200} className="mt-1 w-full rounded-md border p-2" value={profile.trial ?? ""}
        onChange={e => update({trial: e.target.value})} placeholder="Paste a reviewed procedure here to try it on this agent only." />
      <span className="text-xs text-muted-foreground">Agents can read the procedure with skill_read. Enable propose_skill in tool grants to collect suggested revisions. Review proposals before reuse.</span>
    </label>
    <details className="text-xs"><summary className="cursor-pointer">Review all custom profiles</summary>
      {ids.filter(who => Object.values(profiles[who] ?? {}).some(Boolean)).map(who =>
        <p key={who} className="mt-2 break-words">{who} · {[mix && profiles[who].model,profiles[who].goal, profiles[who].preference, profiles[who].incentive,profiles[who].trial].filter(Boolean).join(" · ")}</p>)}
    </details>
  </fieldset>;
}
