"""Validated, portable settings for the classical image-processing pipeline."""

import math


# name, label, minimum, maximum, default
SETTING_FIELDS = (
    ("classic_roi_left", "ROI links (%)", 0, 100, 47.0),
    ("classic_roi_top", "ROI oben (%)", 0, 100, 0.0),
    ("classic_roi_right", "ROI rechts (%)", 0, 100, 72.0),
    ("classic_roi_bottom", "ROI unten (%)", 0, 100, 100.0),
    ("classic_bright_min", "Helligkeit mindestens", 0, 255, 145),
    ("classic_saturation_max", "Saettigung maximal", 0, 255, 95),
    ("classic_min_area", "Flaeche mindestens (px²)", 1, 10000000, 40),
    ("classic_max_area", "Flaeche maximal (px²)", 1, 10000000, 3000),
    ("classic_hue_min", "Farbton mindestens (0–179)", 0, 179, 0),
    ("classic_hue_max", "Farbton maximal (0–179)", 0, 179, 179),
    ("classic_saturation_min", "Saettigung mindestens", 0, 255, 0),
    ("classic_max_aspect", "Seitenverhaeltnis maximal", 0.18, 20, 3.2),
    ("classic_refine_hull", "Rumpf lokal schaetzen (Versuch: 0/1)", 0, 1, 0),
)

# Existing version-1 white-object profiles keep their original behaviour.
OPTIONAL_FIELDS = {"classic_hue_min", "classic_hue_max", "classic_saturation_min", "classic_max_aspect", "classic_refine_hull"}


def settings_from_args(args):
    return {name: getattr(args, name) for name, *_ in SETTING_FIELDS}


def validate_settings(values):
    if not isinstance(values, dict):
        raise ValueError("Die Parameter muessen ein JSON-Objekt sein.")
    result = {}
    for name, label, minimum, maximum, default in SETTING_FIELDS:
        value = values.get(name, default) if name in OPTIONAL_FIELDS else values.get(name)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{label}: numerischer Wert fehlt.")
        if not math.isfinite(value) or not minimum <= value <= maximum:
            raise ValueError(f"{label}: Wert muss zwischen {minimum} und {maximum} liegen.")
        if isinstance(default, int) and int(value) != value:
            raise ValueError(f"{label}: ganze Zahl erforderlich.")
        result[name] = int(value) if isinstance(default, int) else float(value)
    if result["classic_roi_left"] >= result["classic_roi_right"]:
        raise ValueError("ROI links muss kleiner als ROI rechts sein.")
    if result["classic_roi_top"] >= result["classic_roi_bottom"]:
        raise ValueError("ROI oben muss kleiner als ROI unten sein.")
    if result["classic_min_area"] > result["classic_max_area"]:
        raise ValueError("Minimale Flaeche darf die maximale Flaeche nicht uebersteigen.")
    if result["classic_hue_min"] > result["classic_hue_max"]:
        raise ValueError("Minimaler Farbton darf den maximalen nicht uebersteigen.")
    if result["classic_saturation_min"] > result["classic_saturation_max"]:
        raise ValueError("Minimale Saettigung darf die maximale nicht uebersteigen.")
    return result
