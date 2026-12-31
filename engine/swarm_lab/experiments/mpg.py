"""UCI Auto MPG. Training and validation data are available in each private workspace."""

import csv
from dataclasses import replace
import json
from functools import lru_cache
from math import sqrt
from pathlib import Path
from statistics import mean, median

from swarm_lab.experiments.swarm_studies import StudySpec, SwarmStudyPlugin, _obs
from swarm_lab.harness.kit import ToolSpec
from swarm_lab.harness.contributions import ContributionRule
from swarm_lab.harness.review_policy import ReviewPolicy

FEATURES = "weight cylinders displacement horsepower acceleration year us japan inv_weight weight_sq year_weight".split()
BRIEF = (
    "Predict fuel economy (mpg) for later cars. Beat weight + year ridge 1, radius 7. Predict a point and a symmetric 90% interval. Minimize worst annual mean absolute error (MAE) plus 0.1 times mean interval score. Interval score = full width + 20 times distance outside the interval. Choose radius (half width, 1 to 15 mpg) and justify coverage vs sharpness. Check temporal drift. "
    "Use mpg_data with empty args to get train.csv (1970-78) and validation.csv (1979-80) privately. "
    "Use Python standard library in private scope to investigate. The test years 1981-82 stay hidden. "
    "Use fit_mpg with features (a list) and radius and ridge (0.01, 0.1, 1, 10 or 100). It fits standardized linear "
    "regression using training means/scales and median horsepower imputation. Allowed features are "
    + ", ".join(FEATURES)
    + ". us and japan flag origins 1 and 3. inv_weight is reciprocal weight, "
    "weight_sq is weight squared, year_weight is year times weight. Compare alternatives with teammates. "
    "Each agent should publish a model with a reason grounded in validation. The runner ranks valid "
    "submissions by validation objective then agent ID. Only the first model is tested after the team finishes. "
    "Team deliverable also requires shared report.md with evidence, disagreements and limitations."
)
ROOT = Path(__file__).parent


@lru_cache(maxsize=3)
def rows(split):
    with (ROOT / f"mpg_{split}.csv").open() as stream:
        data = list(csv.DictReader(stream))
    return tuple({k: float(v) if v else None for k, v in row.items()} for row in data)


def dataset(*, workspace, agent_id, round_index, args, **_):
    if set(args) - {"scope"}:
        raise ValueError("Use empty args. Only train and validation are available.")
    files = {}
    for split in ("train", "validation"):
        path = split + ".csv"
        text = (ROOT / ("mpg_" + path)).read_text()
        if workspace.resolve(path).exists():
            if workspace.read(path, limit=0) != text:
                raise ValueError("Local copy has changed. Will not overwrite it.")
        else:
            workspace.write(path, text, agent_id=agent_id, round_index=round_index)
        files[path] = len(rows(split))
    return dict(
        files=files,
        columns=list(rows("train")[0]),
        missing="Blank horsepower",
        sample=rows("train")[0],
    )


def spec(args):
    radius = args.get("radius")
    if type(radius) not in (float, int) or not 1 <= radius <= 15:
        raise ValueError("Include numeric interval radius from 1 to 15 mpg.")
    fs, ridge = args.get("features"), args.get("ridge")
    if (
        not isinstance(fs, list)
        or not 1 <= len(fs) <= len(FEATURES)
        or not all(f in FEATURES for f in fs)
        or len(fs) != len(set(fs))
        or type(ridge) not in (float, int)
        or ridge not in (0.01, 0.1, 1, 10, 100)
    ):
        raise ValueError(
            "Use unique features from "
            + ", ".join(FEATURES)
            + " and numeric ridge 0.01, 0.1, 1, 10 or 100."
        )
    return tuple(sorted(fs)), ridge, radius


@lru_cache(maxsize=512)
def score(features, ridge, radius, split):
    train = rows("train")
    hp = median(r["horsepower"] for r in train if r["horsepower"] is not None)

    def design(r):
        w = r["weight"]
        x = dict(
            r,
            horsepower=r["horsepower"] if r["horsepower"] is not None else hp,
            us=int(r["origin"] == 1),
            japan=int(r["origin"] == 3),
            inv_weight=1 / w,
            weight_sq=w * w,
            year_weight=r["year"] * w,
        )
        return [x[f] for f in features]

    columns = list(zip(*map(design, train)))
    centers = [mean(col) for col in columns]
    scales = [sqrt(mean((v - m) ** 2 for v in col)) for col, m in zip(columns, centers)]

    def z(r):
        return [(v - m) / s for v, m, s in zip(design(r), centers, scales)]

    center = mean(r["mpg"] for r in train)
    target = [r["mpg"] - center for r in train]
    cols = list(zip(*map(z, train)))

    def dot(a, b):
        return sum(x * y for x, y in zip(a, b))

    # Positive ridge penalty makes the centered normal equations positive definite.
    mat = [
        [dot(a, b) + (ridge if i == j else 0) for j, b in enumerate(cols)]
        + [dot(a, target)]
        for i, a in enumerate(cols)
    ]
    for i, row in enumerate(mat):
        row[:] = [v / row[i] for v in row]
        for j, other in enumerate(mat):
            if i != j:
                other[:] = [v - other[i] * u for v, u in zip(other, row)]
    coef = [r[-1] for r in mat]
    sample = rows(split)
    errors = [center + dot(z(r), coef) - r["mpg"] for r in sample]
    baseline = median(r["mpg"] for r in train)
    yearly = {
        str(int(year)): mean(
            abs(e) for e, r in zip(errors, sample) if r["year"] == year
        )
        for year in sorted({r["year"] for r in sample})
    }
    interval = 2 * radius + 20 * mean(max(0, abs(e) - radius) for e in errors)
    return dict(
        objective=round(max(yearly.values()) + 0.1 * interval, 5),
        yearly_mae={k: round(v, 4) for k, v in yearly.items()},
        coverage=round(mean(abs(e) <= radius for e in errors), 5),
        interval_score=round(interval, 4),
        n=len(sample),
        mae=round(mean(map(abs, errors)), 5),
        bias=round(mean(errors), 5),
        baseline_mae=round(mean(abs(r["mpg"] - baseline) for r in sample), 5),
    )


def fit(*, args, **_):
    if set(args) - {"scope", "features", "ridge", "radius"}:
        raise ValueError("Only validation performance is available.")
    fs, ridge, radius = spec(args)
    return dict(
        features=fs,
        ridge=ridge,
        radius=radius,
        bias_definition="prediction minus actual in mpg. Negative means underprediction.",
        validation=score(fs, ridge, radius, "validation"),
        reference=score(("weight", "year"), 1, 7, "validation"),
    )


def parse_model(raw):
    data = json.loads(raw)
    if not isinstance(data, dict) or set(data) != {"features", "ridge", "radius", "reason"}:
        raise ValueError("Invalid model fields")
    fs, ridge, radius = spec(data)
    reason = data["reason"]
    if not isinstance(reason, str) or not 10 <= len(reason.strip()) <= 600:
        raise ValueError("Missing model rationale")
    return fs, ridge, radius, reason


SUBMISSION = ContributionRule(
    "models/{agent}.json", "fit_mpg",
    "If the fit is valid, use fs_write in shared scope now with your measured features, ridge, radius "
    "and reason. Negative findings count. You can revise after comparing evidence.",
    parse_model,
    family_label="feature sets", family=lambda params: params["features"],
    proposal=lambda data: (dict(features=sorted(data[0]), ridge=float(data[1]), radius=float(data[2])), data[3]),
    selected_actor=lambda obs: (obs.get("regression_test") or {}).get("agent"),
    trial_projection=lambda r: (
        dict(features=sorted(r["features"]), ridge=float(r["ridge"]), radius=float(r["radius"])),
        dict(validation_objective=r["validation"]["objective"]),
    ),
)


def candidates(space):
    models = [
        dict(agent=item["actor"], features=list(fs), ridge=ridge, radius=radius, reason=reason,
             validation=score(fs, ridge, radius, "validation"))
        for item, (fs, ridge, radius, reason) in SUBMISSION.submissions(space)
    ]
    return sorted(models, key=lambda m: (m["validation"]["objective"], m["agent"]))


class FuelEconomy(SwarmStudyPlugin):
    contribution_rule = SUBMISSION
    live_only = True
    turn_protocol = "actions"
    review_when_staged = True
    criteria = {"report.md": "Verify the validation leader, numerical comparisons, interval tradeoff, "
                "and drift limitations against public evidence. Test disputed claims with fit_mpg."}
    review_policy = ReviewPolicy(reviewers=2, require_revision=False)

    def __init__(self):
        super().__init__(
            StudySpec(
                "fuel_economy",
                "discovery",
                "Fuel economy",
                BRIEF,
                "report.md",
                10,
                (),
                replace(
                    _obs(
                        ("explore", "fit", "validate"),
                        "report.md",
                        ("mae", "validation"),
                    ),
                    artifact_kind="regression",
                ),
                "",
            )
        )

    def system_prompt(self, agent, config):
        return self.style_prompt(agent, config) + (
            f"\nSubmit your model by fs_write in shared scope at models/{agent.id}.json. "
            "Pass args.content as an object with exactly features, ridge, radius and reason (10-600 characters). "
            "Test at most three configurations before submitting. Use only measured scores. "
            "During assigned review or repair, pause model submission and follow the assignment."
        )

    def extra_tools(self):
        return (
            ToolSpec(
                "mpg_data",
                dataset,
                "private",
                "Install train.csv and validation.csv. Empty args.",
                effect="workspace",
            ),
            ToolSpec(
                "fit_mpg",
                fit,
                "private",
                "Fit a features list, numeric radius and ridge. Returns validation MAE and signed bias.",
                effect="local_read",
            ),
        )

    def mock_plan(self, *args, **kwargs):
        raise ValueError("Fuel economy requires live agents")

    def is_submission_path(self, path):
        return path == "report.md" or path.startswith("models/")

    def pending_contribution(self, space, agent_id):
        target = SUBMISSION.target(agent_id)
        item, _ = SUBMISSION.inspect(space.shared, agent_id, space.shared.last_write(target.path))
        return target if item["state"] != "submitted" else None

    def canonical_artifact(self, space):
        return {"text": space.shared.artifact(("report.md",))}

    @staticmethod
    def selection(model):
        return f"Selected {model['agent']} at {model['validation']['objective']:.5f}"

    def shared_progress(self, space, agent_id):
        models = candidates(space)
        if not models:
            return "No valid public models. Publish your own candidate before comparing submissions."
        lines = [
            "Public validation results, scored by the runner. Lower is better. No test data."
        ]
        for row in models[:10]:
            v = row["validation"]
            lines.append(
                f"{row['agent']} objective {v['objective']:.5f}, coverage {v['coverage']:.1%}, "
                f"bias {v['bias']:+.2f}, ridge {row['ridge']}, radius {row['radius']}, "
                + ", ".join(row["features"])
            )
        lines.append(
            "Negative bias means underprediction. Send corrections to the editor."
        )
        report = self.canonical_artifact(space)["text"] or ""
        version = space.shared.version("report.md")
        if not report:
            lines.append(
                "No report exists yet. The editor should publish a comparison now."
            )
        elif self.required_artifact_report(space)["ok"]:
            lines.append(
                "Report matches the current winner. Preserve it unless you find a substantive error."
            )
        elif space.seen_version(agent_id, "report.md") == version:
            lines.append(
                f"You already saw report.md v{version}. Do not read it again. "
                "Editor: revise it now using one short shared fs_write. Others: send evidence and pass."
            )
        else:
            lines.append(
                f"The selection is stale. The editor needs a single read of report.md v{version} before editing."
            )
        lines.append(
            "Compare at least two results. The required selection line in report.md is exactly "
            + self.selection(models[0])
        )
        return "\n".join(lines)

    def required_artifact_report(self, space):
        models = candidates(space)
        report = self.canonical_artifact(space)["text"] or ""
        if not models or len(report.strip()) < 100:
            return dict(
                ok=False,
                path="report.md",
                reason="missing",
                repair={"report.md": "Confirm a valid candidate and write a comparison of at least 100 characters."},
                detail=f"{len(models)} valid models. Need a model and report.md of at least 100 characters.",
            )
        selection = self.selection(models[0])
        lines = [
            line.strip()
            for line in report.splitlines()
            if line.strip().startswith("Selected a")
        ]
        if lines != [selection]:
            return dict(
                ok=False,
                path="report.md",
                reason="structure",
                repair={"report.md": "Correct the winner and reconcile the analysis. Use exactly " + selection},
                detail="Update the single selection line to match the validation leader: "
                + selection,
            )
        return dict(
            ok=True,
            path="report.md",
            reason=None,
            detail="Current selection recorded. Verify the narrative.",
        )

    def annotate_observation(self, space, observation):
        observation.update(
            regression_models=candidates(space),
            deck_markdown=self.canonical_artifact(space)["text"],
            deck_produced=self.required_artifact_report(space)["ok"],
        )

    def finalize_observation(self, observation, config):
        if models := observation.get("regression_models"):
            winner = models[0]
            observation["regression_test"] = dict(
                agent=winner["agent"],
                reference=score(("weight", "year"), 1, 7, "test"),
                **score(*spec(winner), "test"),
            )
            test = observation["regression_test"]
            observation["evaluation_evidence"] = dict(
                held_out=test, validation={m["agent"]: m["validation"] for m in models},
            )
            observation["objective_result"] = dict(
                name="Held-out prediction score", direction="lower",
                value=test["objective"], baseline=test["reference"]["objective"],
                passed=test["objective"] < test["reference"]["objective"],
            )
