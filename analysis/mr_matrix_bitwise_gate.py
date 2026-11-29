#!/usr/bin/env python3
"""Gate C0–C4 bitwise comparison and verification helper (Blueprint §6.2).

Compares ROOT TTrees (or in-memory branch mappings) branch-by-branch with exact
0-ULP (`max |Delta| == 0.0`, NaN-mask identity, exact entry counts and vector
lengths) for:
  - Gate C0: `mr/geo-rotation` (`GeometryRotation=False`) vs `base_9efc808c`
    -> 0 exceptions, `max |Delta| == 0.0`
  - Gate C1: `mr/vetonu-reduced-charge` vs `base_9efc808c` (non-reduced-charge
    branches 0-ULP) + Ben reference parity (`|Delta Q_red| < 0.01 pC >= 98.1%`
    and 0 divergence in `< 30 pC` signal region)
  - Gate C2: `mr/integration` (all defaults OFF) vs `base_9efc808c`
    -> `CKFTrackCollection*` 0-ULP, with explicit allowlist limited strictly to
    the 4 documented bug-fix categories (real-data writer crash guard,
    `seed_nr`/`rMax_fit`/hadron charge fix, POCA OOB guard, CaloNu blinding)
  - Gate C3: `mr/integration` (`stage09_recommended`) vs frozen backup `d0143aff`
    -> `max |Delta| == 0.0`
  - Gate C4: `matrix_tracking_runner.py` (multi-instance single-pass) vs
    `--single-arm` -> `max |Delta| == 0.0` across tracks, states, seeds
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

# Gate C1: branches explicitly added/modified by MR3 Reduced VetoNu Charge
GATE_C1_REDUCED_CHARGE_BRANCHES: frozenset[str] = frozenset(
    {
        "VetoNu_reduced_charge",
        "VetoNu0_reduced_charge",
        "VetoNu1_reduced_charge",
        "VetoNu_reduced_charge_status",
        "VetoNu_reduced_charge_timing_source",
        "VetoNu_reduced_charge_tref",
        "VetoNu_reduced_charge_n_secondary",
    }
)

# Gate C2: strictly limited allowlist for documented MR4a/4b/4c/4d bug fixes
GATE_C2_BUGFIX_ALLOWLIST: frozenset[str] = frozenset(
    {
        "seed_nr",
        "rMax_smt",
        "rMax_fit",
        "rMax_unb",
        "t_charge",
        "POCA_x",
        "POCA_y",
        "POCA_z",
        "POCA_dist",
        "Blinded",
        "isBlinded",
    }
)


def _is_string_like(obj: Any) -> bool:
    if isinstance(obj, (str, bytes)):
        return True
    cls_name = type(obj).__name__
    return cls_name in ("string", "TString", "basic_string<char>")


def _flatten_typed(values: Any) -> tuple[list[Any], Any, str]:
    """Flatten scalar or arbitrarily nested jagged values preserving exact int/str/float types.

    Returns `(flat_list, shape_tree, kind)` where `kind` is one of:
      - `"empty"`
      - `"int"`   (exact Python arbitrary-precision int / bool; avoids float64 2^53 truncation!)
      - `"str"`   (exact string comparison for std::string / TString branches)
      - `"float"` (IEEE-754 float64 comparison with NaN/Inf parity)
    """
    flat: list[Any] = []
    seen_str = False
    seen_float = False
    seen_int = False

    def _walk(obj: Any) -> Any:
        nonlocal seen_str, seen_float, seen_int
        if _is_string_like(obj):
            seen_str = True
            flat.append(obj.decode("utf-8", errors="replace") if isinstance(obj, bytes) else str(obj))
            return 1
        if isinstance(obj, (list, tuple, np.ndarray)):
            return [_walk(x) for x in obj]
        if isinstance(obj, (bool, int, np.integer)):
            seen_int = True
            flat.append(int(obj))
            return 1
        seen_float = True
        flat.append(float(obj))
        return 1

    shape_tree = _walk(list(values))
    if not flat:
        return flat, shape_tree, "empty"
    if seen_str:
        return [str(x) for x in flat], shape_tree, "str"
    if seen_int and not seen_float:
        return flat, shape_tree, "int"
    return [float(x) for x in flat], shape_tree, "float"


def compare_branch_values(
    ref_vals: Any,
    test_vals: Any,
    *,
    tol: float = 0.0,
) -> dict[str, Any]:
    """Compare one branch's values between reference and test with exact 64-bit int, string, and float+NaN parity."""
    ref_flat, ref_shape, ref_kind = _flatten_typed(ref_vals)
    test_flat, test_shape, test_kind = _flatten_typed(test_vals)

    if ref_shape != test_shape:
        return {
            "passed": False,
            "reason": "jagged_length_mismatch",
            "value_kind": ref_kind,
            "n_elements_ref": len(ref_flat),
            "n_elements_test": len(test_flat),
            "max_abs_diff": None,
            "n_diff": None,
        }
    if len(ref_flat) != len(test_flat):
        return {
            "passed": False,
            "reason": "size_mismatch",
            "value_kind": ref_kind,
            "n_elements_ref": len(ref_flat),
            "n_elements_test": len(test_flat),
            "max_abs_diff": None,
            "n_diff": None,
        }
    if not ref_flat:
        return {
            "passed": True,
            "reason": "ok_empty",
            "value_kind": "empty",
            "n_elements_ref": 0,
            "n_elements_test": 0,
            "max_abs_diff": 0.0,
            "n_diff": 0,
        }

    # Exact string comparison (std::string / TString branches)
    if ref_kind == "str" or test_kind == "str":
        n_diff = sum(1 for a, b in zip(ref_flat, test_flat) if str(a) != str(b))
        return {
            "passed": n_diff == 0,
            "reason": "ok" if n_diff == 0 else "string_mismatch",
            "value_kind": "str",
            "n_elements_ref": len(ref_flat),
            "n_elements_test": len(test_flat),
            "max_abs_diff": 0.0 if n_diff == 0 else None,
            "n_diff": int(n_diff),
        }

    # Exact arbitrary-precision integer comparison (preserves full 64-bit uint64_t / int64_t!)
    if ref_kind == "int" and test_kind == "int":
        max_abs_int = 0
        n_diff = 0
        for a, b in zip(ref_flat, test_flat):
            d = abs(a - b)
            if d > max_abs_int:
                max_abs_int = d
            if d > tol:
                n_diff += 1
        passed = (n_diff == 0) and (max_abs_int <= tol)
        return {
            "passed": bool(passed),
            "reason": "ok" if passed else "int_mismatch",
            "value_kind": "int",
            "n_elements_ref": len(ref_flat),
            "n_elements_test": len(test_flat),
            "max_abs_diff": float(max_abs_int),
            "max_abs_diff_int": int(max_abs_int),
            "n_diff": int(n_diff),
        }

    # Floating-point comparison with exact NaN/Inf pattern parity
    ref_arr = np.asarray(ref_flat, dtype=np.float64)
    test_arr = np.asarray(test_flat, dtype=np.float64)

    ref_nan = np.isnan(ref_arr)
    test_nan = np.isnan(test_arr)
    nan_mismatch = int(np.sum(ref_nan != test_nan))

    valid = ~(ref_nan | test_nan)
    if np.any(valid):
        ref_inf = np.isinf(ref_arr[valid])
        test_inf = np.isinf(test_arr[valid])
        inf_mismatch = int(
            np.sum((ref_inf != test_inf) | (ref_inf & test_inf & (ref_arr[valid] != test_arr[valid])))
        )
        finite_mask = valid & np.isfinite(ref_arr) & np.isfinite(test_arr)
        if np.any(finite_mask):
            diffs = np.abs(test_arr[finite_mask] - ref_arr[finite_mask])
            max_abs = float(np.max(diffs))
            n_val_diff = int(np.sum(diffs > tol))
        else:
            max_abs = 0.0
            n_val_diff = 0
    else:
        inf_mismatch = 0
        max_abs = 0.0
        n_val_diff = 0

    total_diff = nan_mismatch + inf_mismatch + n_val_diff
    passed = (total_diff == 0) and (max_abs <= tol)
    return {
        "passed": bool(passed),
        "reason": "ok" if passed else "value_or_nan_mismatch",
        "value_kind": "float",
        "n_elements_ref": int(ref_arr.size),
        "n_elements_test": int(test_arr.size),
        "max_abs_diff": max_abs,
        "n_diff": int(total_diff),
        "nan_mismatch": nan_mismatch,
        "inf_mismatch": inf_mismatch,
    }


def compare_branch_dicts(
    ref_branches: Mapping[str, Any],
    test_branches: Mapping[str, Any],
    *,
    gate: str = "C0",
    allow_diff_branches: Sequence[str] = (),
    ignore_missing_extra_branches: Sequence[str] = (),
    tol: float = 0.0,
) -> dict[str, Any]:
    """Run Gate C0–C4 bitwise comparison across two branch dictionaries."""
    gate_norm = gate.upper()
    allow_set = set(allow_diff_branches)
    ignore_extra = set(ignore_missing_extra_branches)
    if gate_norm == "C1":
        allow_set.update(GATE_C1_REDUCED_CHARGE_BRANCHES)
        ignore_extra.update(GATE_C1_REDUCED_CHARGE_BRANCHES)
    elif gate_norm == "C2":
        allow_set.update(GATE_C2_BUGFIX_ALLOWLIST)
        ignore_extra.update(GATE_C2_BUGFIX_ALLOWLIST)

    ref_keys = set(ref_branches.keys())
    test_keys = set(test_branches.keys())
    missing_in_test = sorted(ref_keys - test_keys - ignore_extra)
    extra_in_test = sorted(test_keys - ref_keys - ignore_extra)

    common = sorted(ref_keys & test_keys)
    per_branch: dict[str, Any] = {}
    failing_branches: list[str] = []
    allowed_diff_observed: list[str] = []
    global_max_abs_diff = 0.0

    for b in common:
        res = compare_branch_values(ref_branches[b], test_branches[b], tol=tol)
        per_branch[b] = res
        if res["max_abs_diff"] is not None:
            if b not in allow_set:
                global_max_abs_diff = max(global_max_abs_diff, float(res["max_abs_diff"]))
        if not res["passed"]:
            if b in allow_set:
                allowed_diff_observed.append(b)
            else:
                failing_branches.append(b)

    passed = (
        len(missing_in_test) == 0
        and len(extra_in_test) == 0
        and len(failing_branches) == 0
        and global_max_abs_diff <= tol
    )
    return {
        "schema_version": 1,
        "gate": gate_norm,
        "passed": bool(passed),
        "tol": float(tol),
        "n_branches_compared": len(common),
        "global_max_abs_diff": float(global_max_abs_diff),
        "missing_in_test": missing_in_test,
        "extra_in_test": extra_in_test,
        "failing_branches": failing_branches,
        "allowed_diff_observed": allowed_diff_observed,
        "per_branch": per_branch,
    }


def evaluate_gate_c1_ben_parity(
    ref_q_red: Sequence[float],
    test_q_red: Sequence[float],
    *,
    abs_tol_pc: float = 0.01,
    min_agreement_frac: float = 0.981,
    signal_region_cut_pc: float = 30.0,
) -> dict[str, Any]:
    """Evaluate Gate C1 reduced VetoNu charge agreement vs Ben Wilson reference."""
    a = np.asarray(ref_q_red, dtype=np.float64)
    b = np.asarray(test_q_red, dtype=np.float64)
    if a.shape != b.shape:
        raise ValueError(f"Shape mismatch: ref={a.shape}, test={b.shape}")
    valid = np.isfinite(a) & np.isfinite(b)
    n_valid = int(np.sum(valid))
    if n_valid == 0:
        return {"passed": False, "reason": "no_valid_entries", "n_valid": 0}
    diff = np.abs(b[valid] - a[valid])
    agree_frac = float(np.mean(diff < abs_tol_pc))

    sig_a = a[valid] < signal_region_cut_pc
    sig_b = b[valid] < signal_region_cut_pc
    sig_divergences = int(np.sum(sig_a != sig_b))

    passed = (agree_frac >= min_agreement_frac) and (sig_divergences == 0)
    return {
        "passed": bool(passed),
        "n_valid": n_valid,
        "agreement_frac_lt_tol": agree_frac,
        "abs_tol_pc": abs_tol_pc,
        "min_agreement_frac": min_agreement_frac,
        "signal_region_cut_pc": signal_region_cut_pc,
        "signal_region_divergences": sig_divergences,
        "max_abs_diff_pc": float(np.max(diff)),
    }


def _to_py_nested(val: Any) -> Any:
    if _is_string_like(val):
        return val.decode("utf-8", errors="replace") if isinstance(val, bytes) else str(val)
    if hasattr(val, "__len__"):
        return [_to_py_nested(x) for x in val]
    if isinstance(val, (bool, int, np.integer)):
        return int(val)
    return float(val)


def read_root_tree_to_dict(
    root_path: str | Path,
    tree_name: str = "tree",
    branches: Sequence[str] | None = None,
) -> dict[str, list[Any]]:
    """Read numeric scalar/1D/2D-jagged vector branches of a ROOT TTree into Python lists."""
    import ROOT

    f = ROOT.TFile.Open(str(root_path), "READ")
    if not f or f.IsZombie():
        raise RuntimeError(f"Failed to open ROOT file: {root_path}")
    try:
        tr = f.Get(tree_name)
        if not tr:
            raise RuntimeError(f"Missing TTree {tree_name!r} in {root_path}")
        all_names = [b.GetName() for b in tr.GetListOfBranches()]
        selected = [b for b in all_names if branches is None or b in branches]
        n = int(tr.GetEntries())
        out: dict[str, list[Any]] = {b: [] for b in selected}
        for i in range(n):
            tr.GetEntry(i)
            for b in selected:
                out[b].append(_to_py_nested(getattr(tr, b)))
        return out
    finally:
        f.Close()


def compare_root_trees(
    ref_root: str | Path,
    test_root: str | Path,
    *,
    tree_name: str = "tree",
    gate: str = "C0",
    branches: Sequence[str] | None = None,
    allow_diff_branches: Sequence[str] = (),
    tol: float = 0.0,
) -> dict[str, Any]:
    ref_dict = read_root_tree_to_dict(ref_root, tree_name=tree_name, branches=branches)
    test_dict = read_root_tree_to_dict(test_root, tree_name=tree_name, branches=branches)
    res = compare_branch_dicts(
        ref_dict,
        test_dict,
        gate=gate,
        allow_diff_branches=allow_diff_branches,
        tol=tol,
    )
    res["ref_root"] = str(ref_root)
    res["test_root"] = str(test_root)
    res["tree_name"] = tree_name
    return res


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gate C0-C4 bitwise ROOT tree comparator.")
    parser.add_argument("--ref-root", type=Path, required=True)
    parser.add_argument("--test-root", type=Path, required=True)
    parser.add_argument("--tree", default="tree")
    parser.add_argument("--gate", default="C0", choices=["C0", "C1", "C2", "C3", "C4"])
    parser.add_argument("--branches", default="", help="Optional comma-separated branch whitelist")
    parser.add_argument("--allow-diff", default="", help="Optional comma-separated allowed-diff branches")
    parser.add_argument("--tol", type=float, default=0.0)
    parser.add_argument("--output-json", type=Path, default=None)
    args = parser.parse_args(argv)

    br = [x.strip() for x in args.branches.split(",") if x.strip()] or None
    allow = [x.strip() for x in args.allow_diff.split(",") if x.strip()]
    res = compare_root_trees(
        args.ref_root,
        args.test_root,
        tree_name=args.tree,
        gate=args.gate,
        branches=br,
        allow_diff_branches=allow,
        tol=args.tol,
    )
    text = json.dumps(res, indent=2) + "\n"
    if args.output_json:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(text)
    else:
        print(text, end="")
    return 0 if res["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
