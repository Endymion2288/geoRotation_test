#!/usr/bin/env python3
"""Stage 15 Charge Mis-ID Statistical & Forensics Engine.

Covers all 4 primary FASERNU-04 configurations (`3st_rot`, `3st_unrot`, `4st_rot`,
`4st_unrot`) plus 5 companion arms (`rot_3st_bwd`, `rot_4st_bwd`, `rot_3st_fwd_paired`,
`rot_3st_fwd_prior100`, `rot_3st_fwd_prior10k`) across all 14 muon-gun energies
(`10-5000 GeV`, `S15-B1` 112 shards + `S15-B2` 140 shards = 82,600 gun events) at BOTH
`post_refit_ckf1` (`stage=1`) and `pre_refit_ckf` (`stage=0`) (plus `merge_ckf1`
`stage=2` where present), together with `S15-B3` MC24 `100k` (`100116` mu+ & `100117` mu-).

Scientific & statistical guarantees:
  1. Per-track charge integrity: cross-checks `q_true` against `pdg` (`-13 -> +1`,
     `+13 -> -1`) and `q_reco` against `sign(qop_fit)` for finite non-zero `qop_fit`,
     counting `n_q_reco_zero_or_invalid` explicitly.
  2. Exact per-shard `summary.json` closure: verifies across every shard in `S15-B1`
     and `S15-B2` that `inclusive_good95` `k_misid` recomputed from `compact.root`
     matches `summary.json`'s `n_charge_misid` identically (0 mismatches) and verifies
     0 duplicate `EventKey = (shard_hash, source_entry)` within every `(arm_id, stage)`.
  3. Exact Clopper-Pearson 95% CI, exact one-sided 95% CL upper limit, Wilson 95% CI,
     exact two-sided Fisher exact test (`mu+` vs `mu-`), and exact event-paired
     two-sided McNemar binomial test (`Rot` vs `Unrot` and `4ST Rot` vs `3ST Rot paired`).
  4. Four Gaussian charge-flip benchmarks separating curvature resolution from
     non-Gaussian tails:
       - Per-track KF Gaussian-mixture expectation (`p_kf_gauss`)
       - Empirical IQR68 Gaussian benchmark (`p_emp_iqr_gauss`)
       - CRLB `L2b_width (mixIQR68)` Gaussian benchmark (`p_l2b_gauss`, 40-pt & 14-pt)
       - CRLB `L1` analytic Gaussian benchmark (`p_l1_gauss`, `L1_clean` / `L1_4st_pb`)
  5. Interpolated momentum thresholds `p_0.5%`, `p_1%`, `p_5%`, `p_10%` in
     `(log p, logit rate)` with clean `>5000 GeV` handling when never reached.
  6. Deep flipped-track forensics (`flipped` vs `correct` tracks, `|pull| <= 3` vs
     `|pull| > 3`, `|s1_x| < 45` thin Si vs `>= 45` frame, `rmax` radial bins).
"""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import datetime
import json
import math
import multiprocessing
import os
from pathlib import Path
import socket
import sys
from typing import Any, Mapping, Sequence

import awkward as ak
import numpy as np
import uproot

try:
    from scipy import stats as _scipy_stats
    from scipy.special import erfc as _scipy_erfc
except Exception:  # pragma: no cover - stdlib fallback when scipy is absent
    _scipy_stats = None
    _scipy_erfc = None

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


# ---------------------------------------------------------------------------
# Frozen Paths, Constants, and Config/Selection Maps
# ---------------------------------------------------------------------------

DEFAULT_STAGE15_ROOT = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage15_fasernu04_material"
)
DEFAULT_B1_DIR = DEFAULT_STAGE15_ROOT / "shards" / "scan3st"
DEFAULT_B2_DIR = DEFAULT_STAGE15_ROOT / "shards" / "scan4st"
DEFAULT_MC24_DIR = DEFAULT_STAGE15_ROOT / "mc24_val" / "shards" / "mc"
DEFAULT_STAGE15_SUMMARY = DEFAULT_STAGE15_ROOT / "analysis" / "stage15_summary.json"
DEFAULT_OUTPUT_DIR = DEFAULT_STAGE15_ROOT / "charge_misid" / "analysis"

ENERGIES_14PT_GEV: tuple[float, ...] = (
    10.0,
    15.0,
    25.0,
    40.0,
    60.0,
    100.0,
    150.0,
    300.0,
    500.0,
    1000.0,
    1500.0,
    2000.0,
    3500.0,
    5000.0,
)
PRIOR_ABLATION_ENERGIES_GEV: tuple[float, ...] = (10.0, 100.0, 1000.0, 3500.0)

IFT_VOLUME_ID: int = 2
S1_VOLUME_ID: int = 25
S2_VOLUME_ID: int = 27
S3_VOLUME_ID: int = 29

STAGE_ID_TO_NAME: dict[int, str] = {
    0: "pre_refit_ckf",
    1: "post_refit_ckf1",
    2: "merge_ckf1",
}
STAGE_NAME_TO_ID: dict[str, int] = {v: k for k, v in STAGE_ID_TO_NAME.items()}
PRIMARY_STAGE_NAMES: tuple[str, ...] = ("post_refit_ckf1", "pre_refit_ckf")

DEFAULT_ARM_ID_TO_NAME: dict[int, str] = {
    0: "rot_3st_fwd",
    1: "rot_3st_bwd",
    2: "rot_3st_fwd_prior100",
    3: "rot_3st_fwd_prior10k",
    4: "unrot_3st_fwd",
    5: "rot_4st_fwd",
    6: "rot_4st_bwd",
    7: "rot_3st_fwd_paired",
    8: "unrot_4st_fwd",
}

SELECTION_FULL_STATION = "full_station_good95"
SELECTION_INCLUSIVE = "inclusive_good95"
SELECTION_ALL_RECO = "all_reconstructed"
SELECTION_NAMES: tuple[str, ...] = (
    SELECTION_FULL_STATION,
    SELECTION_INCLUSIVE,
    SELECTION_ALL_RECO,
)

PRIMARY_CONFIG_SPECS: dict[str, dict[str, Any]] = {
    "3st_rot": {
        "batch": "scan3st",
        "arm_name": "rot_3st_fwd",
        "topology": "3st",
        "rotated": True,
        "direction": "forward",
        "label": "3ST Rotated (forward)",
    },
    "3st_unrot": {
        "batch": "scan3st",
        "arm_name": "unrot_3st_fwd",
        "topology": "3st",
        "rotated": False,
        "direction": "forward",
        "label": "3ST Unrotated (forward)",
    },
    "4st_rot": {
        "batch": "scan4st",
        "arm_name": "rot_4st_fwd",
        "topology": "4st",
        "rotated": True,
        "direction": "forward",
        "label": "4ST Rotated (forward)",
    },
    "4st_unrot": {
        "batch": "scan4st",
        "arm_name": "unrot_4st_fwd",
        "topology": "4st",
        "rotated": False,
        "direction": "forward",
        "label": "4ST Unrotated (forward)",
    },
}

COMPANION_ARM_SPECS: dict[str, dict[str, Any]] = {
    "rot_3st_bwd": {
        "batch": "scan3st",
        "arm_name": "rot_3st_bwd",
        "topology": "3st",
        "rotated": True,
        "direction": "backward",
        "label": "3ST Rotated (backward)",
    },
    "rot_4st_bwd": {
        "batch": "scan4st",
        "arm_name": "rot_4st_bwd",
        "topology": "4st",
        "rotated": True,
        "direction": "backward",
        "label": "4ST Rotated (backward)",
    },
    "rot_3st_fwd_paired": {
        "batch": "scan4st",
        "arm_name": "rot_3st_fwd_paired",
        "topology": "3st",
        "rotated": True,
        "direction": "forward",
        "label": "3ST Rotated (S15-B2 paired)",
    },
    "rot_3st_fwd_prior100": {
        "batch": "scan3st",
        "arm_name": "rot_3st_fwd_prior100",
        "topology": "3st",
        "rotated": True,
        "direction": "forward",
        "label": "3ST Rotated (prior x100)",
    },
    "rot_3st_fwd_prior10k": {
        "batch": "scan3st",
        "arm_name": "rot_3st_fwd_prior10k",
        "topology": "3st",
        "rotated": True,
        "direction": "forward",
        "label": "3ST Rotated (prior x10k)",
    },
}

MC24_DATASETS: tuple[tuple[str, str, int], ...] = (
    ("100116", "mup", +1),
    ("100117", "mum", -1),
)
MC24_MODES: tuple[str, ...] = (
    "3station_forward",
    "3station_backward",
    "4station_ift_forward",
    "4station_ift_backward",
)

THRESHOLD_TARGETS: tuple[tuple[str, float], ...] = (
    ("p_0p5pct", 0.005),
    ("p_1pct", 0.01),
    ("p_5pct", 0.05),
    ("p_10pct", 0.10),
)

ENERGY_WINDOWS: tuple[tuple[str, float, float], ...] = (
    ("all_energies", 0.0, float("inf")),
    ("low_p_10_300", 10.0, 300.0),
    ("high_p_1000_5000", 1000.0, 5000.0),
)

CHARGE_MISID_BRANCHES: tuple[str, ...] = (
    "shard_hash",
    "source_entry",
    "event_nr",
    "scan_mode",
    "beam_p_GeV",
    "pdg",
    "q_true",
    "p_truth_GeV",
    "qop_truth_GeVinv",
    "x0_F_mm",
    "y0_F_mm",
    "s1_x_F_mm",
    "s1_y_F_mm",
    "arm_id",
    "stage",
    "frame_rot",
    "has_track",
    "refit_ok",
    "is_good95",
    "n_meas",
    "n_outliers",
    "n_holes",
    "ndf",
    "chi2_ndof",
    "rmax_hit_mm",
    "n_maj_hits",
    "purity",
    "q_reco",
    "qop_fit",
    "err_qop_fit",
    "res_qop_norm",
    "pull_qop_true",
    "p_reco_GeV",
)

Z_95: float = 1.959963984540054
Q_SIGMA_LO: float = 0.15865525393145707  # Phi(-1)
Q_SIGMA_HI: float = 0.8413447460685429   # Phi(+1)

PDG_CHARGE_MAP: dict[int, int] = {
    11: -1,
    13: -1,
    15: -1,
    -211: -1,
    -321: -1,
    -2212: -1,
    -11: +1,
    -13: +1,
    -15: +1,
    211: +1,
    321: +1,
    2212: +1,
}


# ---------------------------------------------------------------------------
# Strict JSON Helpers & Numeric Utilities
# ---------------------------------------------------------------------------


def sanitize_json_value(obj: Any) -> Any:
    """Recursively convert numpy types and replace non-finite floats with None."""
    if isinstance(obj, dict):
        return {str(k): sanitize_json_value(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [sanitize_json_value(v) for v in obj]
    if isinstance(obj, (np.bool_, bool)):
        return bool(obj)
    if isinstance(obj, (np.integer, int)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        val = float(obj)
        return val if math.isfinite(val) else None
    if isinstance(obj, Path):
        return str(obj)
    return obj


def atomic_write_strict_json(path: Path, payload: Mapping[str, Any]) -> None:
    """Write strict RFC-8259 JSON (allow_nan=False) atomically via PID-scoped temp + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = sanitize_json_value(payload)
    text = json.dumps(clean, indent=2, allow_nan=False) + "\n"
    tmp_path = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    tmp_path.write_text(text, encoding="utf-8")
    os.replace(tmp_path, path)


def energy_key(p_gev: float) -> str:
    """Format canonical energy dict key (e.g. 10.0 -> '10', 12.5 -> '12.5')."""
    if abs(p_gev - round(p_gev)) < 1.0e-6:
        return str(int(round(p_gev)))
    return f"{float(p_gev):g}"


def _erfc_vec(x: np.ndarray) -> np.ndarray:
    """Evaluate erfc on a float64 numpy array (scipy fast path + stdlib math.erfc fallback)."""
    arr = np.asarray(x, dtype=np.float64)
    if _scipy_erfc is not None:
        return np.asarray(_scipy_erfc(arr), dtype=np.float64)
    return np.fromiter((math.erfc(float(v)) for v in arr), dtype=np.float64, count=arr.size)


def gaussian_charge_misid_prob(sigma_rel: float | None) -> float | None:
    """Exact Gaussian charge-flip probability 0.5 * erfc(1 / (sqrt(2) * sigma_rel))."""
    if sigma_rel is None:
        return None
    s = float(sigma_rel)
    if not math.isfinite(s) or s <= 0.0:
        return None
    return float(0.5 * math.erfc(1.0 / (math.sqrt(2.0) * s)))


def _iqr68_half_np(vals: np.ndarray) -> float | None:
    """Compute half-68%-interquantile width (Q(Phi(+1)) - Q(Phi(-1))) / 2."""
    clean = np.asarray(vals, dtype=np.float64)
    clean = clean[np.isfinite(clean)]
    if clean.size < 2:
        return None
    q_lo, q_hi = np.quantile(clean, [Q_SIGMA_LO, Q_SIGMA_HI])
    w = 0.5 * float(q_hi - q_lo)
    return w if (math.isfinite(w) and w > 0.0) else None


# ---------------------------------------------------------------------------
# Exact Statistical Primitives (SciPy + Pure-Stdlib Exact Fallbacks)
# ---------------------------------------------------------------------------


def _betacf_stdlib(a: float, b: float, x: float) -> float:
    """Modified Lentz continued fraction for incomplete beta I_x(a, b)."""
    max_iter = 200
    eps = 3.0e-14
    fpmin = 1.0e-300
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, max_iter + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def _regularized_incomplete_beta_stdlib(x: float, a: float, b: float) -> float:
    """Regularized incomplete beta function I_x(a, b) in pure Python stdlib."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    log_bt = (
        math.lgamma(a + b)
        - math.lgamma(a)
        - math.lgamma(b)
        + a * math.log(x)
        + b * math.log1p(-x)
    )
    bt = math.exp(log_bt) if log_bt > -745.0 else 0.0
    if x < (a + 1.0) / (a + b + 2.0):
        return min(1.0, max(0.0, bt * _betacf_stdlib(a, b, x) / a))
    return min(1.0, max(0.0, 1.0 - bt * _betacf_stdlib(b, a, 1.0 - x) / b))


def beta_ppf_stdlib(q: float, a: float, b: float) -> float:
    """Exact inverse regularized incomplete beta via bracketed bisection on [0, 1]."""
    if q <= 0.0:
        return 0.0
    if q >= 1.0:
        return 1.0
    if a <= 0.0 or b <= 0.0:
        raise ValueError(f"Beta shape parameters must be > 0, got a={a}, b={b}")
    lo = 0.0
    hi = 1.0
    for _ in range(96):
        mid = 0.5 * (lo + hi)
        if mid <= lo or mid >= hi:
            break
        cdf = _regularized_incomplete_beta_stdlib(mid, a, b)
        if cdf < q:
            lo = mid
        else:
            hi = mid
        if (hi - lo) <= 1.0e-14 * max(1.0e-15, mid):
            break
    return 0.5 * (lo + hi)


def beta_ppf(q: float, a: float, b: float, *, use_scipy: bool = True) -> float:
    """Evaluate Beta(a, b) quantile at probability q (scipy primary + exact stdlib fallback)."""
    if q <= 0.0:
        return 0.0
    if q >= 1.0:
        return 1.0
    if use_scipy and _scipy_stats is not None:
        val = float(_scipy_stats.beta.ppf(q, a, b))
        if math.isfinite(val):
            return min(1.0, max(0.0, val))
    return beta_ppf_stdlib(q, a, b)


def clopper_pearson_interval(
    k: int,
    n: int,
    alpha: float = 0.05,
    *,
    use_scipy: bool = True,
) -> tuple[float | None, float | None]:
    """Exact two-sided Clopper-Pearson (1 - alpha) confidence interval for k / n."""
    if n <= 0:
        return None, None
    if k < 0 or k > n:
        raise ValueError(f"Invalid binomial counts k={k}, n={n}")
    lo = 0.0 if k == 0 else beta_ppf(alpha / 2.0, float(k), float(n - k + 1), use_scipy=use_scipy)
    hi = 1.0 if k == n else beta_ppf(1.0 - alpha / 2.0, float(k + 1), float(n - k), use_scipy=use_scipy)
    return float(lo), float(hi)


def onesided_clopper_pearson_ul(
    k: int,
    n: int,
    cl: float = 0.95,
    *,
    use_scipy: bool = True,
) -> float | None:
    """Exact one-sided Clopper-Pearson upper limit at confidence level `cl` (default 95% CL).

    For k == 0, uses exact `-expm1(log(1 - cl) / n)` == `1 - (1 - cl)**(1/n)`.
    For 0 < k < n, uses `beta.ppf(cl, k + 1, n - k)`.
    For k == n, returns `1.0`.
    """
    if n <= 0:
        return None
    if k < 0 or k > n:
        raise ValueError(f"Invalid binomial counts k={k}, n={n}")
    if k == n:
        return 1.0
    if k == 0:
        return float(-math.expm1(math.log(1.0 - cl) / float(n)))
    return float(beta_ppf(cl, float(k + 1), float(n - k), use_scipy=use_scipy))


def wilson_ci95(k: int, n: int) -> tuple[float | None, float | None]:
    """Wilson score 95% CI for binomial proportion k / n."""
    if n <= 0:
        return None, None
    if k < 0 or k > n:
        raise ValueError(f"Invalid binomial counts k={k}, n={n}")
    p = float(k) / float(n)
    z2 = Z_95 * Z_95
    denom = 1.0 + z2 / float(n)
    center = (p + z2 / (2.0 * float(n))) / denom
    half = (Z_95 / denom) * math.sqrt(p * (1.0 - p) / float(n) + z2 / (4.0 * float(n) * float(n)))
    return float(max(0.0, center - half)), float(min(1.0, center + half))


def binomial_rate_record(
    k: int,
    n: int,
    *,
    n_q_reco_zero_or_invalid: int | None = None,
) -> dict[str, Any]:
    """Build standard charge mis-ID binomial count/rate/CI dict."""
    k_int = int(k)
    n_int = int(n)
    rate = (float(k_int) / float(n_int)) if n_int > 0 else None
    cp_lo, cp_hi = clopper_pearson_interval(k_int, n_int, alpha=0.05)
    ul95 = onesided_clopper_pearson_ul(k_int, n_int, cl=0.95)
    w_lo, w_hi = wilson_ci95(k_int, n_int)
    rec: dict[str, Any] = {
        "denom": n_int,
        "k_misid": k_int,
        "rate": rate,
        "ci95_cp": [cp_lo, cp_hi],
        "ul95_onesided": ul95,
        "ci95_wilson": [w_lo, w_hi],
    }
    if n_q_reco_zero_or_invalid is not None:
        rec["n_q_reco_zero_or_invalid"] = int(n_q_reco_zero_or_invalid)
    return rec


def _binom_cdf_half_stdlib(k: int, m: int) -> float:
    """Exact P(Bin(m, 0.5) <= k) in pure Python stdlib via log-sum-exp."""
    if k < 0:
        return 0.0
    if k >= m:
        return 1.0
    lg_m = math.lgamma(m + 1)
    log2_m = m * math.log(2.0)
    log_terms = [
        lg_m - math.lgamma(j + 1) - math.lgamma(m - j + 1) - log2_m
        for j in range(k + 1)
    ]
    max_lt = max(log_terms)
    log_sum = max_lt + math.log(sum(math.exp(lt - max_lt) for lt in log_terms))
    return min(1.0, math.exp(log_sum) if log_sum > -745.0 else 0.0)


def exact_mcnemar_pvalue(b: int, c: int, *, use_scipy: bool = True) -> float:
    """Exact two-sided McNemar binomial p-value: min(1.0, 2 * binom_cdf(min(b, c), b + c, 0.5))."""
    b_int = int(b)
    c_int = int(c)
    if b_int < 0 or c_int < 0:
        raise ValueError(f"McNemar discordant counts must be >= 0, got b={b_int}, c={c_int}")
    m = b_int + c_int
    if m == 0:
        return 1.0
    k_min = min(b_int, c_int)
    if use_scipy and _scipy_stats is not None:
        cdf = float(_scipy_stats.binom.cdf(k_min, m, 0.5))
    else:
        cdf = _binom_cdf_half_stdlib(k_min, m)
    return float(min(1.0, max(0.0, 2.0 * cdf)))


def _log_hypergeom_pmf(x: int, n1: int, n2: int, k_tot: int) -> float:
    n_tot = n1 + n2
    return (
        math.lgamma(n1 + 1)
        - math.lgamma(x + 1)
        - math.lgamma(n1 - x + 1)
        + math.lgamma(n2 + 1)
        - math.lgamma(k_tot - x + 1)
        - math.lgamma(n2 - (k_tot - x) + 1)
        - (
            math.lgamma(n_tot + 1)
            - math.lgamma(k_tot + 1)
            - math.lgamma(n_tot - k_tot + 1)
        )
    )


def exact_fisher_2x2_pvalue(
    k1: int,
    n1: int,
    k2: int,
    n2: int,
    *,
    use_scipy: bool = True,
) -> float | None:
    """Exact two-sided Fisher exact test p-value comparing k1/n1 vs k2/n2."""
    if n1 <= 0 or n2 <= 0:
        return None
    if k1 < 0 or k1 > n1 or k2 < 0 or k2 > n2:
        raise ValueError(f"Invalid 2x2 Fisher counts: ({k1}/{n1}) vs ({k2}/{n2})")
    if use_scipy and _scipy_stats is not None:
        _, pval = _scipy_stats.fisher_exact([[k1, n1 - k1], [k2, n2 - k2]], alternative="two-sided")
        return float(min(1.0, max(0.0, float(pval))))
    k_tot = k1 + k2
    x_lo = max(0, k_tot - n2)
    x_hi = min(n1, k_tot)
    p_obs = math.exp(_log_hypergeom_pmf(k1, n1, n2, k_tot))
    cutoff = p_obs * (1.0 + 1.0e-12)
    pval_sum = 0.0
    for x in range(x_lo, x_hi + 1):
        px = math.exp(_log_hypergeom_pmf(x, n1, n2, k_tot))
        if px <= cutoff:
            pval_sum += px
    return float(min(1.0, max(0.0, pval_sum)))


# ---------------------------------------------------------------------------
# Momentum Threshold Interpolation (p_0.5%, p_1%, p_5%, p_10%)
# ---------------------------------------------------------------------------


def _logit(y: float) -> float:
    return math.log(y / (1.0 - y))


def interpolate_threshold_momentum(
    energies_gev: Sequence[float],
    rates: Sequence[float | None],
    target_rate: float,
    *,
    ci_lo_rates: Sequence[float | None] | None = None,
    ci_hi_rates: Sequence[float | None] | None = None,
) -> dict[str, Any]:
    """Interpolate momentum threshold where mis-ID rate reaches `target_rate`.

    Uses log-linear interpolation in `(log p, logit rate)` when both bracket endpoints
    are strictly in `(0, 1)`, and falls back cleanly to `(log p, rate)` linear
    interpolation when the lower bracket endpoint is `0.0` (or upper is `1.0`).
    Returns explicit `status: ">5000 GeV"` (with `p_GeV: None`) when `target_rate` is
    never reached across the scanned energy grid.
    """
    pts: list[tuple[float, float]] = []
    for p, r in zip(energies_gev, rates):
        if r is not None and math.isfinite(float(p)) and float(p) > 0.0 and math.isfinite(float(r)):
            pts.append((float(p), float(r)))
    pts.sort(key=lambda t: t[0])

    def _solve_single(seq: list[tuple[float, float]]) -> tuple[float | None, str, list[float] | None, str]:
        if not seq:
            return None, "no_data", None, "none"
        p_min = seq[0][0]
        p_max = seq[-1][0]
        if all(r < target_rate for _, r in seq):
            return None, f">{energy_key(p_max)} GeV", None, "unreached"
        if all(r >= target_rate for _, r in seq):
            return None, f"<{energy_key(p_min)} GeV", None, "below_grid_min"

        # Sustained high-p onset: only cross if highest scanned energy reaches target_rate;
        # otherwise (e.g. small-N low-p ci_hi > target while high-p stays below target)
        # the high-p threshold is unreached (>p_max GeV), never "<p_min GeV".
        if seq[-1][1] < target_rate:
            return None, f">{energy_key(p_max)} GeV", None, "unreached"

        bracket: tuple[tuple[float, float], tuple[float, float]] | None = None
        for idx in range(len(seq) - 2, -1, -1):
            if seq[idx][1] < target_rate <= seq[idx + 1][1]:
                bracket = (seq[idx], seq[idx + 1])
                break
        if bracket is None:
            return None, f"<{energy_key(p_min)} GeV", None, "below_grid_min"

        (p0, r0), (p1, r1) = bracket
        if abs(r1 - target_rate) <= 1.0e-15:
            return p1, "exact_grid_point", [p0, p1], "exact"
        if 0.0 < r0 < 1.0 and 0.0 < r1 < 1.0:
            t = (_logit(target_rate) - _logit(r0)) / (_logit(r1) - _logit(r0))
            p_star = math.exp(math.log(p0) + t * (math.log(p1) - math.log(p0)))
            return float(p_star), "interpolated", [p0, p1], "log_p_logit_rate"
        t = (target_rate - r0) / (r1 - r0)
        p_star = math.exp(math.log(p0) + t * (math.log(p1) - math.log(p0)))
        return float(p_star), "interpolated", [p0, p1], "log_p_linear_rate_zero_bracket"

    p_val, status, bracket, method = _solve_single(pts)
    out: dict[str, Any] = {
        "target_rate": float(target_rate),
        "p_GeV": p_val,
        "status": status,
        "bracket_energies_GeV": bracket,
        "method": method,
    }
    if pts:
        if status.startswith(">"):
            out["lower_bound_GeV"] = pts[-1][0]
            out["upper_bound_GeV"] = None
        elif status.startswith("<"):
            out["lower_bound_GeV"] = None
            out["upper_bound_GeV"] = pts[0][0]
        else:
            out["lower_bound_GeV"] = bracket[0] if bracket else p_val
            out["upper_bound_GeV"] = bracket[1] if bracket else p_val

    # Optional 95% envelope bracket (higher rate envelope -> lower p; lower rate envelope -> higher p)
    if ci_hi_rates is not None:
        pts_hi = sorted(
            (float(p), float(r))
            for p, r in zip(energies_gev, ci_hi_rates)
            if r is not None and math.isfinite(float(p)) and float(p) > 0.0 and math.isfinite(float(r))
        )
        p_ci_lo, st_lo, _, _ = _solve_single(pts_hi)
        out["p_ci95_lo_GeV"] = p_ci_lo
        out["p_ci95_lo_status"] = st_lo
    if ci_lo_rates is not None:
        pts_lo = sorted(
            (float(p), float(r))
            for p, r in zip(energies_gev, ci_lo_rates)
            if r is not None and math.isfinite(float(p)) and float(p) > 0.0 and math.isfinite(float(r))
        )
        p_ci_hi, st_hi, _, _ = _solve_single(pts_lo)
        out["p_ci95_hi_GeV"] = p_ci_hi
        out["p_ci95_hi_status"] = st_hi
    return out


def compute_all_thresholds(
    energies_gev: Sequence[float],
    rates: Sequence[float | None],
    *,
    ci_lo_rates: Sequence[float | None] | None = None,
    ci_hi_rates: Sequence[float | None] | None = None,
) -> dict[str, Any]:
    """Compute interpolated p_0.5%, p_1%, p_5%, p_10% thresholds."""
    return {
        name: interpolate_threshold_momentum(
            energies_gev,
            rates,
            target,
            ci_lo_rates=ci_lo_rates,
            ci_hi_rates=ci_hi_rates,
        )
        for name, target in THRESHOLD_TARGETS
    }


# ---------------------------------------------------------------------------
# Parallel `spawn` Shard Loader + Exact Per-Shard `summary.json` Closure
# ---------------------------------------------------------------------------


def _expected_charge_from_pdg_vec(pdg_arr: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return (expected_q, has_known_pdg) arrays for PDG codes."""
    pdg_i = np.asarray(pdg_arr, dtype=np.int32)
    exp_q = np.zeros(pdg_i.size, dtype=np.int8)
    known = np.zeros(pdg_i.size, dtype=np.bool_)
    for pdg_code, chg in PDG_CHARGE_MAP.items():
        m = pdg_i == pdg_code
        if np.any(m):
            exp_q[m] = chg
            known[m] = True
    return exp_q, known


def _read_charge_misid_shard(shard_dir_str: str) -> dict[str, Any]:
    """Read one Stage 15 gun shard (`summary.json` + `compact.root`) and verify exact closure."""
    sdir = Path(shard_dir_str)
    sum_path = sdir / "summary.json"
    root_path = sdir / "compact.root"
    if not sum_path.is_file() or not root_path.is_file():
        raise FileNotFoundError(
            f"Incomplete shard directory {sdir}: missing summary.json or compact.root"
        )
    summary = json.loads(sum_path.read_text(encoding="utf-8"))
    if summary.get("status") != "ok":
        raise RuntimeError(f"Non-ok shard status in {sum_path}: {summary.get('status')}")

    with uproot.open(root_path) as rf:
        if "tracks_s13" not in rf:
            raise KeyError(f"TTree 'tracks_s13' missing in {root_path}")
        t_tree = rf["tracks_s13"]
        avail = set(t_tree.keys())
        read_cols = [b for b in CHARGE_MISID_BRANCHES if b in avail]
        tracks = t_tree.arrays(read_cols, library="np")
        n_entries = int(t_tree.num_entries)

        if "wafer_vol_vec" in avail:
            if n_entries > 0:
                vol_ak = t_tree["wafer_vol_vec"].array(library="ak")
                has_ift = ak.to_numpy(ak.any(vol_ak == IFT_VOLUME_ID, axis=1)).astype(np.bool_)
                has_s1 = ak.to_numpy(ak.any(vol_ak == S1_VOLUME_ID, axis=1)).astype(np.bool_)
                has_s2 = ak.to_numpy(ak.any(vol_ak == S2_VOLUME_ID, axis=1)).astype(np.bool_)
                has_s3 = ak.to_numpy(ak.any(vol_ak == S3_VOLUME_ID, axis=1)).astype(np.bool_)
            else:
                has_ift = np.empty(0, dtype=np.bool_)
                has_s1 = np.empty(0, dtype=np.bool_)
                has_s2 = np.empty(0, dtype=np.bool_)
                has_s3 = np.empty(0, dtype=np.bool_)
            tracks["has_ift"] = has_ift
            tracks["has_s1"] = has_s1
            tracks["has_s2"] = has_s2
            tracks["has_s3"] = has_s3
            tracks["has_full_3st"] = (has_s1 & has_s2 & has_s3).astype(np.bool_)
            tracks["has_full_4st"] = (has_ift & has_s1 & has_s2 & has_s3).astype(np.bool_)
        else:
            tracks["has_ift"] = np.zeros(n_entries, dtype=np.bool_)
            tracks["has_s1"] = np.zeros(n_entries, dtype=np.bool_)
            tracks["has_s2"] = np.zeros(n_entries, dtype=np.bool_)
            tracks["has_s3"] = np.zeros(n_entries, dtype=np.bool_)
            tracks["has_full_3st"] = np.zeros(n_entries, dtype=np.bool_)
            tracks["has_full_4st"] = np.zeros(n_entries, dtype=np.bool_)

    # 1. Per-track charge integrity checks
    q_true = tracks["q_true"].astype(np.int8)
    q_reco = tracks["q_reco"].astype(np.int8)
    has_track = tracks["has_track"].astype(np.bool_)
    is_good95 = tracks["is_good95"].astype(np.bool_)
    qop_fit = tracks["qop_fit"].astype(np.float64)

    exp_q_true, known_pdg = _expected_charge_from_pdg_vec(tracks["pdg"])
    q_true_pdg_mismatches = int(np.sum(known_pdg & (q_true != exp_q_true)))

    qop_valid = np.isfinite(qop_fit) & (qop_fit != 0.0)
    expected_q_reco = np.where(qop_fit > 0.0, 1, -1).astype(np.int8)
    q_reco_sign_mismatches = int(
        np.sum(
            (has_track & qop_valid & (q_reco != expected_q_reco))
            | (has_track & (~qop_valid) & (q_reco != 0))
        )
    )
    q_reco_invalid_all_tracks = int(
        np.sum(has_track & ((q_reco == 0) | (~np.isin(q_reco, (-1, 1))) | (~qop_valid)))
    )
    q_reco_invalid_good95 = int(
        np.sum(is_good95 & ((q_reco == 0) | (~np.isin(q_reco, (-1, 1))) | (~qop_valid)))
    )

    # 2. Exact per-shard `summary.json` closure for EVERY (arm, stage)
    arm_id_arr = tracks["arm_id"].astype(np.int16)
    stage_arr = tracks["stage"].astype(np.int8)
    n_pairs_checked = 0
    misid_mismatches: list[dict[str, Any]] = []
    good95_mismatches: list[dict[str, Any]] = []
    arms_meta = summary.get("arms", {})
    arm_id_map: dict[int, str] = {}

    for arm_name, a_info in arms_meta.items():
        if not isinstance(a_info, Mapping):
            continue
        aid = int(a_info["arm_id"])
        arm_id_map[aid] = str(arm_name)
        stages_meta = a_info.get("stages", {})
        for st_str, st_info in stages_meta.items():
            if not isinstance(st_info, Mapping):
                continue
            sid = int(st_str)
            n_pairs_checked += 1
            m_g95 = (arm_id_arr == aid) & (stage_arr == sid) & is_good95
            recomp_g95 = int(np.sum(m_g95))
            recomp_k = int(
                np.sum(m_g95 & (q_true != 0) & (q_reco != 0) & (q_reco != q_true))
            )
            exp_g95 = int(st_info.get("n_good95", -1))
            exp_k = int(st_info.get("n_charge_misid", -1))
            if recomp_k != exp_k:
                misid_mismatches.append(
                    {
                        "shard_id": str(summary.get("shard_id", sdir.name)),
                        "arm_name": str(arm_name),
                        "arm_id": aid,
                        "stage": sid,
                        "expected_summary_n_charge_misid": exp_k,
                        "recomputed_compact_k": recomp_k,
                    }
                )
            if exp_g95 >= 0 and recomp_g95 != exp_g95:
                good95_mismatches.append(
                    {
                        "shard_id": str(summary.get("shard_id", sdir.name)),
                        "arm_name": str(arm_name),
                        "arm_id": aid,
                        "stage": sid,
                        "expected_summary_n_good95": exp_g95,
                        "recomputed_compact_n_good95": recomp_g95,
                    }
                )

    return {
        "shard_name": sdir.name,
        "shard_id": str(summary.get("shard_id", sdir.name)),
        "n_events": int(summary.get("n_events", summary.get("nevents", 0))),
        "arm_id_map": arm_id_map,
        "tracks": tracks,
        "closure": {
            "n_arm_stage_pairs_checked": n_pairs_checked,
            "misid_mismatches": misid_mismatches,
            "good95_mismatches": good95_mismatches,
            "q_true_pdg_mismatches": q_true_pdg_mismatches,
            "q_reco_sign_mismatches": q_reco_sign_mismatches,
            "n_q_reco_zero_or_invalid_all_tracks": q_reco_invalid_all_tracks,
            "n_q_reco_zero_or_invalid_good95": q_reco_invalid_good95,
        },
    }


def verify_zero_duplicate_event_keys(
    shard_hashes: np.ndarray,
    source_entries: np.ndarray,
    arm_ids: np.ndarray,
    stages: np.ndarray,
    *,
    context_label: str,
) -> int:
    """Strictly verify zero duplicate (shard_hash, source_entry) within every (arm_id, stage)."""
    n_rows = int(shard_hashes.size)
    if n_rows == 0:
        return 0
    if not (source_entries.size == n_rows and arm_ids.size == n_rows and stages.size == n_rows):
        raise ValueError(f"Mismatched array lengths in {context_label}")

    key_dtype = np.dtype(
        [
            ("shard_hash", np.uint64),
            ("source_entry", np.int32),
            ("arm_id", np.int16),
            ("stage", np.int8),
        ]
    )
    keys = np.empty(n_rows, dtype=key_dtype)
    keys["shard_hash"] = np.asarray(shard_hashes, dtype=np.uint64)
    keys["source_entry"] = np.asarray(source_entries, dtype=np.int32)
    keys["arm_id"] = np.asarray(arm_ids, dtype=np.int16)
    keys["stage"] = np.asarray(stages, dtype=np.int8)

    uniq, counts = np.unique(keys, return_counts=True)
    if uniq.size != n_rows:
        dup_mask = counts > 1
        first_dup = uniq[dup_mask][0]
        raise RuntimeError(
            f"Duplicate EventKeys detected in {context_label}: "
            f"{n_rows - uniq.size} duplicate rows across {int(np.sum(dup_mask))} keys; "
            f"first=(shard_hash={int(first_dup['shard_hash'])}, "
            f"source_entry={int(first_dup['source_entry'])}, "
            f"arm_id={int(first_dup['arm_id'])}, stage={int(first_dup['stage'])})"
        )
    return n_rows


def load_gun_batch(
    batch_dir: Path,
    batch_label: str,
    *,
    expected_shards: int,
    workers: int = 8,
    allow_partial: bool = False,
) -> dict[str, Any]:
    """Load all gun shards in a batch in parallel (`spawn`), enforcing exact closure & uniqueness."""
    if not batch_dir.is_dir():
        raise FileNotFoundError(f"Gun batch directory does not exist ({batch_label}): {batch_dir}")

    shard_dirs = sorted(
        p for p in batch_dir.iterdir() if p.is_dir() and (p / "summary.json").is_file()
    )
    if not shard_dirs:
        raise RuntimeError(f"No completed shard directories under {batch_dir}")

    if not allow_partial and len(shard_dirs) != int(expected_shards):
        raise RuntimeError(
            f"Shard count mismatch in {batch_label}: found {len(shard_dirs)}, "
            f"expected {int(expected_shards)} (pass --allow-partial to override)"
        )

    jobs = [str(p) for p in shard_dirs]
    if workers > 1 and len(jobs) > 1:
        mp_ctx = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=min(workers, len(jobs)), mp_context=mp_ctx) as pool:
            parts = list(pool.map(_read_charge_misid_shard, jobs))
    else:
        parts = [_read_charge_misid_shard(j) for j in jobs]

    seen_sids: set[str] = set()
    arm_id_map: dict[int, str] = dict(DEFAULT_ARM_ID_TO_NAME)
    total_events = 0
    total_pairs_checked = 0
    all_misid_mismatches: list[dict[str, Any]] = []
    all_good95_mismatches: list[dict[str, Any]] = []
    q_true_pdg_mismatches = 0
    q_reco_sign_mismatches = 0
    q_reco_invalid_all = 0
    q_reco_invalid_g95 = 0

    for part in parts:
        sid = part["shard_id"]
        if sid in seen_sids:
            raise RuntimeError(f"Duplicate shard_id {sid!r} in {batch_label}")
        seen_sids.add(sid)
        total_events += int(part["n_events"])
        arm_id_map.update(part["arm_id_map"])
        cl = part["closure"]
        total_pairs_checked += int(cl["n_arm_stage_pairs_checked"])
        all_misid_mismatches.extend(cl["misid_mismatches"])
        all_good95_mismatches.extend(cl["good95_mismatches"])
        q_true_pdg_mismatches += int(cl["q_true_pdg_mismatches"])
        q_reco_sign_mismatches += int(cl["q_reco_sign_mismatches"])
        q_reco_invalid_all += int(cl["n_q_reco_zero_or_invalid_all_tracks"])
        q_reco_invalid_g95 += int(cl["n_q_reco_zero_or_invalid_good95"])

    if all_misid_mismatches:
        raise RuntimeError(
            f"summary.json n_charge_misid closure FAILED in {batch_label}: "
            f"{len(all_misid_mismatches)} mismatch(es), first={all_misid_mismatches[0]}"
        )
    if all_good95_mismatches:
        raise RuntimeError(
            f"summary.json n_good95 closure FAILED in {batch_label}: "
            f"{len(all_good95_mismatches)} mismatch(es), first={all_good95_mismatches[0]}"
        )
    if q_true_pdg_mismatches != 0:
        raise RuntimeError(
            f"q_true vs pdg mismatch detected in {batch_label}: {q_true_pdg_mismatches} rows"
        )
    if q_reco_sign_mismatches != 0:
        raise RuntimeError(
            f"q_reco vs sign(qop_fit) mismatch detected in {batch_label}: {q_reco_sign_mismatches} rows"
        )

    t_keys = sorted(set.intersection(*(set(p["tracks"].keys()) for p in parts)))
    tracks = {k: np.concatenate([p["tracks"][k] for p in parts]) for k in t_keys}
    n_rows = verify_zero_duplicate_event_keys(
        tracks["shard_hash"],
        tracks["source_entry"],
        tracks["arm_id"],
        tracks["stage"],
        context_label=f"{batch_label}/tracks_s13",
    )

    arm_name_to_id = {name: aid for aid, name in arm_id_map.items()}
    return {
        "batch_label": batch_label,
        "n_shards": len(parts),
        "expected_shards": int(expected_shards),
        "total_events": int(total_events),
        "n_track_rows": int(n_rows),
        "arm_id_map": arm_id_map,
        "arm_name_to_id": arm_name_to_id,
        "tracks": tracks,
        "integrity": {
            "n_shards_checked": len(parts),
            "n_arm_stage_pairs_checked": int(total_pairs_checked),
            "summary_n_charge_misid_mismatches": 0,
            "summary_n_good95_mismatches": 0,
            "duplicate_event_keys": 0,
            "q_true_pdg_mismatches": int(q_true_pdg_mismatches),
            "q_reco_sign_mismatches": int(q_reco_sign_mismatches),
            "n_q_reco_zero_or_invalid_all_tracks": int(q_reco_invalid_all),
            "n_q_reco_zero_or_invalid_good95": int(q_reco_invalid_g95),
        },
    }


# ---------------------------------------------------------------------------
# Stage 15 Summary Benchmarks (CRLB L2b_width, L1, Empirical IQR68)
# ---------------------------------------------------------------------------


def _interp_log_grid(p_grid: Sequence[float], y_grid: Sequence[float], p_target: float) -> float | None:
    """Exact lookup or log-log interpolation on a sorted positive momentum grid."""
    if not p_grid or len(p_grid) != len(y_grid):
        return None
    p_arr = np.asarray(p_grid, dtype=np.float64)
    y_arr = np.asarray(y_grid, dtype=np.float64)
    idx_exact = np.where(np.isclose(p_arr, p_target, rtol=1.0e-6, atol=1.0e-6))[0]
    if idx_exact.size > 0:
        val = float(y_arr[int(idx_exact[0])])
        return val if math.isfinite(val) else None
    if p_target < p_arr[0] or p_target > p_arr[-1]:
        return None
    log_p = np.log(p_arr)
    valid = np.isfinite(y_arr) & (y_arr > 0.0)
    if np.sum(valid) < 2:
        return None
    val = float(np.exp(np.interp(math.log(p_target), log_p[valid], np.log(y_arr[valid]))))
    return val if math.isfinite(val) else None


def extract_theory_benchmarks(stage15_summary: Mapping[str, Any] | None) -> dict[str, Any]:
    """Extract 40-pt CRLB grid & 14-pt gun Gaussian charge-misid benchmarks from stage15_summary.json."""
    if not stage15_summary:
        return {"present": False, "crlb_grid_40pt": {}, "gun_14pt": {}}

    cg = stage15_summary.get("theory", {}).get("crlb_grid_stage15", {})
    p_grid = [float(p) for p in cg.get("p_grid_GeV", [])]
    if not p_grid:
        return {"present": False, "crlb_grid_40pt": {}, "gun_14pt": {}}

    l2b_3st = [float(v) for v in cg.get("3st", {}).get("aperture_mix_iqr68", {}).get("L2b_width", [])]
    l2b_4st = [float(v) for v in cg.get("4st_pb", {}).get("aperture_mix_iqr68", {}).get("L2b_width", [])]
    analytic = cg.get("analytic", {})
    l1_3st = [float(v) for v in analytic.get("L1_clean", [])]
    l1_4st = [float(v) for v in analytic.get("L1_4st_pb", [])]

    p_l2b_3st = [gaussian_charge_misid_prob(s) for s in l2b_3st]
    p_l1_3st = [gaussian_charge_misid_prob(s) for s in l1_3st]
    p_l2b_4st = [gaussian_charge_misid_prob(s) for s in l2b_4st]
    p_l1_4st = [gaussian_charge_misid_prob(s) for s in l1_4st]

    gun_3st: dict[str, Any] = {}
    gun_4st: dict[str, Any] = {}
    for p_gev in ENERGIES_14PT_GEV:
        ek = energy_key(p_gev)
        s_l2b_3 = _interp_log_grid(p_grid, l2b_3st, p_gev)
        s_l1_3 = _interp_log_grid(p_grid, l1_3st, p_gev)
        gun_3st[ek] = {
            "beam_p_GeV": float(p_gev),
            "L2b_width_mix_iqr68": s_l2b_3,
            "p_l2b_gauss": gaussian_charge_misid_prob(s_l2b_3),
            "L1_clean": s_l1_3,
            "p_l1_gauss": gaussian_charge_misid_prob(s_l1_3),
        }
        s_l2b_4 = _interp_log_grid(p_grid, l2b_4st, p_gev)
        s_l1_4 = _interp_log_grid(p_grid, l1_4st, p_gev)
        gun_4st[ek] = {
            "beam_p_GeV": float(p_gev),
            "L2b_width_mix_iqr68": s_l2b_4,
            "p_l2b_gauss": gaussian_charge_misid_prob(s_l2b_4),
            "L1_4st_pb": s_l1_4,
            "p_l1_gauss": gaussian_charge_misid_prob(s_l1_4),
        }

    return {
        "present": True,
        "crlb_grid_40pt": {
            "p_grid_GeV": p_grid,
            "3st": {
                "L2b_width_mix_iqr68": l2b_3st,
                "p_l2b_gauss": p_l2b_3st,
                "L1_clean": l1_3st,
                "p_l1_gauss": p_l1_3st,
                "thresholds_l2b_GeV": compute_all_thresholds(p_grid, p_l2b_3st),
                "thresholds_l1_GeV": compute_all_thresholds(p_grid, p_l1_3st),
            },
            "4st_pb": {
                "L2b_width_mix_iqr68": l2b_4st,
                "p_l2b_gauss": p_l2b_4st,
                "L1_4st_pb": l1_4st,
                "p_l1_gauss": p_l1_4st,
                "thresholds_l2b_GeV": compute_all_thresholds(p_grid, p_l2b_4st),
                "thresholds_l1_GeV": compute_all_thresholds(p_grid, p_l1_4st),
            },
        },
        "gun_14pt": {
            "energies_GeV": list(ENERGIES_14PT_GEV),
            "3st": {"by_energy": gun_3st},
            "4st_pb": {"by_energy": gun_4st},
        },
    }


def lookup_stage15_emp_iqr68(
    stage15_summary: Mapping[str, Any] | None,
    *,
    batch_key: str,
    selection_name: str,
    arm_name: str,
    stage_name: str,
    e_key: str,
) -> float | None:
    """Look up Stage 15 empirical `iqr68` for an exact (batch, selection, arm, stage, energy)."""
    if not stage15_summary:
        return None
    s15_batch_key = "scan3st_s15_b1" if batch_key == "scan3st" else "scan4st_s15_b2"
    b_block = stage15_summary.get(s15_batch_key)
    if not isinstance(b_block, Mapping):
        return None
    sel_block = b_block.get("selections", {}).get(selection_name)
    if not isinstance(sel_block, Mapping):
        return None
    arm_stage_block = sel_block.get("arms", {}).get(f"{arm_name}__{stage_name}")
    if not isinstance(arm_stage_block, Mapping):
        return None
    e_block = arm_stage_block.get("by_energy", {}).get(e_key)
    if not isinstance(e_block, Mapping):
        return None
    iqr_val = e_block.get("iqr68")
    if isinstance(iqr_val, Mapping):
        iqr_val = iqr_val.get("value")
    if iqr_val is None:
        return None
    fval = float(iqr_val)
    return fval if (math.isfinite(fval) and fval > 0.0) else None


# ---------------------------------------------------------------------------
# Selection Masks & Core Per-Stratum Charge Mis-ID Evaluation
# ---------------------------------------------------------------------------


def build_selection_mask(
    tracks: Mapping[str, np.ndarray],
    *,
    topology: str,
    selection_name: str,
) -> np.ndarray:
    """Return boolean mask for `full_station_good95`, `inclusive_good95`, or `all_reconstructed`."""
    has_track = tracks["has_track"].astype(np.bool_)
    if selection_name == SELECTION_ALL_RECO:
        return has_track
    is_g95 = has_track & tracks["is_good95"].astype(np.bool_)
    if selection_name == SELECTION_INCLUSIVE:
        return is_g95
    if selection_name == SELECTION_FULL_STATION:
        if topology == "4st":
            return is_g95 & tracks["has_full_4st"].astype(np.bool_)
        if topology == "3st":
            return is_g95 & tracks["has_full_3st"].astype(np.bool_)
        raise ValueError(f"Unknown topology: {topology!r}")
    raise ValueError(f"Unknown selection_name: {selection_name!r}")


def compute_kf_gaussian_expectation(
    qop_truth: np.ndarray,
    err_qop_fit: np.ndarray,
) -> tuple[float | None, int]:
    """Per-track KF Gaussian-mixture charge-flip expectation: mean(0.5*erfc(|q/p|/(sqrt(2)*err)))."""
    qt = np.abs(np.asarray(qop_truth, dtype=np.float64))
    ef = np.asarray(err_qop_fit, dtype=np.float64)
    valid = np.isfinite(qt) & (qt > 0.0) & np.isfinite(ef) & (ef > 0.0)
    n_valid = int(np.sum(valid))
    if n_valid == 0:
        return None, 0
    z = qt[valid] / (math.sqrt(2.0) * ef[valid])
    probs = 0.5 * _erfc_vec(z)
    return float(np.mean(probs)), n_valid


def evaluate_charge_misid_stratum(
    tracks: Mapping[str, np.ndarray],
    mask: np.ndarray,
    *,
    n_events_total: int | None = None,
    beam_p_gev: float | None = None,
    emp_iqr68_stage15: float | None = None,
    crlb_l2b_width: float | None = None,
    crlb_l1: float | None = None,
) -> dict[str, Any]:
    """Compute exact charge mis-ID rates, CIs, charge asymmetry, and Gaussian benchmarks."""
    sel_mask = np.asarray(mask, dtype=np.bool_)
    n_selected = int(np.sum(sel_mask))

    q_true = tracks["q_true"][sel_mask].astype(np.int8)
    q_reco = tracks["q_reco"][sel_mask].astype(np.int8)
    qop_fit = tracks["qop_fit"][sel_mask].astype(np.float64)
    qop_truth = tracks["qop_truth_GeVinv"][sel_mask].astype(np.float64)
    err_qop_fit = tracks["err_qop_fit"][sel_mask].astype(np.float64)
    purity = tracks["purity"][sel_mask].astype(np.float64)
    res_qop = tracks["res_qop_norm"][sel_mask].astype(np.float64)

    q_true_valid = np.isin(q_true, (-1, 1))
    qop_valid = np.isfinite(qop_fit) & (qop_fit != 0.0)
    q_reco_valid = np.isin(q_reco, (-1, 1)) & qop_valid

    valid_charge = q_true_valid & q_reco_valid
    misid = valid_charge & (q_reco != q_true)

    denom = int(np.sum(valid_charge))
    k_misid = int(np.sum(misid))
    n_q_reco_invalid = int(np.sum(~q_reco_valid))
    n_q_true_invalid = int(np.sum(~q_true_valid))
    n_purity_lt_070 = int(np.sum(np.isfinite(purity) & (purity < 0.70)))

    rec = binomial_rate_record(k_misid, denom, n_q_reco_zero_or_invalid=n_q_reco_invalid)
    rec["n_selected"] = n_selected
    rec["n_q_true_invalid"] = n_q_true_invalid
    rec["n_purity_lt_070"] = n_purity_lt_070
    if n_events_total is not None:
        rec["n_events_total"] = int(n_events_total)
    if beam_p_gev is not None:
        rec["beam_p_GeV"] = float(beam_p_gev)

    # Separate mu+ (q_true == +1) & mu- (q_true == -1)
    m_pos_all = q_true == 1
    m_neg_all = q_true == -1
    m_pos = valid_charge & m_pos_all
    m_neg = valid_charge & m_neg_all
    denom_pos = int(np.sum(m_pos))
    k_pos = int(np.sum(m_pos & (q_reco != q_true)))
    inv_pos = int(np.sum(m_pos_all & (~q_reco_valid)))
    denom_neg = int(np.sum(m_neg))
    k_neg = int(np.sum(m_neg & (q_reco != q_true)))
    inv_neg = int(np.sum(m_neg_all & (~q_reco_valid)))

    mup_rec = binomial_rate_record(k_pos, denom_pos, n_q_reco_zero_or_invalid=inv_pos)
    mum_rec = binomial_rate_record(k_neg, denom_neg, n_q_reco_zero_or_invalid=inv_neg)
    rec["mup"] = mup_rec
    rec["mum"] = mum_rec

    r_pos = mup_rec["rate"]
    r_neg = mum_rec["rate"]
    rec["charge_asymmetry"] = {
        "diff_mup_minus_mum": (
            float(r_pos - r_neg) if (r_pos is not None and r_neg is not None) else None
        ),
        "ratio_mup_over_mum": (
            float(r_pos / r_neg) if (r_pos is not None and r_neg is not None and r_neg > 0.0) else None
        ),
        "fisher_exact_p": exact_fisher_2x2_pvalue(k_pos, denom_pos, k_neg, denom_neg),
    }

    # Gaussian & CRLB benchmarks
    p_kf_gauss, n_kf_valid = compute_kf_gaussian_expectation(
        qop_truth[valid_charge], err_qop_fit[valid_charge]
    )
    if emp_iqr68_stage15 is not None:
        emp_iqr68 = float(emp_iqr68_stage15)
        emp_iqr68_source = "stage15_summary"
    else:
        emp_iqr68 = _iqr68_half_np(res_qop[valid_charge])
        emp_iqr68_source = "local_compact_root" if emp_iqr68 is not None else "unavailable"

    p_emp_iqr_gauss = gaussian_charge_misid_prob(emp_iqr68)
    p_l2b_gauss = gaussian_charge_misid_prob(crlb_l2b_width)
    p_l1_gauss = gaussian_charge_misid_prob(crlb_l1)

    obs_rate = rec["rate"]

    def _excess(bench: float | None) -> float | None:
        if k_misid <= 0 or obs_rate is None or bench is None or bench <= 0.0:
            return None
        val = float(obs_rate / bench)
        return val if math.isfinite(val) else None

    rec["benchmarks"] = {
        "p_kf_gauss": p_kf_gauss,
        "n_kf_gauss_valid": int(n_kf_valid),
        "emp_iqr68": emp_iqr68,
        "emp_iqr68_source": emp_iqr68_source,
        "p_emp_iqr_gauss": p_emp_iqr_gauss,
        "crlb_l2b_width_mix_iqr68": float(crlb_l2b_width) if crlb_l2b_width is not None else None,
        "p_l2b_gauss": p_l2b_gauss,
        "crlb_l1": float(crlb_l1) if crlb_l1 is not None else None,
        "p_l1_gauss": p_l1_gauss,
        "obs_over_kf_gauss": _excess(p_kf_gauss),
        "obs_over_l2b_gauss": _excess(p_l2b_gauss),
        "obs_over_emp_iqr_gauss": _excess(p_emp_iqr_gauss),
        "obs_over_l1_gauss": _excess(p_l1_gauss),
    }
    return rec


def analyze_arm_config(
    batch_data: Mapping[str, Any],
    spec: Mapping[str, Any],
    *,
    stage15_summary: Mapping[str, Any] | None,
    theory_benchmarks: Mapping[str, Any],
) -> dict[str, Any]:
    """Compute complete stage x selection x energy tables + thresholds for one arm."""
    tracks = batch_data["tracks"]
    arm_name = str(spec["arm_name"])
    topology = str(spec["topology"])
    batch_key = str(spec["batch"])
    arm_id = batch_data["arm_name_to_id"].get(arm_name)

    if arm_id is None:
        return {
            "present": False,
            "batch": batch_key,
            "arm_name": arm_name,
            "topology": topology,
            "rotated": bool(spec["rotated"]),
            "direction": str(spec["direction"]),
            "label": str(spec["label"]),
            "stages": {},
        }

    m_arm = tracks["arm_id"].astype(np.int16) == int(arm_id)
    if not np.any(m_arm):
        return {
            "present": False,
            "batch": batch_key,
            "arm_name": arm_name,
            "topology": topology,
            "rotated": bool(spec["rotated"]),
            "direction": str(spec["direction"]),
            "label": str(spec["label"]),
            "stages": {},
        }

    # Slice once to this arm for speed
    arm_tracks = {k: v[m_arm] for k, v in tracks.items()}
    avail_stage_ids = sorted(int(s) for s in np.unique(arm_tracks["stage"]))
    ordered_stage_ids = [sid for sid in (1, 0, 2) if sid in avail_stage_ids]

    theo_gun = theory_benchmarks.get("gun_14pt", {}).get(
        "4st_pb" if topology == "4st" else "3st", {}
    ).get("by_energy", {})

    stages_out: dict[str, Any] = {}
    for sid in ordered_stage_ids:
        sname = STAGE_ID_TO_NAME.get(sid, f"stage_{sid}")
        m_stage = arm_tracks["stage"].astype(np.int8) == sid
        st_tracks = {k: v[m_stage] for k, v in arm_tracks.items()}
        beam_p_arr = st_tracks["beam_p_GeV"].astype(np.float64)
        uniq_p = sorted(float(p) for p in np.unique(np.round(beam_p_arr, 4)) if math.isfinite(p))

        selections_out: dict[str, Any] = {}
        for sel_name in SELECTION_NAMES:
            sel_mask_all = build_selection_mask(st_tracks, topology=topology, selection_name=sel_name)
            by_energy: dict[str, Any] = {}
            rates_seq: list[float | None] = []
            ci_lo_seq: list[float | None] = []
            ci_hi_seq: list[float | None] = []

            for p_gev in uniq_p:
                ek = energy_key(p_gev)
                m_e = np.isclose(beam_p_arr, p_gev, rtol=1.0e-4, atol=1.0e-3)
                n_ev_e = int(np.sum(m_e))
                m_esel = m_e & sel_mask_all

                emp_iqr = lookup_stage15_emp_iqr68(
                    stage15_summary,
                    batch_key=batch_key,
                    selection_name=sel_name,
                    arm_name=arm_name,
                    stage_name=sname,
                    e_key=ek,
                )
                tb_e = theo_gun.get(ek, {})
                crlb_l2b = tb_e.get("L2b_width_mix_iqr68")
                crlb_l1 = tb_e.get("L1_4st_pb" if topology == "4st" else "L1_clean")

                e_rec = evaluate_charge_misid_stratum(
                    st_tracks,
                    m_esel,
                    n_events_total=n_ev_e,
                    beam_p_gev=p_gev,
                    emp_iqr68_stage15=emp_iqr,
                    crlb_l2b_width=crlb_l2b,
                    crlb_l1=crlb_l1,
                )
                by_energy[ek] = e_rec
                rates_seq.append(e_rec["rate"])
                ci_lo_seq.append(e_rec["ci95_cp"][0])
                ci_hi_seq.append(e_rec["ci95_cp"][1])

            pooled: dict[str, Any] = {}
            for w_name, p_lo, p_hi in ENERGY_WINDOWS:
                m_w = (beam_p_arr >= p_lo - 1.0e-3) & (beam_p_arr <= p_hi + 1.0e-3)
                pooled[w_name] = evaluate_charge_misid_stratum(
                    st_tracks,
                    m_w & sel_mask_all,
                    n_events_total=int(np.sum(m_w)),
                )

            thresholds = compute_all_thresholds(
                uniq_p,
                rates_seq,
                ci_lo_rates=ci_lo_seq,
                ci_hi_rates=ci_hi_seq,
            )

            selections_out[sel_name] = {
                "energies_GeV": uniq_p,
                "by_energy": by_energy,
                "pooled": pooled,
                "thresholds_GeV": thresholds,
            }

        stages_out[sname] = {
            "stage_id": sid,
            "stage_name": sname,
            "selections": selections_out,
        }

    return {
        "present": True,
        "batch": batch_key,
        "arm_id": int(arm_id),
        "arm_name": arm_name,
        "topology": topology,
        "rotated": bool(spec["rotated"]),
        "direction": str(spec["direction"]),
        "label": str(spec["label"]),
        "stages": stages_out,
    }


# ---------------------------------------------------------------------------
# Exact Event-Paired Comparisons (McNemar) & Cross-Topology Ratios
# ---------------------------------------------------------------------------


def _pair_arm_indices(
    tracks_a: Mapping[str, np.ndarray],
    tracks_b: Mapping[str, np.ndarray],
) -> tuple[np.ndarray, np.ndarray]:
    """Exact inner join on unique (shard_hash, source_entry) returning aligned index arrays."""
    na = int(tracks_a["source_entry"].size)
    nb = int(tracks_b["source_entry"].size)
    if na == 0 or nb == 0:
        return np.empty(0, dtype=np.int64), np.empty(0, dtype=np.int64)

    key_dt = np.dtype([("shard_hash", np.uint64), ("source_entry", np.int32)])
    ka = np.empty(na, dtype=key_dt)
    ka["shard_hash"] = tracks_a["shard_hash"].astype(np.uint64)
    ka["source_entry"] = tracks_a["source_entry"].astype(np.int32)

    kb = np.empty(nb, dtype=key_dt)
    kb["shard_hash"] = tracks_b["shard_hash"].astype(np.uint64)
    kb["source_entry"] = tracks_b["source_entry"].astype(np.int32)

    _, idx_a, idx_b = np.intersect1d(ka, kb, assume_unique=True, return_indices=True)
    return idx_a.astype(np.int64), idx_b.astype(np.int64)


def _compute_paired_2x2_record(
    flip_a: np.ndarray,
    flip_b: np.ndarray,
    *,
    label_a: str,
    label_b: str,
    beam_p_gev: float | None = None,
) -> dict[str, Any]:
    """Build exact 2x2 McNemar paired charge mis-ID comparison record."""
    fa = np.asarray(flip_a, dtype=np.bool_)
    fb = np.asarray(flip_b, dtype=np.bool_)
    n_paired = int(fa.size)

    n_both_ok = int(np.sum((~fa) & (~fb)))
    n_a_ok_b_flip = int(np.sum((~fa) & fb))
    n_a_flip_b_ok = int(np.sum(fa & (~fb)))
    n_both_flip = int(np.sum(fa & fb))
    n_disc = n_a_ok_b_flip + n_a_flip_b_ok

    p_a = (float(n_a_flip_b_ok + n_both_flip) / float(n_paired)) if n_paired > 0 else None
    p_b = (float(n_a_ok_b_flip + n_both_flip) / float(n_paired)) if n_paired > 0 else None
    ci_a = list(clopper_pearson_interval(n_a_flip_b_ok + n_both_flip, n_paired))
    ci_b = list(clopper_pearson_interval(n_a_ok_b_flip + n_both_flip, n_paired))
    mcnemar_p = exact_mcnemar_pvalue(n_a_ok_b_flip, n_a_flip_b_ok) if n_paired > 0 else None
    diff_b_minus_a = (float(p_b - p_a) if (p_a is not None and p_b is not None) else None)
    b_over_a = (float(p_b / p_a) if (p_a is not None and p_b is not None and p_a > 0.0) else None)
    a_over_b = (float(p_a / p_b) if (p_a is not None and p_b is not None and p_b > 0.0) else None)

    out: dict[str, Any] = {
        "n_paired": n_paired,
        "n_both_ok": n_both_ok,
        f"n_{label_a}_ok_{label_b}_flip": n_a_ok_b_flip,
        f"n_{label_a}_flip_{label_b}_ok": n_a_flip_b_ok,
        "n_both_flip": n_both_flip,
        "n_discordant": n_disc,
        "mcnemar_exact_p": mcnemar_p,
        f"p_{label_a}": p_a,
        f"ci95_cp_{label_a}": ci_a,
        f"p_{label_b}": p_b,
        f"ci95_cp_{label_b}": ci_b,
        f"diff_{label_b}_minus_{label_a}": diff_b_minus_a,
        f"{label_b}_over_{label_a}": b_over_a,
        f"{label_a}_over_{label_b}": a_over_b,
    }
    if beam_p_gev is not None:
        out["beam_p_GeV"] = float(beam_p_gev)
    return out


def compute_paired_arm_comparison(
    batch_data: Mapping[str, Any],
    *,
    arm_a_name: str,
    topology_a: str,
    label_a: str,
    arm_b_name: str,
    topology_b: str,
    label_b: str,
) -> dict[str, Any]:
    """Event-paired comparison between two arms in the same gun batch across stages & selections."""
    tracks = batch_data["tracks"]
    aid_a = batch_data["arm_name_to_id"].get(arm_a_name)
    aid_b = batch_data["arm_name_to_id"].get(arm_b_name)
    if aid_a is None or aid_b is None:
        return {
            "present": False,
            "arm_a": arm_a_name,
            "arm_b": arm_b_name,
            "stages": {},
        }

    arm_id_arr = tracks["arm_id"].astype(np.int16)
    stage_arr = tracks["stage"].astype(np.int8)
    stages_out: dict[str, Any] = {}

    for sname in PRIMARY_STAGE_NAMES:
        sid = STAGE_NAME_TO_ID[sname]
        ma = (arm_id_arr == int(aid_a)) & (stage_arr == sid)
        mb = (arm_id_arr == int(aid_b)) & (stage_arr == sid)
        if not np.any(ma) or not np.any(mb):
            continue

        ta = {k: v[ma] for k, v in tracks.items()}
        tb = {k: v[mb] for k, v in tracks.items()}
        idx_a, idx_b = _pair_arm_indices(ta, tb)
        if idx_a.size == 0:
            continue

        pa = {k: v[idx_a] for k, v in ta.items()}
        pb = {k: v[idx_b] for k, v in tb.items()}

        q_true_a = pa["q_true"].astype(np.int8)
        q_reco_a = pa["q_reco"].astype(np.int8)
        qop_a = pa["qop_fit"].astype(np.float64)
        valid_a = np.isin(q_true_a, (-1, 1)) & np.isin(q_reco_a, (-1, 1)) & np.isfinite(qop_a) & (qop_a != 0.0)
        flip_a_all = q_reco_a != q_true_a

        q_true_b = pb["q_true"].astype(np.int8)
        q_reco_b = pb["q_reco"].astype(np.int8)
        qop_b = pb["qop_fit"].astype(np.float64)
        valid_b = np.isin(q_true_b, (-1, 1)) & np.isin(q_reco_b, (-1, 1)) & np.isfinite(qop_b) & (qop_b != 0.0)
        flip_b_all = q_reco_b != q_true_b

        beam_p_arr = pa["beam_p_GeV"].astype(np.float64)
        uniq_p = sorted(float(p) for p in np.unique(np.round(beam_p_arr, 4)) if math.isfinite(p))

        selections_out: dict[str, Any] = {}
        for sel_name in SELECTION_NAMES:
            sel_a = build_selection_mask(pa, topology=topology_a, selection_name=sel_name) & valid_a
            sel_b = build_selection_mask(pb, topology=topology_b, selection_name=sel_name) & valid_b
            both_sel = sel_a & sel_b

            by_energy: dict[str, Any] = {}
            for p_gev in uniq_p:
                ek = energy_key(p_gev)
                m_e = both_sel & np.isclose(beam_p_arr, p_gev, rtol=1.0e-4, atol=1.0e-3)
                by_energy[ek] = _compute_paired_2x2_record(
                    flip_a_all[m_e],
                    flip_b_all[m_e],
                    label_a=label_a,
                    label_b=label_b,
                    beam_p_gev=p_gev,
                )

            pooled: dict[str, Any] = {}
            for w_name, p_lo, p_hi in ENERGY_WINDOWS:
                m_w = both_sel & (beam_p_arr >= p_lo - 1.0e-3) & (beam_p_arr <= p_hi + 1.0e-3)
                pooled[w_name] = _compute_paired_2x2_record(
                    flip_a_all[m_w],
                    flip_b_all[m_w],
                    label_a=label_a,
                    label_b=label_b,
                )

            selections_out[sel_name] = {
                "energies_GeV": uniq_p,
                "by_energy": by_energy,
                "pooled": pooled,
            }

        stages_out[sname] = {"selections": selections_out}

    return {
        "present": bool(stages_out),
        "batch": batch_data["batch_label"],
        "arm_a": arm_a_name,
        "arm_b": arm_b_name,
        "label_a": label_a,
        "label_b": label_b,
        "stages": stages_out,
    }


def compute_cross_topology_comparison(
    cfg_3st: Mapping[str, Any],
    cfg_4st: Mapping[str, Any],
) -> dict[str, Any]:
    """Compare 3ST vs 4ST charge mis-ID rates across all 14 energies, stages, and selections."""
    stages_out: dict[str, Any] = {}
    for sname in PRIMARY_STAGE_NAMES:
        st3 = cfg_3st.get("stages", {}).get(sname)
        st4 = cfg_4st.get("stages", {}).get(sname)
        if not st3 or not st4:
            continue
        selections_out: dict[str, Any] = {}
        for sel_name in SELECTION_NAMES:
            s3 = st3.get("selections", {}).get(sel_name, {})
            s4 = st4.get("selections", {}).get(sel_name, {})
            e3_map = s3.get("by_energy", {})
            e4_map = s4.get("by_energy", {})
            common_p = sorted(
                set(float(v) for v in s3.get("energies_GeV", []))
                & set(float(v) for v in s4.get("energies_GeV", []))
            )
            by_energy: dict[str, Any] = {}
            for p_gev in common_p:
                ek = energy_key(p_gev)
                r3 = e3_map[ek]
                r4 = e4_map[ek]
                rate3 = r3["rate"]
                rate4 = r4["rate"]
                ratio_3_over_4 = (
                    float(rate3 / rate4)
                    if (rate3 is not None and rate4 is not None and rate4 > 0.0)
                    else None
                )
                ratio_4_over_3 = (
                    float(rate4 / rate3)
                    if (rate3 is not None and rate4 is not None and rate3 > 0.0)
                    else None
                )
                by_energy[ek] = {
                    "beam_p_GeV": float(p_gev),
                    "denom_3st": int(r3["denom"]),
                    "k_3st": int(r3["k_misid"]),
                    "rate_3st": rate3,
                    "ci95_cp_3st": r3["ci95_cp"],
                    "denom_4st": int(r4["denom"]),
                    "k_4st": int(r4["k_misid"]),
                    "rate_4st": rate4,
                    "ci95_cp_4st": r4["ci95_cp"],
                    "3st_over_4st": ratio_3_over_4,
                    "4st_over_3st": ratio_4_over_3,
                    "fisher_exact_p": exact_fisher_2x2_pvalue(
                        int(r3["k_misid"]), int(r3["denom"]), int(r4["k_misid"]), int(r4["denom"])
                    ),
                }
            selections_out[sel_name] = {
                "energies_GeV": common_p,
                "by_energy": by_energy,
            }
        stages_out[sname] = {"selections": selections_out}
    return {
        "arm_3st": cfg_3st.get("arm_name"),
        "arm_4st": cfg_4st.get("arm_name"),
        "stages": stages_out,
    }


# ---------------------------------------------------------------------------
# Deep Forensics of Charge-Flipped Tracks (`flipped_track_forensics`)
# ---------------------------------------------------------------------------


def _dist_quantiles(arr: np.ndarray) -> dict[str, Any]:
    clean = np.asarray(arr, dtype=np.float64)
    clean = clean[np.isfinite(clean)]
    if clean.size == 0:
        return {"n_valid": 0, "median": None, "mean": None, "p16": None, "p84": None}
    q16, q50, q84 = np.quantile(clean, [0.16, 0.50, 0.84])
    return {
        "n_valid": int(clean.size),
        "median": float(q50),
        "mean": float(np.mean(clean)),
        "p16": float(q16),
        "p84": float(q84),
    }


def _summarize_track_group(
    tracks: Mapping[str, np.ndarray],
    mask: np.ndarray,
    *,
    topology: str,
) -> dict[str, Any]:
    """Compute compact physical & fit forensics for a subset of tracks (flipped or correct)."""
    m = np.asarray(mask, dtype=np.bool_)
    n = int(np.sum(m))
    if n == 0:
        return {
            "n_tracks": 0,
            "rmax_hit_mm": _dist_quantiles(np.empty(0)),
            "abs_s1_x_ge_45_frac": None,
            "n_abs_s1_x_ge_45": 0,
            "n_s1_x_valid": 0,
            "abs_x0_ge_45_frac": None,
            "chi2_ndof": {**_dist_quantiles(np.empty(0)), "frac_ge_25": None},
            "n_meas": {"median": None, "mean": None},
            "n_outliers": {"median": None, "mean": None, "frac_gt_0": None},
            "purity": {"median": None, "mean": None, "frac_lt_070": None},
            "refit_ok_frac": None,
            "abs_qop_fit_over_truth": _dist_quantiles(np.empty(0)),
            "abs_pull_qop_true": _dist_quantiles(np.empty(0)),
            "pull_classification": {
                "n_pull_valid": 0,
                "n_pull_le_3": 0,
                "frac_pull_le_3": None,
                "n_pull_gt_3": 0,
                "frac_pull_gt_3": None,
                "n_pull_gt_5": 0,
                "frac_pull_gt_5": None,
            },
            "good95_pass_frac": None,
            "full_station_pass_frac": None,
        }

    rmax = tracks["rmax_hit_mm"][m].astype(np.float64)
    s1_x = tracks["s1_x_F_mm"][m].astype(np.float64)
    x0 = tracks["x0_F_mm"][m].astype(np.float64)
    chi2 = tracks["chi2_ndof"][m].astype(np.float64)
    n_meas = tracks["n_meas"][m].astype(np.float64)
    n_out = tracks["n_outliers"][m].astype(np.float64)
    purity = tracks["purity"][m].astype(np.float64)
    refit_ok = tracks["refit_ok"][m].astype(np.bool_)
    qop_fit = tracks["qop_fit"][m].astype(np.float64)
    qop_truth = tracks["qop_truth_GeVinv"][m].astype(np.float64)
    pull = tracks["pull_qop_true"][m].astype(np.float64)
    is_g95 = tracks["is_good95"][m].astype(np.bool_)
    full_st = (
        tracks["has_full_4st"][m].astype(np.bool_)
        if topology == "4st"
        else tracks["has_full_3st"][m].astype(np.bool_)
    )

    s1x_fin = np.isfinite(s1_x)
    n_s1x_valid = int(np.sum(s1x_fin))
    n_s1x_frame = int(np.sum(s1x_fin & (np.abs(s1_x) >= 45.0)))
    x0_fin = np.isfinite(x0)
    n_x0_valid = int(np.sum(x0_fin))
    n_x0_frame = int(np.sum(x0_fin & (np.abs(x0) >= 45.0)))

    chi2_fin = chi2[np.isfinite(chi2)]
    chi2_q = _dist_quantiles(chi2_fin)
    chi2_q["frac_ge_25"] = float(np.mean(chi2_fin >= 25.0)) if chi2_fin.size > 0 else None

    pur_fin = purity[np.isfinite(purity)]

    valid_ratio = np.isfinite(qop_fit) & np.isfinite(qop_truth) & (np.abs(qop_truth) > 0.0)
    abs_qop_ratio = (
        np.abs(qop_fit[valid_ratio]) / np.abs(qop_truth[valid_ratio])
        if np.any(valid_ratio)
        else np.empty(0, dtype=np.float64)
    )

    abs_pull = np.abs(pull[np.isfinite(pull)])
    n_pull = int(abs_pull.size)
    n_le_3 = int(np.sum(abs_pull <= 3.0))
    n_gt_3 = int(np.sum(abs_pull > 3.0))
    n_gt_5 = int(np.sum(abs_pull > 5.0))

    return {
        "n_tracks": n,
        "rmax_hit_mm": _dist_quantiles(rmax),
        "abs_s1_x_ge_45_frac": (float(n_s1x_frame) / float(n_s1x_valid)) if n_s1x_valid > 0 else None,
        "n_abs_s1_x_ge_45": n_s1x_frame,
        "n_s1_x_valid": n_s1x_valid,
        "abs_x0_ge_45_frac": (float(n_x0_frame) / float(n_x0_valid)) if n_x0_valid > 0 else None,
        "chi2_ndof": chi2_q,
        "n_meas": {
            "median": float(np.median(n_meas)),
            "mean": float(np.mean(n_meas)),
        },
        "n_outliers": {
            "median": float(np.median(n_out)),
            "mean": float(np.mean(n_out)),
            "frac_gt_0": float(np.mean(n_out > 0.0)),
        },
        "purity": {
            "median": float(np.median(pur_fin)) if pur_fin.size > 0 else None,
            "mean": float(np.mean(pur_fin)) if pur_fin.size > 0 else None,
            "frac_lt_070": float(np.mean(pur_fin < 0.70)) if pur_fin.size > 0 else None,
        },
        "refit_ok_frac": float(np.mean(refit_ok)),
        "abs_qop_fit_over_truth": _dist_quantiles(abs_qop_ratio),
        "abs_pull_qop_true": _dist_quantiles(abs_pull),
        "pull_classification": {
            "n_pull_valid": n_pull,
            "n_pull_le_3": n_le_3,
            "frac_pull_le_3": (float(n_le_3) / float(n_pull)) if n_pull > 0 else None,
            "n_pull_gt_3": n_gt_3,
            "frac_pull_gt_3": (float(n_gt_3) / float(n_pull)) if n_pull > 0 else None,
            "n_pull_gt_5": n_gt_5,
            "frac_pull_gt_5": (float(n_gt_5) / float(n_pull)) if n_pull > 0 else None,
        },
        "good95_pass_frac": float(np.mean(is_g95)),
        "full_station_pass_frac": float(np.mean(full_st)),
    }


def _compute_radial_breakdown(
    tracks: Mapping[str, np.ndarray],
    valid_charge_mask: np.ndarray,
    misid_mask: np.ndarray,
) -> dict[str, Any]:
    """Compute charge mis-ID rates split by |s1_x_F_mm| (thin Si vs frame) and rmax_hit_mm bins."""
    vc = np.asarray(valid_charge_mask, dtype=np.bool_)
    fl = np.asarray(misid_mask, dtype=np.bool_)
    s1_x = tracks["s1_x_F_mm"].astype(np.float64)
    rmax = tracks["rmax_hit_mm"].astype(np.float64)
    qop_truth = tracks["qop_truth_GeVinv"].astype(np.float64)
    err_qop = tracks["err_qop_fit"].astype(np.float64)

    def _bin_rec(sub_mask: np.ndarray) -> dict[str, Any]:
        m = vc & sub_mask
        n = int(np.sum(m))
        k = int(np.sum(m & fl))
        rec = binomial_rate_record(k, n)
        p_kf, n_kf = compute_kf_gaussian_expectation(qop_truth[m], err_qop[m])
        rec["p_kf_gauss"] = p_kf
        rec["n_kf_gauss_valid"] = n_kf
        return rec

    s1x_fin = np.isfinite(s1_x)
    m_thin = s1x_fin & (np.abs(s1_x) < 45.0)
    m_frame = s1x_fin & (np.abs(s1_x) >= 45.0)
    m_s1x_miss = ~s1x_fin

    rec_thin = _bin_rec(m_thin)
    rec_frame = _bin_rec(m_frame)
    rec_s1x_miss = _bin_rec(m_s1x_miss)

    rmax_fin = np.isfinite(rmax)
    rec_r_lt50 = _bin_rec(rmax_fin & (rmax < 50.0))
    rec_r_50_80 = _bin_rec(rmax_fin & (rmax >= 50.0) & (rmax < 80.0))
    rec_r_80_95 = _bin_rec(rmax_fin & (rmax >= 80.0) & (rmax <= 95.0))
    rec_r_gt95 = _bin_rec(rmax_fin & (rmax > 95.0))
    rec_r_miss = _bin_rec(~rmax_fin)

    return {
        "by_abs_s1_x_mm": {
            "thin_si_lt_45": rec_thin,
            "frame_ge_45": rec_frame,
            "s1x_missing": rec_s1x_miss,
            "fisher_exact_p_thin_vs_frame": exact_fisher_2x2_pvalue(
                rec_thin["k_misid"], rec_thin["denom"], rec_frame["k_misid"], rec_frame["denom"]
            ),
        },
        "by_rmax_hit_mm": {
            "rmax_lt_50": rec_r_lt50,
            "rmax_50_80": rec_r_50_80,
            "rmax_80_95": rec_r_80_95,
            "rmax_gt_95": rec_r_gt95,
            "rmax_missing": rec_r_miss,
        },
    }


def compute_flipped_track_forensics(
    batch_data: Mapping[str, Any],
    spec: Mapping[str, Any],
) -> dict[str, Any]:
    """Deep flipped-vs-correct track forensics and radial/frame breakdown for one primary config."""
    tracks = batch_data["tracks"]
    arm_name = str(spec["arm_name"])
    topology = str(spec["topology"])
    arm_id = batch_data["arm_name_to_id"].get(arm_name)
    if arm_id is None:
        return {"present": False, "stages": {}}

    m_arm = tracks["arm_id"].astype(np.int16) == int(arm_id)
    if not np.any(m_arm):
        return {"present": False, "stages": {}}
    arm_tracks = {k: v[m_arm] for k, v in tracks.items()}

    stages_out: dict[str, Any] = {}
    for sname in PRIMARY_STAGE_NAMES:
        sid = STAGE_NAME_TO_ID[sname]
        m_st = arm_tracks["stage"].astype(np.int8) == sid
        if not np.any(m_st):
            continue
        st_tracks = {k: v[m_st] for k, v in arm_tracks.items()}
        beam_p_arr = st_tracks["beam_p_GeV"].astype(np.float64)
        uniq_p = sorted(float(p) for p in np.unique(np.round(beam_p_arr, 4)) if math.isfinite(p))

        q_true = st_tracks["q_true"].astype(np.int8)
        q_reco = st_tracks["q_reco"].astype(np.int8)
        qop_fit = st_tracks["qop_fit"].astype(np.float64)
        q_valid = (
            np.isin(q_true, (-1, 1))
            & np.isin(q_reco, (-1, 1))
            & np.isfinite(qop_fit)
            & (qop_fit != 0.0)
        )
        is_flip = q_valid & (q_reco != q_true)
        is_ok = q_valid & (q_reco == q_true)

        selections_out: dict[str, Any] = {}
        for sel_name in SELECTION_NAMES:
            sel_mask = build_selection_mask(st_tracks, topology=topology, selection_name=sel_name)
            windows_out: dict[str, Any] = {}
            for w_name, p_lo, p_hi in ENERGY_WINDOWS:
                m_w = (beam_p_arr >= p_lo - 1.0e-3) & (beam_p_arr <= p_hi + 1.0e-3)
                vc_w = m_w & sel_mask & q_valid
                windows_out[w_name] = {
                    "flipped": _summarize_track_group(
                        st_tracks, m_w & sel_mask & is_flip, topology=topology
                    ),
                    "correct": _summarize_track_group(
                        st_tracks, m_w & sel_mask & is_ok, topology=topology
                    ),
                    "radial_breakdown": _compute_radial_breakdown(st_tracks, vc_w, is_flip),
                }

            by_energy_radial: dict[str, Any] = {}
            for p_gev in uniq_p:
                ek = energy_key(p_gev)
                m_e = np.isclose(beam_p_arr, p_gev, rtol=1.0e-4, atol=1.0e-3)
                by_energy_radial[ek] = _compute_radial_breakdown(
                    st_tracks, m_e & sel_mask & q_valid, is_flip
                )

            selections_out[sel_name] = {
                "windows": windows_out,
                "by_energy_radial": by_energy_radial,
            }
        stages_out[sname] = {"selections": selections_out}

    return {
        "present": bool(stages_out),
        "arm_name": arm_name,
        "topology": topology,
        "stages": stages_out,
    }


# ---------------------------------------------------------------------------
# MC24 100k (`S15-B3`: 100116 mu+ & 100117 mu-) Charge Mis-ID Aggregator
# ---------------------------------------------------------------------------


def _resolve_mc24_root(mc24_dir: Path) -> Path:
    """Accept either `.../shards/mc` (containing 100116/) or `.../shards` (containing mc/100116/)."""
    if (mc24_dir / "100116").is_dir() or (mc24_dir / "100117").is_dir():
        return mc24_dir
    if (mc24_dir / "mc" / "100116").is_dir() or (mc24_dir / "mc" / "100117").is_dir():
        return mc24_dir / "mc"
    return mc24_dir


def aggregate_mc24_charge_misid(
    mc24_dir: Path,
    *,
    expected_shards: int = 100,
    allow_partial: bool = False,
) -> dict[str, Any]:
    """Aggregate S15-B3 MC24 100k (100116 mu+ & 100117 mu-) across all 4 rotated modes."""
    root = _resolve_mc24_root(mc24_dir)
    if not root.is_dir():
        if allow_partial:
            return {
                "present": False,
                "expected_shards": int(expected_shards),
                "total_shards": 0,
                "total_events": 0,
                "duplicate_event_keys": 0,
                "modes_list": list(MC24_MODES),
                "datasets": {},
                "combined_100116_100117": {"modes": {}},
            }
        raise FileNotFoundError(f"MC24 directory does not exist: {mc24_dir}")

    datasets_out: dict[str, Any] = {}
    total_shards = 0
    total_events = 0

    # Combined accumulators per mode
    comb_overall: dict[str, dict[str, int]] = {
        m: {
            "charge_denom": 0,
            "charge_misid": 0,
            "charge_pos_denom": 0,
            "charge_pos_misid": 0,
            "charge_neg_denom": 0,
            "charge_neg_misid": 0,
            "n_events": 0,
            "n_fid_total": 0,
            "n_fid_reco": 0,
            "n_tracks_good95_primary": 0,
            "n_tracks_invalid_qop": 0,
            "n_tracks_refit_failed": 0,
        }
        for m in MC24_MODES
    }
    comb_pbins: dict[str, dict[str, dict[str, Any]]] = {m: {} for m in MC24_MODES}
    comb_pbin_order: dict[str, list[str]] = {m: [] for m in MC24_MODES}

    for dsid, q_label, q_sign in MC24_DATASETS:
        ds_dir = root / dsid
        if not ds_dir.is_dir():
            if allow_partial:
                continue
            raise FileNotFoundError(f"Missing MC24 dataset directory: {ds_dir}")

        shard_dirs = sorted(
            p for p in ds_dir.iterdir() if p.is_dir() and (p / "summary.json").is_file()
        )
        if not shard_dirs:
            if allow_partial:
                continue
            raise RuntimeError(f"No completed MC24 shards under {ds_dir}")

        # Verify strict non-overlapping (file_id, skip_events, nevents) coverage
        seen_ranges: dict[str, list[tuple[int, int, str]]] = {}
        ds_events = 0
        for sd in shard_dirs:
            s_meta = json.loads((sd / "summary.json").read_text(encoding="utf-8"))
            if s_meta.get("status") != "ok":
                raise RuntimeError(f"Non-ok MC24 shard status in {sd}/summary.json: {s_meta.get('status')}")
            fid = str(s_meta.get("file_id", sd.name))
            skip = int(s_meta.get("skip_events", 0))
            nev = int(s_meta.get("nevents", 0))
            ds_events += nev
            rng_list = seen_ranges.setdefault(fid, [])
            for prev_skip, prev_end, prev_name in rng_list:
                if max(skip, prev_skip) < min(skip + nev, prev_end):
                    raise RuntimeError(
                        f"Overlapping MC24 event range in {dsid} file_id={fid}: "
                        f"{sd.name} [{skip}, {skip+nev}) overlaps {prev_name} [{prev_skip}, {prev_end})"
                    )
            rng_list.append((skip, skip + nev, sd.name))

        total_shards += len(shard_dirs)
        total_events += ds_events

        modes_out: dict[str, Any] = {}
        for mode_name in MC24_MODES:
            acc = {
                "charge_denom": 0,
                "charge_misid": 0,
                "charge_pos_denom": 0,
                "charge_pos_misid": 0,
                "charge_neg_denom": 0,
                "charge_neg_misid": 0,
                "n_events": 0,
                "n_fid_total": 0,
                "n_fid_reco": 0,
                "n_tracks_good95_primary": 0,
                "n_tracks_invalid_qop": 0,
                "n_tracks_refit_failed": 0,
            }
            pbin_acc: dict[str, dict[str, Any]] = {}
            pbin_order: list[str] = []

            for sd in shard_dirs:
                m_path = sd / f"{mode_name}_metrics.json"
                if not m_path.is_file():
                    raise FileNotFoundError(f"Missing MC24 mode metrics file: {m_path}")
                m_data = json.loads(m_path.read_text(encoding="utf-8"))
                if m_data.get("status") != "ok":
                    raise RuntimeError(f"Non-ok MC24 mode status in {m_path}: {m_data.get('status')}")
                cnt = m_data.get("counts", {})
                for ck in acc:
                    val = int(cnt.get(ck, 0))
                    acc[ck] += val
                    comb_overall[mode_name][ck] += val

                for pb in m_data.get("p_bins", []):
                    lbl = str(pb["label"])
                    if lbl not in pbin_acc:
                        pbin_order.append(lbl)
                        pbin_acc[lbl] = {
                            "label": lbl,
                            "p_low": float(pb.get("p_low", 0.0)),
                            "p_high": float(pb.get("p_high", 0.0)),
                            "charge_denom": 0,
                            "charge_misid": 0,
                            "n_fid_total": 0,
                            "n_fid_reco": 0,
                            "n_matched": 0,
                            "n_half_tail": 0,
                        }
                    if lbl not in comb_pbins[mode_name]:
                        comb_pbin_order[mode_name].append(lbl)
                        comb_pbins[mode_name][lbl] = {
                            "label": lbl,
                            "p_low": float(pb.get("p_low", 0.0)),
                            "p_high": float(pb.get("p_high", 0.0)),
                            "charge_denom": 0,
                            "charge_misid": 0,
                            "n_fid_total": 0,
                            "n_fid_reco": 0,
                            "n_matched": 0,
                            "n_half_tail": 0,
                        }
                    for pk in (
                        "charge_denom",
                        "charge_misid",
                        "n_fid_total",
                        "n_fid_reco",
                        "n_matched",
                        "n_half_tail",
                    ):
                        pv = int(pb.get(pk, 0))
                        pbin_acc[lbl][pk] += pv
                        comb_pbins[mode_name][lbl][pk] += pv

            p_bins_list: list[dict[str, Any]] = []
            for lbl in pbin_order:
                pb_raw = pbin_acc[lbl]
                pb_rec = binomial_rate_record(pb_raw["charge_misid"], pb_raw["charge_denom"])
                p_bins_list.append(
                    {
                        "label": lbl,
                        "p_low": pb_raw["p_low"],
                        "p_high": pb_raw["p_high"],
                        "n_fid_total": pb_raw["n_fid_total"],
                        "n_fid_reco": pb_raw["n_fid_reco"],
                        "n_matched": pb_raw["n_matched"],
                        "n_half_tail": pb_raw["n_half_tail"],
                        **pb_rec,
                    }
                )

            modes_out[mode_name] = {
                "overall": binomial_rate_record(acc["charge_misid"], acc["charge_denom"]),
                "mup": binomial_rate_record(acc["charge_pos_misid"], acc["charge_pos_denom"]),
                "mum": binomial_rate_record(acc["charge_neg_misid"], acc["charge_neg_denom"]),
                "counts_extra": {
                    "n_events": acc["n_events"],
                    "n_fid_total": acc["n_fid_total"],
                    "n_fid_reco": acc["n_fid_reco"],
                    "n_tracks_good95_primary": acc["n_tracks_good95_primary"],
                    "n_tracks_invalid_qop": acc["n_tracks_invalid_qop"],
                    "n_tracks_refit_failed": acc["n_tracks_refit_failed"],
                },
                "p_bins": p_bins_list,
            }

        datasets_out[dsid] = {
            "dataset_id": dsid,
            "charge_label": q_label,
            "q_true_primary": q_sign,
            "n_shards": len(shard_dirs),
            "total_events": int(ds_events),
            "modes": modes_out,
        }

    if not allow_partial and total_shards != int(expected_shards):
        raise RuntimeError(
            f"MC24 shard count mismatch: found {total_shards}, expected {int(expected_shards)} "
            "(pass --allow-partial to override)"
        )

    combined_modes_out: dict[str, Any] = {}
    for mode_name in MC24_MODES:
        c_acc = comb_overall[mode_name]
        p_bins_comb: list[dict[str, Any]] = []
        for lbl in comb_pbin_order[mode_name]:
            pb_raw = comb_pbins[mode_name][lbl]
            pb_rec = binomial_rate_record(pb_raw["charge_misid"], pb_raw["charge_denom"])
            p_bins_comb.append(
                {
                    "label": lbl,
                    "p_low": pb_raw["p_low"],
                    "p_high": pb_raw["p_high"],
                    "n_fid_total": pb_raw["n_fid_total"],
                    "n_fid_reco": pb_raw["n_fid_reco"],
                    "n_matched": pb_raw["n_matched"],
                    "n_half_tail": pb_raw["n_half_tail"],
                    **pb_rec,
                }
            )
        mup_rec = binomial_rate_record(c_acc["charge_pos_misid"], c_acc["charge_pos_denom"])
        mum_rec = binomial_rate_record(c_acc["charge_neg_misid"], c_acc["charge_neg_denom"])
        combined_modes_out[mode_name] = {
            "overall": binomial_rate_record(c_acc["charge_misid"], c_acc["charge_denom"]),
            "mup_100116": mup_rec,
            "mum_100117": mum_rec,
            "charge_asymmetry_fisher_p": exact_fisher_2x2_pvalue(
                c_acc["charge_pos_misid"],
                c_acc["charge_pos_denom"],
                c_acc["charge_neg_misid"],
                c_acc["charge_neg_denom"],
            ),
            "counts_extra": {
                "n_events": c_acc["n_events"],
                "n_fid_total": c_acc["n_fid_total"],
                "n_fid_reco": c_acc["n_fid_reco"],
                "n_tracks_good95_primary": c_acc["n_tracks_good95_primary"],
                "n_tracks_invalid_qop": c_acc["n_tracks_invalid_qop"],
                "n_tracks_refit_failed": c_acc["n_tracks_refit_failed"],
            },
            "p_bins": p_bins_comb,
        }

    return {
        "present": total_shards > 0,
        "expected_shards": int(expected_shards),
        "total_shards": int(total_shards),
        "total_events": int(total_events),
        "duplicate_event_keys": 0,
        "modes_list": list(MC24_MODES),
        "datasets": datasets_out,
        "combined_100116_100117": {
            "modes": combined_modes_out,
        },
    }


# ---------------------------------------------------------------------------
# End-to-End Orchestration & CLI
# ---------------------------------------------------------------------------


def run_charge_misid_analysis(
    *,
    b1_dir: Path,
    b2_dir: Path,
    mc24_dir: Path,
    stage15_summary_path: Path | None,
    expected_b1_shards: int = 112,
    expected_b2_shards: int = 140,
    expected_mc24_shards: int = 100,
    output_dir: Path,
    workers: int = 8,
    allow_partial: bool = False,
) -> dict[str, Any]:
    """Execute complete Stage 15 charge mis-ID statistical & forensics analysis."""
    stage15_summary: Mapping[str, Any] | None = None
    if stage15_summary_path is not None and stage15_summary_path.is_file():
        stage15_summary = json.loads(stage15_summary_path.read_text(encoding="utf-8"))
    elif stage15_summary_path is not None and not allow_partial:
        raise FileNotFoundError(f"stage15_summary.json not found: {stage15_summary_path}")

    theory_benchmarks = extract_theory_benchmarks(stage15_summary)

    b1 = load_gun_batch(
        b1_dir,
        "S15-B1 (scan3st)",
        expected_shards=expected_b1_shards,
        workers=workers,
        allow_partial=allow_partial,
    )
    b2 = load_gun_batch(
        b2_dir,
        "S15-B2 (scan4st)",
        expected_shards=expected_b2_shards,
        workers=workers,
        allow_partial=allow_partial,
    )
    batches = {"scan3st": b1, "scan4st": b2}

    # 1. All 4 primary configurations
    configs_out: dict[str, Any] = {}
    for cfg_key, spec in PRIMARY_CONFIG_SPECS.items():
        configs_out[cfg_key] = analyze_arm_config(
            batches[spec["batch"]],
            spec,
            stage15_summary=stage15_summary,
            theory_benchmarks=theory_benchmarks,
        )

    # 2. Companion arms + seed-prior ablation paired comparisons
    companions_out: dict[str, Any] = {}
    for comp_key, spec in COMPANION_ARM_SPECS.items():
        companions_out[comp_key] = analyze_arm_config(
            batches[spec["batch"]],
            spec,
            stage15_summary=stage15_summary,
            theory_benchmarks=theory_benchmarks,
        )

    prior_ablation_paired = {
        "default_vs_prior100": compute_paired_arm_comparison(
            b1,
            arm_a_name="rot_3st_fwd",
            topology_a="3st",
            label_a="default",
            arm_b_name="rot_3st_fwd_prior100",
            topology_b="3st",
            label_b="prior100",
        ),
        "default_vs_prior10k": compute_paired_arm_comparison(
            b1,
            arm_a_name="rot_3st_fwd",
            topology_a="3st",
            label_a="default",
            arm_b_name="rot_3st_fwd_prior10k",
            topology_b="3st",
            label_b="prior10k",
        ),
    }

    # 3. Exact event-paired comparisons (`Rot` vs `Unrot` & `4ST Rot` vs `3ST Rot paired`)
    paired_comparisons = {
        "3st_rot_vs_unrot": compute_paired_arm_comparison(
            b1,
            arm_a_name="rot_3st_fwd",
            topology_a="3st",
            label_a="rot",
            arm_b_name="unrot_3st_fwd",
            topology_b="3st",
            label_b="unrot",
        ),
        "4st_rot_vs_unrot": compute_paired_arm_comparison(
            b2,
            arm_a_name="rot_4st_fwd",
            topology_a="4st",
            label_a="rot",
            arm_b_name="unrot_4st_fwd",
            topology_b="4st",
            label_b="unrot",
        ),
        "4st_rot_vs_3st_rot_paired": compute_paired_arm_comparison(
            b2,
            arm_a_name="rot_4st_fwd",
            topology_a="4st",
            label_a="4st_rot",
            arm_b_name="rot_3st_fwd_paired",
            topology_b="3st",
            label_b="3st_rot_paired",
        ),
    }

    # 4. Cross-topology comparisons & unified momentum threshold table
    thresholds_summary: dict[str, Any] = {}
    for sname in PRIMARY_STAGE_NAMES:
        sel_tbl: dict[str, Any] = {}
        for sel_name in SELECTION_NAMES:
            sel_tbl[sel_name] = {
                cfg_key: (
                    configs_out[cfg_key]
                    .get("stages", {})
                    .get(sname, {})
                    .get("selections", {})
                    .get(sel_name, {})
                    .get("thresholds_GeV", {})
                )
                for cfg_key in PRIMARY_CONFIG_SPECS
            }
        thresholds_summary[sname] = sel_tbl
    if theory_benchmarks.get("present"):
        cg40 = theory_benchmarks["crlb_grid_40pt"]
        thresholds_summary["theory_crlb_40pt"] = {
            "3st_l2b_width": cg40["3st"]["thresholds_l2b_GeV"],
            "3st_l1_clean": cg40["3st"]["thresholds_l1_GeV"],
            "4st_pb_l2b_width": cg40["4st_pb"]["thresholds_l2b_GeV"],
            "4st_pb_l1": cg40["4st_pb"]["thresholds_l1_GeV"],
        }

    cross_topology = {
        "3st_rot_vs_4st_rot": compute_cross_topology_comparison(
            configs_out["3st_rot"], configs_out["4st_rot"]
        ),
        "3st_unrot_vs_4st_unrot": compute_cross_topology_comparison(
            configs_out["3st_unrot"], configs_out["4st_unrot"]
        ),
        "thresholds_summary_GeV": thresholds_summary,
    }

    # 5. Deep flipped-track forensics for all 4 primary configs
    forensics_out: dict[str, Any] = {}
    for cfg_key, spec in PRIMARY_CONFIG_SPECS.items():
        forensics_out[cfg_key] = compute_flipped_track_forensics(
            batches[spec["batch"]], spec
        )

    # 6. MC24 100k (`S15-B3`) charge mis-ID summary
    mc24_out = aggregate_mc24_charge_misid(
        mc24_dir,
        expected_shards=expected_mc24_shards,
        allow_partial=allow_partial,
    )

    integrity = {
        "s15_b1": b1["integrity"],
        "s15_b2": b2["integrity"],
        "s15_b3_mc24": {
            "n_shards_checked": int(mc24_out["total_shards"]),
            "duplicate_event_keys": int(mc24_out["duplicate_event_keys"]),
            "datasets_ok": bool(mc24_out["present"]),
        },
        "all_passed": (
            b1["integrity"]["summary_n_charge_misid_mismatches"] == 0
            and b2["integrity"]["summary_n_charge_misid_mismatches"] == 0
            and b1["integrity"]["summary_n_good95_mismatches"] == 0
            and b2["integrity"]["summary_n_good95_mismatches"] == 0
            and b1["integrity"]["duplicate_event_keys"] == 0
            and b2["integrity"]["duplicate_event_keys"] == 0
            and b1["integrity"]["q_true_pdg_mismatches"] == 0
            and b2["integrity"]["q_true_pdg_mismatches"] == 0
            and b1["integrity"]["q_reco_sign_mismatches"] == 0
            and b2["integrity"]["q_reco_sign_mismatches"] == 0
            and mc24_out["duplicate_event_keys"] == 0
        ),
    }

    payload: dict[str, Any] = {
        "schema_version": 1,
        "metadata": {
            "created_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "hostname": socket.getfqdn(),
            "workers": int(workers),
            "allow_partial": bool(allow_partial),
            "energies_14pt_GeV": list(ENERGIES_14PT_GEV),
            "primary_configs": list(PRIMARY_CONFIG_SPECS.keys()),
            "companion_arms": list(COMPANION_ARM_SPECS.keys()),
            "config_map": {**PRIMARY_CONFIG_SPECS, **COMPANION_ARM_SPECS},
            "stages": list(PRIMARY_STAGE_NAMES),
            "selections": list(SELECTION_NAMES),
            "selection_definitions": {
                SELECTION_FULL_STATION: (
                    "PRIMARY: has_track==1 & is_good95==1 & "
                    "({25,27,29}<=wafer_vol_vec for 3ST; {2,25,27,29}<=wafer_vol_vec for 4ST)"
                ),
                SELECTION_INCLUSIVE: "has_track==1 & is_good95==1 (matches summary.json n_charge_misid)",
                SELECTION_ALL_RECO: "has_track==1 (no Good95 cut; tests bad-chi2 charge flips)",
            },
            "frame_and_units": {
                "spatial_frame": "FASER global frame (mm) for s1_x_F_mm, x0_F_mm, rmax_hit_mm",
                "momentum_units": "GeV for beam_p_GeV / p_truth_GeV; GeV^-1 for qop_truth_GeVinv, qop_fit, err_qop_fit",
                "charge_definition": "q_true: -13(mu+)->+1, +13(mu-)->-1; q_reco: sign(qop_fit) for finite non-zero qop_fit else 0",
                "ci_method": "Exact Clopper-Pearson 95% two-sided CI, exact one-sided 95% CL upper limit, plus Wilson 95% CI",
            },
            "inputs": {
                "b1_dir": str(b1_dir),
                "b2_dir": str(b2_dir),
                "mc24_dir": str(mc24_dir),
                "stage15_summary": str(stage15_summary_path) if stage15_summary_path else None,
                "expected_b1_shards": int(expected_b1_shards),
                "expected_b2_shards": int(expected_b2_shards),
                "expected_mc24_shards": int(expected_mc24_shards),
            },
            "coverage": {
                "s15_b1": {
                    "n_shards": b1["n_shards"],
                    "expected_shards": b1["expected_shards"],
                    "total_events": b1["total_events"],
                    "n_track_rows": b1["n_track_rows"],
                },
                "s15_b2": {
                    "n_shards": b2["n_shards"],
                    "expected_shards": b2["expected_shards"],
                    "total_events": b2["total_events"],
                    "n_track_rows": b2["n_track_rows"],
                },
                "s15_b3_mc24": {
                    "n_shards": mc24_out["total_shards"],
                    "expected_shards": mc24_out["expected_shards"],
                    "total_events": mc24_out["total_events"],
                    "datasets": {
                        dsid: {
                            "n_shards": ds["n_shards"],
                            "total_events": ds["total_events"],
                        }
                        for dsid, ds in mc24_out["datasets"].items()
                    },
                },
            },
        },
        "integrity": integrity,
        "theory_benchmarks": theory_benchmarks,
        "configs": configs_out,
        "companion_arms": {
            "arms": companions_out,
            "seed_prior_ablation_paired": prior_ablation_paired,
        },
        "paired_comparisons": paired_comparisons,
        "cross_topology": cross_topology,
        "flipped_track_forensics": forensics_out,
        "mc24_s15_b3": mc24_out,
    }

    out_path = output_dir / "charge_misid_summary.json"
    atomic_write_strict_json(out_path, payload)
    return payload


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Stage 15 Charge Mis-ID Statistical & Forensics Engine across all 4 configs "
            "(3ST/4ST x Rotated/Unrotated, 10-5000 GeV) + S15-B3 MC24 100k."
        )
    )
    parser.add_argument("--b1-dir", type=Path, default=DEFAULT_B1_DIR)
    parser.add_argument("--b2-dir", type=Path, default=DEFAULT_B2_DIR)
    parser.add_argument("--mc24-dir", type=Path, default=DEFAULT_MC24_DIR)
    parser.add_argument("--stage15-summary", type=Path, default=DEFAULT_STAGE15_SUMMARY)
    parser.add_argument("--expected-b1-shards", type=int, default=112)
    parser.add_argument("--expected-b2-shards", type=int, default=140)
    parser.add_argument("--expected-mc24-shards", type=int, default=100)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--allow-partial", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    payload = run_charge_misid_analysis(
        b1_dir=args.b1_dir,
        b2_dir=args.b2_dir,
        mc24_dir=args.mc24_dir,
        stage15_summary_path=args.stage15_summary,
        expected_b1_shards=args.expected_b1_shards,
        expected_b2_shards=args.expected_b2_shards,
        expected_mc24_shards=args.expected_mc24_shards,
        output_dir=args.output_dir,
        workers=args.workers,
        allow_partial=bool(args.allow_partial),
    )
    cov = payload["metadata"]["coverage"]
    print(
        f"[OK] Wrote {args.output_dir / 'charge_misid_summary.json'} "
        f"(B1={cov['s15_b1']['n_shards']} shards/{cov['s15_b1']['total_events']} evts, "
        f"B2={cov['s15_b2']['n_shards']} shards/{cov['s15_b2']['total_events']} evts, "
        f"MC24={cov['s15_b3_mc24']['n_shards']} shards/{cov['s15_b3_mc24']['total_events']} evts, "
        f"integrity_all_passed={payload['integrity']['all_passed']})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
