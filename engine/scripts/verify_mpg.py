"""Independent optional NumPy check of saved Auto MPG results. No providers or agent code."""

import json
from pathlib import Path
import sys
import numpy as np

BASE = Path(__file__).resolve().parents[1] / "swarm_lab" / "experiments"


def verify(row, split, observed):
    def data(label):
        return np.genfromtxt(BASE / f"mpg_{label}.csv", delimiter=",", names=True)

    tr = data("train")
    sample = data(split)

    def design(d):
        cols = {k: d[k] for k in d.dtype.names}
        cols.update(
            us=d["origin"] == 1,
            japan=d["origin"] == 3,
            weight_sq=d["weight"] ** 2,
            inv_weight=1 / d["weight"],
            year_weight=d["year"] * d["weight"],
            horsepower=np.nan_to_num(
                d["horsepower"], nan=np.nanmedian(tr["horsepower"])
            ),
        )
        return np.column_stack([cols[key] for key in row["features"]])

    x = design(tr)

    def norm(a):
        return (a - x.mean(axis=0)) / x.std(axis=0)

    # Solve the augmented least-squares problem using SVD, independently of the runtime solver.
    y = tr["mpg"]
    penalty = np.sqrt(row["ridge"]) * np.eye(x.shape[1])
    coef, *_ = np.linalg.lstsq(
        np.vstack([norm(x), penalty]),
        np.r_[y - y.mean(), np.zeros(len(penalty))],
        rcond=None,
    )
    diff = norm(design(sample)) @ coef + y.mean() - sample["mpg"]
    radius = row["radius"]
    interval = 2 * radius + 20 * np.maximum(0, np.abs(diff) - radius).mean()
    by_year = [
        np.abs(diff[sample["year"] == key]).mean() for key in np.unique(sample["year"])
    ]
    for name, value in dict(
        objective=max(by_year) + interval / 10,
        mae=np.abs(diff).mean(),
        coverage=(np.abs(diff) <= radius).mean(),
        bias=diff.mean(),
        interval_score=interval,
    ).items():
        np.testing.assert_allclose(observed[name], value, atol=0.000051, rtol=0)


if __name__ == "__main__":
    for report in json.loads(Path(sys.argv[1]).read_text()):
        models = report["models"]
        if not models:
            continue
        for model in models:
            verify(model, "validation", model["validation"])
        test = report["test"]
        assert (
            test["agent"]
            == min(models, key=lambda r: (r["validation"]["objective"], r["agent"]))[
                "agent"
            ]
        )
        verify(models[0], "test", test)
        verify(
            dict(features=["weight", "year"], ridge=1, radius=7),
            "test",
            test["reference"],
        )
        print(
            report["id"],
            len(models),
            "validation entries, winner and reference verified",
        )
