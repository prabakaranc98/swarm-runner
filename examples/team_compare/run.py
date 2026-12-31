"""Run paid matched studies only with --live. Keep the admission journal and raw transcripts private."""
import argparse
import asyncio
from collections import Counter
from hashlib import sha256
import importlib.metadata as meta
import json
import os
from pathlib import Path
import random
import time
import fcntl

from adapters import ARMS, LIMIT, SONNET, batch, current
from problems import ACTORS, TASKS
from protocol import compact, request, waves, decode, decision
import anthropic
import httpx
from swarm_lab.config import get_settings
from swarm_lab.harness.budget import token_cost

CAP = 5.75
PACKAGES = ["langchain", "langchain-anthropic", "langgraph", "agno", "camel-ai", "anthropic", "mcp"]


def schedule():
    cases = []
    for rep in range(2):
        for i, task in enumerate(TASKS):
            for pattern in (["vote","lead"] if (i+rep)%2 == 0 else ["lead","vote"]):
                order = list(ARMS)
                random.Random(f"arms.{rep}.{task}.{pattern}").shuffle(order)
                priority = list(ACTORS)
                random.Random(f"tie.{task}.{rep}").shuffle(priority)
                for arm in order:
                    cases.append(dict(id=f"{task}-{pattern}-{rep}-{arm}", arm=arm, task=task,
                                      pattern=pattern, rep=rep, priority=priority))
    return cases


def digest(text):
    return sha256(text.encode()).hexdigest()


def log(path, data):
    with path.open("a") as file:
        file.write(compact(data)+"\n")
        file.flush()
        os.fsync(file.fileno())


def read(path):
    if not path.exists():
        return []
    with path.open() as stream:
        return [json.loads(line) for line in stream]


class Budget:
    """Single event loop. Pending provider calls stay reserved across failures and restarts."""
    def __init__(self, path, cap):
        self.path, self.cap = path, cap
        self.held, self.spent, self.done = {}, 0., {}
        self.halted = False
        for event in read(path):
            self.apply(event)
        if self.held:
            raise RuntimeError("Unsettled usage. Reconcile before continuing.")

    def apply(self, row):
        key = row["key"]
        if row["event"] == "start":
            if key in self.held or key in self.done:
                raise ValueError("Duplicate dispatch")
            self.held[key] = row["reserve"]
        else:
            reserve = self.held.pop(key)
            self.done[key] = row
            self.spent += row["cost"]
            if row["cost"] > reserve:
                self.halted = True
                raise RuntimeError("Exceeded reservation")

    def record(self, row):
        self.apply(row)
        log(self.path, row)

    def admit(self, key, prompt, size):
        reserve = token_cost("anthropic", size+512, LIMIT, SONNET)
        if self.halted or self.spent + sum(self.held.values()) + reserve > self.cap:
            self.halted = True
            raise RuntimeError("Admission closed")
        self.record(dict(event="start", key=key, reserve=reserve, prompt=prompt,
                         digest=digest(prompt), time=time.time()))


class Wave:
    def __init__(self, budget, name):
        self.budget, self.name = budget, name
        self.started, self.completed = {}, {}

    async def before(self, req):
        _, actor, prompt = current.get()
        payload = json.loads(req.content)
        messages = payload["messages"]
        content = messages[0]["content"]
        if isinstance(content,list) and len(content)==1 and content[0].get("type")=="text":
            content = content[0]["text"]
        if (str(req.url) != "https://api.anthropic.com/v1/messages" or req.method != "POST"
                or set(payload) != {"model","messages","max_tokens"} or payload["model"] != SONNET
                or payload["max_tokens"] != LIMIT or len(messages)!=1 or messages[0]["role"]!="user"
                or content != prompt or actor in self.started):
            raise ValueError("Unmatched or repeated request")
        self.budget.admit(f"{self.name}/{actor}", prompt, len(req.content))
        self.started[actor] = time.time()

    async def after(self, response):
        _, actor, prompt = current.get()
        await response.aread()
        data = response.json()
        if response.status_code != 200 or data.get("model") != SONNET:
            raise RuntimeError("Unconfirmed provider outcome")
        usage = data["usage"]
        inp, out = usage["input_tokens"], usage["output_tokens"]
        if not (inp and out) or usage.get("cache_creation_input_tokens") or usage.get("cache_read_input_tokens"):
            raise RuntimeError("Unknown or cached usage")
        text = "".join(b["text"] for b in data["content"] if b["type"]=="text")
        row = dict(event="end", key=f"{self.name}/{actor}", started=self.started[actor], time=time.time(),
                   digest=digest(prompt), model=data["model"], inputs=inp, outputs=out, text=text,
                   finish=data["stop_reason"], cost=token_cost("anthropic", inp, out, SONNET))
        self.budget.record(row)
        self.completed[actor] = row


async def before(req):
    await current.get()[0].before(req)


async def after(response):
    await current.get()[0].after(response)


async def trial(root, client, budget, case):
    folder = root / case["id"]
    folder.mkdir(exist_ok=True)
    task = TASKS[case["task"]]
    board = {"priority":case["priority"]} if case["pattern"]=="vote" else {}
    calls, stages, invalid = [], [], Counter()
    for tick,(stage,actors) in enumerate(waves(case["pattern"]),1):
        prompts = {a:request(task,case["pattern"],stage,a,board) for a in actors}
        prefix = case["id"]+"/"+stage
        meter = Wave(budget,prefix)
        saved = folder / (stage+".json")
        if not saved.exists():
            start = time.time()
            outputs, errors = await batch(case["arm"],client,folder,tick,prompts,meter)
            if set(meter.completed)!=set(actors):
                budget.halted = True
                raise RuntimeError(f"Missing usage in {prefix}: {errors}, settled={len(meter.completed)}")
            messages = {}
            failures = {}
            for actor in actors:
                raw = meter.completed[actor]["text"]
                delivered = outputs.get(actor)
                if meter.completed[actor]["finish"] == "max_tokens":
                    failures[actor] = "output_limit"
                    continue
                if delivered != raw:
                    failures[actor] = errors.get(actor,"adapter_output_mismatch")
                    continue
                data, err = decode(delivered,stage,task,board.get("propose",{}))
                if err:
                    failures[actor] = err
                else:
                    messages[actor] = data
            with saved.open("x") as file:
                file.write(compact(dict(stage=stage, started=start, ended=time.time(),
                                        messages=messages, errors=failures)))
        record = json.loads(saved.read_text())
        for actor in actors:
            event = budget.done[f"{prefix}/{actor}"]
            if event["digest"] != digest(prompts[actor]):
                raise ValueError("Prompt changed on resume")
            calls.append(event)
        board[stage] = record["messages"]
        invalid.update(record["errors"].values())
        stages.append({k:v for k,v in record.items() if k!="messages"} | {"delivered":len(board[stage])})
    events = sorted((row[k],delta) for row in calls for k,delta in (("started",1),("time",-1)))
    active = peak = 0
    for _, change in events:
        active += change
        peak = max(peak,active)
    row = dict(**case, **decision(task,case["pattern"],board), calls=len(calls), peak=peak,
               seconds=round(sum(x["ended"]-x["started"] for x in stages),3), errors=dict(invalid),
               **{key:round(sum(c[key] for c in calls),8) for key in ("cost","inputs","outputs")})
    log(root/"results.jsonl", row)
    print(case["id"],"exact",row["exact"],"calls",len(calls),"errors",dict(invalid),
          "spent",round(budget.spent,5),flush=True)


def manifest():
    import swarm_lab
    engine = Path(swarm_lab.__file__).parent
    fingerprint = digest(compact({str(p.relative_to(engine)):digest(p.read_text()) for p in engine.rglob("*.py")}))
    return dict(engine=fingerprint, cases=schedule(), model=SONNET, cap=CAP, max_output=LIMIT,
                implementation={p.name:digest(p.read_text()) for p in map(Path,[__file__, *[Path(__file__).with_name(name+".py") for name in ("problems", "protocol", "adapters")]])},
                versions={name:meta.version(name) for name in PACKAGES},
                problems={k:digest(compact([t.rules,t.shards])) for k,t in TASKS.items()})


async def run(args):
    plan = manifest()
    print(len(plan["cases"]), "teams", plan["versions"], flush=True)
    if not args.live:
        return
    key = get_settings().anthropic_api_key
    if not key:
        raise RuntimeError("Missing provider credentials")
    root = args.root
    if not args.resume:
        root.mkdir(parents=True, exist_ok=False, mode=0o700)
        (root/"plan.json").write_text(compact(plan))
    with (root/"plan.json").open() as lock:
        fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        if json.load(lock)!=plan:
            raise ValueError("Changed plan")
        budget = Budget(root/"usage.jsonl", CAP)
        for settled in budget.done:
            team, stage, _ = settled.split("/")
            if not (root/team/(stage+".json")).is_file():
                raise RuntimeError("Missing framework delivery record for a paid wave. Stop before any new dispatch.")
        done = {r["id"] for r in read(root/"results.jsonl")}
        todo = [c for c in plan["cases"] if c["id"] not in done][:args.teams]
        async with httpx.AsyncClient(timeout=90, trust_env=False, event_hooks={"request":[before],"response":[after]}) as http:
            client = anthropic.AsyncAnthropic(api_key=key,base_url="https://api.anthropic.com",http_client=http,max_retries=0)
            for i in range(0,len(todo),args.parallel):
                results = await asyncio.gather(*(trial(root,client,budget,case) for case in todo[i:i+args.parallel]),
                                               return_exceptions=True)
                for result in results:
                    if isinstance(result,BaseException):
                        raise result
        print("Settled estimate",round(budget.spent,6),"held",sum(budget.held.values()),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live",action="store_true")
    parser.add_argument("--root",type=Path,default=Path(".swarm-lab/framework-main"))
    parser.add_argument("--resume",action="store_true")
    parser.add_argument("--teams",type=int)
    parser.add_argument("--parallel",type=int,choices=(1,2,3,4),default=2)
    asyncio.run(run(parser.parse_args()))
