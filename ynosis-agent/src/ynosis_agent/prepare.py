"""登録直前の parsed 整形（Web UI の mg 換算に相当）。"""

from __future__ import annotations


def prepare_parsed_for_save(parsed: dict) -> dict:
    """dissolved_material の mg 換算と、登録に不要なキーの除去。"""
    out = dict(parsed)
    unit = out.get("dissolved_material_unit") or "mg"
    dm = out.get("dissolved_material")
    if isinstance(dm, (int, float)):
        if unit == "g":
            out["dissolved_material"] = round(float(dm) * 1000, 1)
        else:
            out["dissolved_material"] = round(float(dm), 1)
    out.pop("dissolved_material_unit", None)
    radon_unit = out.get("radon_unit")
    radon = out.get("radon")
    if radon_unit == "unknown":
        out.pop("radon", None)
    elif isinstance(radon, (int, float)) and radon_unit == "me":
        out["radon"] = round(float(radon) * (30.0 / 8.25), 2)
    out.pop("radon_unit", None)
    out.pop("radon_unit_printed", None)
    out.pop("dissolved_material_printed", None)
    for key in (
        "is_composition_table",
        "ion_total_warnings",
        "bisulfate_keyword_detected",
        "metasilicate_ion_keyword_detected",
        "metaborate_ion_keyword_detected",
        "trace_quantified_detected",
        "name",
        "address",
        "prefecture",
    ):
        out.pop(key, None)
    return out
