#!/usr/bin/env python3
"""
Build integrated optimistic and pessimistic PrEP campaign files.

Optimistic:
    - Main eligibility: women aged 18-24, HIV-negative, >=1 partner
    - Adherence-risk alignment:
        higher adherence among women with >1 partner
    - High adherence-efficacy curve
    - Fast scale-up: 2024 -> target coverage in 2025

Pessimistic:
    - Main eligibility: women aged 18-24, HIV-negative, >=1 partner
    - Adherence-risk misalignment:
        lower adherence among women with >1 partner
    - Low adherence-efficacy curve
    - Slow scale-up: 2024 -> target coverage in 2031

The script assumes all input campaign JSON files are in INPUT_DIR.

It creates:
    OUTPUT_DIR/campaign_Nyanza_PrEP_202301_optimistic.json
    OUTPUT_DIR/campaign_Nyanza_PrEP_202301_pessimistic.json
    OUTPUT_DIR/composite_campaign_build_manifest.json
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import statistics
import sys
from bisect import bisect_left
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple


# -----------------------------------------------------------------------------
# Input campaign filenames
# -----------------------------------------------------------------------------

MAIN_CAMPAIGN = "campaign_Nyanza_PrEP_202301.json"

HIGH_EFFICACY_CAMPAIGN = (
    "campaign_Nyanza_PrEP_202301_eff_uncertainty_high.json"
)

LOW_EFFICACY_CAMPAIGN = (
    "campaign_Nyanza_PrEP_202301_eff_uncertainty_low.json"
)

FAST_SCALEUP_CAMPAIGN = "campaign_Nyanza_PrEP_202301_fast.json"

SLOW_SCALEUP_CAMPAIGN = "campaign_Nyanza_PrEP_202301_slow.json"

# Base campaign with high adherence assigned to women with >1 partner.
RISK_ALIGNED_CAMPAIGN = (
    "campaign_Nyanza_PrEP_202301_mult_parters_higher_adherence.json"
)

# Base campaign with lower adherence assigned to women with >1 partner.
RISK_MISALIGNED_CAMPAIGN = (
    "campaign_Nyanza_PrEP_202301_mult_parters_lower_adherence.json"
)

OPTIMISTIC_OUTPUT = "campaign_Nyanza_PrEP_202301_optimistic.json"
PESSIMISTIC_OUTPUT = "campaign_Nyanza_PrEP_202301_pessimistic.json"


# -----------------------------------------------------------------------------
# Generic JSON helpers
# -----------------------------------------------------------------------------

def load_json(path: Path) -> Dict[str, Any]:
    """Load a JSON file with a useful error message."""
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"Cannot find required input file: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Invalid JSON in {path} at line {exc.lineno}, column {exc.colno}: "
            f"{exc.msg}"
        ) from exc


def save_json(obj: Dict[str, Any], path: Path) -> None:
    """Write formatted JSON."""
    with path.open("w", encoding="utf-8") as handle:
        json.dump(obj, handle, indent=2)
        handle.write("\n")


def sha256_file(path: Path) -> str:
    """Return SHA256 hash of a file for the build manifest."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def walk_dicts(obj: Any) -> Iterable[Dict[str, Any]]:
    """Yield all dictionary objects nested within a JSON-like object."""
    if isinstance(obj, dict):
        yield obj
        for value in obj.values():
            yield from walk_dicts(value)
    elif isinstance(obj, list):
        for item in obj:
            yield from walk_dicts(item)


# -----------------------------------------------------------------------------
# Campaign component finding
# -----------------------------------------------------------------------------

def find_controlled_vaccines(campaign: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Find all ControlledVaccine configurations with an empirical waning effect.
    """
    vaccines = []

    for obj in walk_dicts(campaign):
        if (
            obj.get("class") == "ControlledVaccine"
            and isinstance(obj.get("Waning_Config"), dict)
            and obj["Waning_Config"].get("class") == "WaningEffectRandomEmpirical"
            and "Empirical_Distribution" in obj["Waning_Config"]
        ):
            vaccines.append(obj)

    return vaccines


def extract_single_empirical_distribution(
    campaign: Dict[str, Any],
    label: str
) -> List[float]:
    """
    Extract the one PrEP efficacy distribution from the standard main/high/low
    efficacy campaigns. These campaigns should have exactly one ControlledVaccine.
    """
    vaccines = find_controlled_vaccines(campaign)

    if len(vaccines) != 1:
        raise ValueError(
            f"{label}: expected exactly one ControlledVaccine with an empirical "
            f"distribution, found {len(vaccines)}."
        )

    distribution = vaccines[0]["Waning_Config"]["Empirical_Distribution"]

    if not isinstance(distribution, list) or len(distribution) == 0:
        raise ValueError(f"{label}: Empirical_Distribution is empty or invalid.")

    values = [float(value) for value in distribution]

    if any(not math.isfinite(value) for value in values):
        raise ValueError(f"{label}: Empirical_Distribution contains non-finite values.")

    return values


def find_prEP_scale_maps(campaign: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Find rollout Time_Value_Map objects marked as PrEP scale-up maps.

    Existing campaigns identify the map using:
        Values__KP__PrEP_Scale_4_Values
    """
    maps = []

    for obj in walk_dicts(campaign):
        if (
            "Time_Value_Map" in obj
            and isinstance(obj["Time_Value_Map"], dict)
            and "Values__KP__PrEP_Scale_4_Values" in obj["Time_Value_Map"]
        ):
            maps.append(obj["Time_Value_Map"])

    return maps


def extract_single_prEP_scale_map(
    campaign: Dict[str, Any],
    label: str
) -> Dict[str, List[float]]:
    """Extract the single PrEP rollout schedule from a campaign."""
    maps = find_prEP_scale_maps(campaign)

    if len(maps) != 1:
        raise ValueError(
            f"{label}: expected exactly one marked PrEP Time_Value_Map; found "
            f"{len(maps)}."
        )

    scale_map = maps[0]

    if "Times" not in scale_map or "Values" not in scale_map:
        raise ValueError(f"{label}: PrEP scale map lacks Times or Values.")

    times = list(scale_map["Times"])
    values = list(scale_map["Values"])

    if len(times) != len(values):
        raise ValueError(
            f"{label}: scale-up Times and Values have unequal lengths."
        )

    if len(times) < 2:
        raise ValueError(
            f"{label}: scale-up schedule requires at least two time points."
        )

    return {
        "Times": times,
        "Values": values
    }


# -----------------------------------------------------------------------------
# Efficacy transformation
# -----------------------------------------------------------------------------

def rounded_key(value: float, digits: int = 12) -> float:
    """
    Normalize floating-point values to make equality matching robust across
    JSON serialization differences.
    """
    return round(float(value), digits)


def build_efficacy_transform(
    main_distribution: List[float],
    alternate_distribution: List[float],
    label: str
) -> Tuple[Dict[float, float], List[float], List[float]]:
    """
    Build a monotonic efficacy transformation from the main efficacy distribution
    to a high- or low-efficacy distribution.

    The main, high, and low campaigns contain the same empirical draws in the
    same order, with efficacy values changed according to the alternative
    adherence-efficacy curve.

    Returns:
      1. exact lookup by rounded main efficacy value;
      2. sorted input values for interpolation;
      3. corresponding sorted output values for interpolation.

    If a group-specific risk-alignment distribution exactly matches a main
    efficacy value, it receives the exact mapped high/low efficacy value.
    If not, it receives a monotonic piecewise-linear interpolation.
    """
    if len(main_distribution) != len(alternate_distribution):
        raise ValueError(
            f"{label}: main and alternate efficacy distributions have different "
            f"lengths ({len(main_distribution)} vs {len(alternate_distribution)})."
        )

    mapping_lists: Dict[float, List[float]] = {}

    for main_value, alternate_value in zip(main_distribution, alternate_distribution):
        key = rounded_key(main_value)
        mapping_lists.setdefault(key, []).append(float(alternate_value))

    exact_mapping: Dict[float, float] = {
        key: statistics.mean(values)
        for key, values in mapping_lists.items()
    }

    # Produce a sorted unique monotonic interpolation map.
    x_sorted = sorted(exact_mapping.keys())
    y_sorted = [exact_mapping[x] for x in x_sorted]

    if len(x_sorted) < 2:
        raise ValueError(
            f"{label}: insufficient unique efficacy values to construct transform."
        )

    # The efficacy transformation should be monotonic.
    if any(y_sorted[i] > y_sorted[i + 1] + 1e-10
           for i in range(len(y_sorted) - 1)):
        raise ValueError(
            f"{label}: alternate efficacy mapping is not monotonic. "
            "Do not use interpolation until this is investigated."
        )

    return exact_mapping, x_sorted, y_sorted


def interpolate_monotonic(
    x: float,
    x_values: List[float],
    y_values: List[float]
) -> float:
    """
    Piecewise-linear monotonic interpolation with no extrapolation beyond a
    tiny numerical tolerance.
    """
    tolerance = 1e-8

    if x < x_values[0] - tolerance or x > x_values[-1] + tolerance:
        raise ValueError(
            f"Cannot transform efficacy value {x:.12f}: it falls outside "
            f"the main efficacy distribution range "
            f"[{x_values[0]:.12f}, {x_values[-1]:.12f}]."
        )

    # Clip only negligible numerical differences at boundaries.
    if x <= x_values[0]:
        return y_values[0]

    if x >= x_values[-1]:
        return y_values[-1]

    right_index = bisect_left(x_values, x)

    if right_index < len(x_values) and math.isclose(
        x,
        x_values[right_index],
        abs_tol=1e-12,
        rel_tol=0.0
    ):
        return y_values[right_index]

    left_index = right_index - 1

    x0 = x_values[left_index]
    x1 = x_values[right_index]
    y0 = y_values[left_index]
    y1 = y_values[right_index]

    if math.isclose(x1, x0, abs_tol=1e-15):
        return y0

    fraction = (x - x0) / (x1 - x0)
    return y0 + fraction * (y1 - y0)


def transform_distribution(
    distribution: List[float],
    exact_mapping: Dict[float, float],
    x_values: List[float],
    y_values: List[float],
    label: str
) -> Tuple[List[float], Dict[str, int]]:
    """
    Transform a group-specific efficacy distribution using an exact mapping
    where possible and interpolation otherwise.
    """
    transformed = []
    exact_matches = 0
    interpolated_matches = 0

    for value in distribution:
        value = float(value)
        key = rounded_key(value)

        if key in exact_mapping:
            transformed.append(exact_mapping[key])
            exact_matches += 1
        else:
            transformed.append(
                interpolate_monotonic(value, x_values, y_values)
            )
            interpolated_matches += 1

    if any(value < -1e-12 or value > 1 + 1e-12 for value in transformed):
        raise ValueError(
            f"{label}: transformed efficacy distribution contains values outside [0, 1]."
        )

    return transformed, {
        "n_values": len(transformed),
        "exact_matches": exact_matches,
        "interpolated_matches": interpolated_matches
    }


# -----------------------------------------------------------------------------
# Composite construction
# -----------------------------------------------------------------------------

def set_scaleup_schedule(
    campaign: Dict[str, Any],
    schedule: Dict[str, List[float]],
    label: str
) -> None:
    """
    Replace the PrEP scale-up schedule in every marked PrEP rollout map.

    Risk-aligned and risk-misaligned campaigns have two maps:
      - high-risk PrEP pathway
      - low-risk PrEP pathway

    Both must receive the same timing/coverage schedule.
    """
    maps = find_prEP_scale_maps(campaign)

    if len(maps) < 1:
        raise ValueError(
            f"{label}: expected at least one marked PrEP scale-up map; found none."
        )

    for scale_map in maps:
        scale_map["Times"] = copy.deepcopy(schedule["Times"])
        scale_map["Values"] = copy.deepcopy(schedule["Values"])


def replace_group_efficacy_distributions(
    campaign: Dict[str, Any],
    exact_mapping: Dict[float, float],
    x_values: List[float],
    y_values: List[float],
    label: str
) -> List[Dict[str, Any]]:
    """
    Replace all ControlledVaccine empirical distributions in a risk-alignment
    campaign with their high- or low-efficacy transformed equivalents.

    There should be exactly two such distributions:
      - >1 partners group
      - exactly 1 partner group
    """
    vaccines = find_controlled_vaccines(campaign)

    if len(vaccines) != 2:
        raise ValueError(
            f"{label}: expected two group-specific ControlledVaccine "
            f"interventions, found {len(vaccines)}."
        )

    summaries = []

    for index, vaccine in enumerate(vaccines, start=1):
        original = [
            float(value)
            for value in vaccine["Waning_Config"]["Empirical_Distribution"]
        ]

        updated, match_summary = transform_distribution(
            distribution=original,
            exact_mapping=exact_mapping,
            x_values=x_values,
            y_values=y_values,
            label=f"{label}, PrEP group {index}"
        )

        vaccine["Waning_Config"]["Empirical_Distribution"] = updated

        summaries.append({
            "group_index": index,
            "box_duration_days": vaccine["Waning_Config"].get("Box_Duration"),
            "original_mean_efficacy": statistics.mean(original),
            "updated_mean_efficacy": statistics.mean(updated),
            "original_min_efficacy": min(original),
            "original_max_efficacy": max(original),
            "updated_min_efficacy": min(updated),
            "updated_max_efficacy": max(updated),
            **match_summary
        })

    return summaries


def validate_composite_campaign(
    campaign: Dict[str, Any],
    scenario_name: str
) -> Dict[str, Any]:
    """Perform basic checks and return metadata for the build manifest."""

    vaccines = find_controlled_vaccines(campaign)
    scale_maps = find_prEP_scale_maps(campaign)

    if len(vaccines) != 2:
        raise ValueError(
            f"{scenario_name}: expected 2 group-specific PrEP vaccine "
            f"interventions; found {len(vaccines)}."
        )

    if len(scale_maps) != 2:
        raise ValueError(
            f"{scenario_name}: expected 2 marked PrEP rollout schedules "
            f"(high-risk and low-risk pathways); found {len(scale_maps)}."
        )

    distributions = [
        vaccine["Waning_Config"]["Empirical_Distribution"]
        for vaccine in vaccines
    ]

    for group_number, values in enumerate(distributions, start=1):
        if not values:
            raise ValueError(
                f"{scenario_name}: group {group_number} has an empty efficacy distribution."
            )

        if any(
            (not isinstance(value, (float, int)))
            or (not math.isfinite(float(value)))
            or float(value) < 0
            or float(value) > 1
            for value in values
        ):
            raise ValueError(
                f"{scenario_name}: invalid efficacy value in group {group_number}."
            )

    scaleup_times = [this_map["Times"] for this_map in scale_maps]
    scaleup_values = [this_map["Values"] for this_map in scale_maps]

    # Both risk-group pathways should use the identical program scale-up.
    if scaleup_times[0] != scaleup_times[1]:
        raise ValueError(
            f"{scenario_name}: high- and low-risk PrEP pathways have different "
            "scale-up timing."
        )

    if scaleup_values[0] != scaleup_values[1]:
        raise ValueError(
            f"{scenario_name}: high- and low-risk PrEP pathways have different "
            "scale-up target values."
        )

    return {
        "campaign_name": campaign.get("Campaign_Name"),
        "n_group_specific_prep_interventions": len(vaccines),
        "n_prep_scaleup_maps": len(scale_maps),
        "scaleup_times": scaleup_times[0],
        "scaleup_values_template": scaleup_values[0],
        "group_distribution_lengths": [
            len(distribution) for distribution in distributions
        ],
        "group_distribution_means": [
            statistics.mean(float(value) for value in distribution)
            for distribution in distributions
        ],
        "group_box_durations": [
            vaccine["Waning_Config"].get("Box_Duration")
            for vaccine in vaccines
        ],
    }


def build_composite(
    base_campaign: Dict[str, Any],
    scaleup_schedule: Dict[str, List[float]],
    exact_mapping: Dict[float, float],
    x_values: List[float],
    y_values: List[float],
    scenario_name: str
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], Dict[str, Any]]:
    """Create one complete composite campaign."""
    composite = copy.deepcopy(base_campaign)

    composite["Campaign_Name"] = (
        f"Nyanza PrEP integrated {scenario_name} scenario"
    )

    group_summaries = replace_group_efficacy_distributions(
        campaign=composite,
        exact_mapping=exact_mapping,
        x_values=x_values,
        y_values=y_values,
        label=scenario_name
    )

    set_scaleup_schedule(
        campaign=composite,
        schedule=scaleup_schedule,
        label=scenario_name
    )

    validation = validate_composite_campaign(
        campaign=composite,
        scenario_name=scenario_name
    )

    return composite, group_summaries, validation


# -----------------------------------------------------------------------------
# Main program
# -----------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Create optimistic and pessimistic composite PrEP campaign JSON files."
        )
    )

    parser.add_argument(
        "--input-dir",
        default=".",
        help=(
            "Directory containing the campaign JSON files "
            "(default: current directory)."
        )
    )

    parser.add_argument(
        "--output-dir",
        default="./composite_campaigns",
        help=(
            "Directory in which composite campaigns will be written "
            "(default: ./composite_campaigns)."
        )
    )

    args = parser.parse_args()

    input_dir = Path(args.input_dir).resolve()
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    required_filenames = [
        MAIN_CAMPAIGN,
        HIGH_EFFICACY_CAMPAIGN,
        LOW_EFFICACY_CAMPAIGN,
        FAST_SCALEUP_CAMPAIGN,
        SLOW_SCALEUP_CAMPAIGN,
        RISK_ALIGNED_CAMPAIGN,
        RISK_MISALIGNED_CAMPAIGN
    ]

    for filename in required_filenames:
        file_path = input_dir / filename
        if not file_path.exists():
            raise FileNotFoundError(
                f"Required campaign file not found:\n  {file_path}"
            )

    print("Loading campaign files...")

    main_campaign = load_json(input_dir / MAIN_CAMPAIGN)
    high_eff_campaign = load_json(input_dir / HIGH_EFFICACY_CAMPAIGN)
    low_eff_campaign = load_json(input_dir / LOW_EFFICACY_CAMPAIGN)
    fast_campaign = load_json(input_dir / FAST_SCALEUP_CAMPAIGN)
    slow_campaign = load_json(input_dir / SLOW_SCALEUP_CAMPAIGN)
    aligned_campaign = load_json(input_dir / RISK_ALIGNED_CAMPAIGN)
    misaligned_campaign = load_json(input_dir / RISK_MISALIGNED_CAMPAIGN)

    # Obtain baseline/main efficacy values and their high/low counterparts.
    main_distribution = extract_single_empirical_distribution(
        main_campaign,
        "Main campaign"
    )

    high_distribution = extract_single_empirical_distribution(
        high_eff_campaign,
        "High-efficacy campaign"
    )

    low_distribution = extract_single_empirical_distribution(
        low_eff_campaign,
        "Low-efficacy campaign"
    )

    # Construct mappings:
    # main efficacy -> high efficacy
    high_exact_map, high_x, high_y = build_efficacy_transform(
        main_distribution=main_distribution,
        alternate_distribution=high_distribution,
        label="High-efficacy transformation"
    )

    # main efficacy -> low efficacy
    low_exact_map, low_x, low_y = build_efficacy_transform(
        main_distribution=main_distribution,
        alternate_distribution=low_distribution,
        label="Low-efficacy transformation"
    )

    # Obtain the actual rollout schedules from supplied fast/slow campaigns.
    fast_schedule = extract_single_prEP_scale_map(
        fast_campaign,
        "Fast scale-up campaign"
    )

    slow_schedule = extract_single_prEP_scale_map(
        slow_campaign,
        "Slow scale-up campaign"
    )

    print("\nConstructing optimistic campaign:")
    print("  Base: risk-aligned adherence")
    print("  Efficacy: high")
    print("  Scale-up:", fast_schedule)

    optimistic, optimistic_groups, optimistic_validation = build_composite(
        base_campaign=aligned_campaign,
        scaleup_schedule=fast_schedule,
        exact_mapping=high_exact_map,
        x_values=high_x,
        y_values=high_y,
        scenario_name="optimistic"
    )

    print("\nConstructing pessimistic campaign:")
    print("  Base: risk-misaligned adherence")
    print("  Efficacy: low")
    print("  Scale-up:", slow_schedule)

    pessimistic, pessimistic_groups, pessimistic_validation = build_composite(
        base_campaign=misaligned_campaign,
        scaleup_schedule=slow_schedule,
        exact_mapping=low_exact_map,
        x_values=low_x,
        y_values=low_y,
        scenario_name="pessimistic"
    )

    optimistic_file = output_dir / OPTIMISTIC_OUTPUT
    pessimistic_file = output_dir / PESSIMISTIC_OUTPUT

    save_json(optimistic, optimistic_file)
    save_json(pessimistic, pessimistic_file)

    input_file_hashes = {
        filename: sha256_file(input_dir / filename)
        for filename in required_filenames
    }

    manifest = {
        "description": (
            "Integrated PrEP scenarios constructed from existing campaign files."
        ),
        "scenarios": {
            "optimistic": {
                "adherence_risk_base_campaign": RISK_ALIGNED_CAMPAIGN,
                "efficacy_mapping_campaign": HIGH_EFFICACY_CAMPAIGN,
                "scaleup_campaign": FAST_SCALEUP_CAMPAIGN,
                "output_file": OPTIMISTIC_OUTPUT,
                "group_transformation_summary": optimistic_groups,
                "validation": optimistic_validation
            },
            "pessimistic": {
                "adherence_risk_base_campaign": RISK_MISALIGNED_CAMPAIGN,
                "efficacy_mapping_campaign": LOW_EFFICACY_CAMPAIGN,
                "scaleup_campaign": SLOW_SCALEUP_CAMPAIGN,
                "output_file": PESSIMISTIC_OUTPUT,
                "group_transformation_summary": pessimistic_groups,
                "validation": pessimistic_validation
            }
        },
        "input_file_sha256": input_file_hashes,
        "important_note": (
            "The output campaigns retain 0.5 as the template scale-up target, "
            "copied from the supplied fast/slow campaigns. When generating "
            "individual simulation scenarios, replace the nonzero scale-up "
            "values with each desired PrEP coverage target."
        )
    }

    manifest_file = output_dir / "composite_campaign_build_manifest.json"
    save_json(manifest, manifest_file)

    print("\nSuccessfully wrote:")
    print(f"  {optimistic_file}")
    print(f"  {pessimistic_file}")
    print(f"  {manifest_file}")

    print("\nValidation summary:")
    print(json.dumps(
        {
            "optimistic": optimistic_validation,
            "pessimistic": pessimistic_validation
        },
        indent=2
    ))

    print(
        "\nIMPORTANT: The generated campaigns retain the 50% template "
        "coverage value from the source fast/slow campaigns. In your usual "
        "campaign-instantiation workflow, replace all nonzero PrEP scale-up "
        "values with each requested target coverage (e.g., 0.05, 0.10, ..., 1.00)."
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"\nERROR: {exc}", file=sys.stderr)
        sys.exit(1)