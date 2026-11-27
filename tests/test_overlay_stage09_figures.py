#!/usr/bin/env python3
"""Unit tests for Stage 09 Phase 5 20-figure 4-version overlay suite & unified 26-page PDF."""

from __future__ import annotations

import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from analysis.overlay_stage09_figures import STAGE09_OV_BUILDERS, generate_stage09_overlay_figures
from analysis.seed_sigma_figures import generate_stage09_seed_figures
from tests.test_overlay_figures import _make_synthetic_inputs
from tests.test_seed_sigma_figures import _make_synthetic_stage09_summary


def _make_synthetic_phase5_inputs() -> tuple[dict, dict]:
    s8, sig = _make_synthetic_inputs(include_latest=True)
    # Upgrade Stage 08 3-version dict to exact Stage 09 4-version schema
    s9 = copy.deepcopy(s8)
    s9["schema_version"] = "stage09_overlay_4way_v1"
    s9["mode"] = "full_4way"
    s9["primary_version"] = "stage09_tuned"
    s9["reference_version"] = "baseline_jul8"
    s9["versions"] = ["baseline_may30", "baseline_jul8", "stage08_prefix", "stage09_tuned"]

    for section in ("global_summary", "curves", "mc_data_ratios", "multiplicity_curves", "stage_of_loss", "large_dX_diagnostics", "momentum_reweighting"):
        s9[section]["stage08_prefix"] = copy.deepcopy(s9[section]["latest_georot"])
        s9[section]["stage09_tuned"] = copy.deepcopy(s9[section].pop("latest_georot"))
    s9["momentum"]["stage08_prefix"] = copy.deepcopy(s9["momentum"]["latest_georot"])
    s9["momentum"]["stage09_tuned"] = copy.deepcopy(s9["momentum"].pop("latest_georot"))
    s9["momentum"]["mc_data_pz0_ratio"]["stage08_prefix"] = copy.deepcopy(s9["momentum"]["mc_data_pz0_ratio"]["latest_georot"])
    s9["momentum"]["mc_data_pz0_ratio"]["stage09_tuned"] = copy.deepcopy(s9["momentum"]["mc_data_pz0_ratio"].pop("latest_georot"))

    for psec in ("paired_global_deltas", "transition_matrices", "paired_curves"):
        base_pair = copy.deepcopy(s9[psec]["latest_georot_minus_baseline_jul8"])
        s9[psec]["stage08_prefix_minus_baseline_jul8"] = copy.deepcopy(base_pair)
        s9[psec]["stage09_tuned_minus_baseline_jul8"] = copy.deepcopy(base_pair)
        s9[psec]["stage09_tuned_minus_stage08_prefix"] = copy.deepcopy(base_pair)
        s9[psec]["stage09_tuned_minus_baseline_may30"] = copy.deepcopy(base_pair)

    sig9 = copy.deepcopy(sig)
    sig9["sources"]["stage08_prefix"] = copy.deepcopy(sig9["sources"]["latest_georot"])
    sig9["sources"]["stage09_tuned"] = copy.deepcopy(sig9["sources"]["latest_georot"])
    sig9["sources"]["stage09_tuned"]["two_track_eff_vs_truth_fid_c2r"] = 0.642
    sig9["sources"]["stage08_prefix"]["two_track_eff_vs_truth_fid_c2r"] = 0.627
    sig9["sources"]["master_dev"]["two_track_eff_vs_truth_fid_c2r"] = 0.520
    return s9, sig9


class TestOverlayStage09Figures(unittest.TestCase):
    def test_generate_20_overlay_and_24_or_26_combined_pdf(self) -> None:
        self.assertEqual(len(STAGE09_OV_BUILDERS), 20)
        s9, sig9 = _make_synthetic_phase5_inputs()
        seed_sum = _make_synthetic_stage09_summary()

        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            seed_dir = tdp / "seed_figs"
            seed_sp = tdp / "seed_summary.json"
            seed_sp.write_text(json.dumps(seed_sum), encoding="utf-8")
            generate_stage09_seed_figures(seed_sp, seed_dir, workers=2)

            ov_sp = tdp / "overlay_stage09_summary.json"
            sig_sp = tdp / "signal_110038_stage09.json"
            ov_dir = tdp / "ov_figs"
            ov_sp.write_text(json.dumps(s9), encoding="utf-8")
            sig_sp.write_text(json.dumps(sig9), encoding="utf-8")

            res = generate_stage09_overlay_figures(ov_sp, sig_sp, ov_dir, seed_figures_dir=seed_dir, workers=4)
            self.assertEqual(res["overlay_page_count"], 20)
            self.assertEqual(res["combined_page_count"], 24)
            comb_pdf = Path(res["combined_report_pdf"])
            self.assertTrue(comb_pdf.is_file())
            self.assertGreater(comb_pdf.stat().st_size, 50_000)

            pinfo = subprocess.run(["pdfinfo", str(comb_pdf)], capture_output=True, text=True, check=False)
            if pinfo.returncode == 0:
                for line in pinfo.stdout.splitlines():
                    if line.startswith("Pages:"):
                        self.assertEqual(int(line.split(":")[1].strip()), 24)


if __name__ == "__main__":
    unittest.main()
