"""Offline wheel check. Copy this file outside the source tree and run python -I verify_install.py."""
from importlib.metadata import version
from importlib.resources import files

from swarm_lab.sdk import preview, register_document

package = files("swarm_lab.experiments")
for split, rows in {"train": 280, "validation": 58, "test": 60}.items():
    if len(package.joinpath(f"mpg_{split}.csv").read_text().splitlines()) != rows + 1:
        raise RuntimeError(f"Invalid {split} data")
for asset in ["planner.css", "planner.js"]:
    if not package.joinpath("planner", asset).read_bytes():
        raise RuntimeError(f"Missing {asset}")

study = register_document("installation_check", goal="Write an agenda", output="agenda.md")
for key in (study, "fuel_economy"):
    plan = preview(experiment=key, provider="mistral", model="mistral-5-0-flash", budget_usd=0.10)
    if plan["config"]["experiment"] != key or plan["budget_usd"] != 0.10:
        raise RuntimeError(f"Unexpected configuration for {key}")
print("Offline installation checks passed", version("swarm-lab-engine"))
