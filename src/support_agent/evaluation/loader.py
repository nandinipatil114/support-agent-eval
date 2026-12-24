"""Load scenarios from YAML files under eval/scenarios/{dev,test}/."""

from pathlib import Path
from typing import Any, get_args

import yaml
from pydantic import ValidationError

from support_agent.config import PROJECT_ROOT
from support_agent.evaluation.scenario import Scenario, Split

SCENARIOS_DIR = PROJECT_ROOT / "eval" / "scenarios"
_SPLITS = set(get_args(Split))


class ScenarioLoadError(ValueError):
    """A scenario file is malformed, misplaced or duplicates another scenario."""


def load_scenarios(root: Path = SCENARIOS_DIR, split: str | None = None) -> list[Scenario]:
    """Load every ``*.yaml`` file under ``root``, optionally keeping only one split.

    Each file holds a YAML list of scenarios. The folder (dev/ or test/) must match
    each scenario's ``split`` field, which prevents tuning on held-out scenarios by accident.
    """
    scenarios: list[Scenario] = []
    seen: dict[str, Path] = {}

    for path in sorted(root.rglob("*.yaml")):
        parts = path.relative_to(root).parts
        if len(parts) < 2 or parts[0] not in _SPLITS:
            raise ScenarioLoadError(f"{path}: scenario files must live in a 'dev' or 'test' folder")
        folder_split = parts[0]

        try:
            raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise ScenarioLoadError(f"{path}: invalid YAML: {exc}") from exc
        if not isinstance(raw, list):
            raise ScenarioLoadError(f"{path}: top level must be a list of scenarios")

        for index, item in enumerate(raw):
            try:
                scenario = Scenario.model_validate(item)
            except ValidationError as exc:
                raise ScenarioLoadError(f"{path} (item {index}): {exc}") from exc
            if scenario.split != folder_split:
                raise ScenarioLoadError(
                    f"{path}: scenario {scenario.id!r} says split={scenario.split!r} "
                    f"but lives in the {folder_split!r} folder"
                )
            if scenario.id in seen:
                raise ScenarioLoadError(
                    f"duplicate scenario id {scenario.id!r} in {path} and {seen[scenario.id]}"
                )
            seen[scenario.id] = path
            scenarios.append(scenario)

    if split is not None:
        scenarios = [s for s in scenarios if s.split == split]
    return scenarios
