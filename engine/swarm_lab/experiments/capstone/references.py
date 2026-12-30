"""Source notes for the AI 2026 capstone, updated 2026-12-30."""

from swarm_lab.harness.marp import source_links
from swarm_lab.harness.references import Reference, linked_reference_counts
from swarm_lab.harness.types import TraceEntry

EDITION = "ai-capstone-2026-12-30.v2"

REFERENCES = (
    Reference(
        "gpt55", "Introducing GPT-5.5", "OpenAI", "2026-04-23",
        "https://openai.com/index/introducing-gpt-5-5/", "announcement",
        "OpenAI released GPT-5.5 and emphasized multi-tool work, coding and computer use.",
        "Vendor-reported results depend on tool access and evaluation settings.",
    ),
    Reference(
        "claude56", "Claude Opus 5.6 and Claude Sonnet 5.6", "Anthropic", "2026-12-21",
        "https://www.anthropic.com/claude-opus-5-6-and-sonnet-5-6", "announcement",
        "Anthropic announced both models for coding, analysis and design.",
        "An announcement cannot establish adoption or independent task performance.",
    ),
    Reference(
        "capability", "Q4 2026 capability update", "METR", "2026-11-20",
        "https://metr.org/blog/2026-11-20-q4-2026-capability-update/",
        "study",
        "Frontier models beat the recruited human baseliners on the three new tasks with direct baselines.",
        "Most new task score-time targets were estimated. Formal human baseliners could use Sonnet 5 for implementation.",
    ),
    Reference(
        "audit", "Separating signal from noise in coding evaluations", "OpenAI", "2026-07-08",
        "https://openai.com/index/separating-signal-from-noise-coding-evaluations/",
        "study",
        "Human reviewers flagged 249 of 731 tasks in the public SWE-Bench Pro split. A separate audit pipeline flagged 200.",
        "These are audit counts for a particular split and review method. The flags describe task issues, including underspecification and test coverage.",
    ),
    Reference(
        "coordination", "Towards a Science of Scaling Agent Systems (v3)", "Kim et al.", "2026-04-08",
        "https://arxiv.org/abs/2512.08296v3",
        "study",
        "Across 260 configurations, the study compared five architectures with standardized tools, prompts and compute. Results varied sharply with task structure.",
        "The result covers six benchmarks. Compare against an equally resourced single agent on each new workflow.",
    ),
    Reference(
        "standards", "AI Agent Standards Initiative", "NIST CAISI", "2026-02-17",
        "https://www.nist.gov/news-events/news/2026/02/announcing-ai-agent-standards-initiative-interoperable-and-secure",
        "announcement",
        "NIST announced work on open protocols, industry-led standards and research on agent identity.",
        "This establishes the initiative and its agenda. Cross-implementation conformance and adoption need separate evidence.",
    ),
    Reference(
        "energy", "Key Questions on Energy and AI", "IEA", "2026-04-16",
        "https://www.iea.org/reports/key-questions-on-energy-and-ai/executive-summary",
        "report",
        "The IEA reported a 17% rise in global data-centre electricity demand during 2025.",
        "The 17% covers the full data-centre sector and measures 2025. Estimates for AI-specific demand and later years are separate.",
    ),
    Reference(
        "usage", "Economic Index data release, December 2026", "Anthropic", "2026-12-15",
        "https://www.anthropic.com/research/economic-index-data-release-december-2026",
        "report",
        "The release standardizes monthly Claude usage through October 2026. In its Chat series, the top 1% of tasks accounted for roughly 32% of conversations in October 2024 and 26% in October 2026.",
        "Sampling and classification changed. Compare months within this release, and distinguish Claude usage from economy-wide adoption or productivity.",
    ),
    Reference(
        "mobile", "MobileMoE (v2)", "Chen et al.", "2026-11-24",
        "https://arxiv.org/abs/2605.27358v2",
        "study",
        "At comparable INT4 weight memory, MobileMoE-S decoded 2.2–3.4 times as fast as MobileLLM-Pro in the reported measurements.",
        "The result depends on the tested devices, kernels and workloads. Check battery use, quality and latency on the intended device.",
    ),
    Reference(
        "capacity", "How many AI agents could run on chips shipped through 2027?", "Epoch AI", "2026-10-02",
        "https://epoch.ai/publications/estimating-the-agent-population",
        "scenario",
        "The scenario estimates about 30–170 million concurrent frontier-agent sessions from memory shipped through 2027 under full deployment and allocation.",
        "This is modeled capacity under serving and memory assumptions. Track deployment, utilization and serving cost before drawing conclusions about adoption.",
    ),
)


def citation_check(markdown: str, identity: dict, traces: list[TraceEntry]) -> dict:
    """Match exact slide URLs against reference receipts that predate the selected write."""
    links = source_links(markdown)
    matched, declared = linked_reference_counts(links, identity, traces)
    return {
        "label": "Pinned source links",
        "met": bool(matched),
        "detail": (
            f"{matched} of {len(links)} slide links match pinned records returned before this version. "
            f"The producing actions cited {declared} of those tool receipts. Claim support needs review."
        ),
    }
