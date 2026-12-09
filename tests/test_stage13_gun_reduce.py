#!/usr/bin/env python3
"""Unit & synthetic ROOT closure tests for Stage 13 Module M4:
  - analysis/stage13_gun_reduce.cpp
  - analysis/build_stage13_bins.sh

Covers:
  1. Static source & build-script contract checks (always active pre- and post-compile):
     - Exact CLI flags, Zstd-9 compression, frozen `tracks_s13` & `hits_micro` TTree schemas,
       `stage13_schema_json` TNamed, active-to-FASER frame inverse `(-z_A, y_A, x_A)`,
       sign-bug-free 3D dot product `du_hit_mc_mm` + `hitPhiDirection` local cross-check,
       `ckf <-> ckf1` sequential cursor alignment + refit-fallback copy, `MergeTracksAlg`
       ordering, stereo side pairing, and strict GCC 13 build flags (`-O3 -march=x86-64-v3
       -fopenmp -Wall -Wextra -Werror`).
  2. Pure-Python mathematical verification of the sign-bug-free 3D projection identity on
     both `hitPhiDirection = +1` and `hitPhiDirection = -1` stereo wafers (±20 mrad).
  3. End-to-end synthetic ROOT runtime closure (executes automatically once compiled
     binary exists at `/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/bin/stage13_gun_reduce`):
     - Exact `RootTrajectorySummaryWriterTool` branch types (`vector<double>`,
       `vector<float>`, `vector<uint32_t>`, `vector<unsigned int>`, `vector<uint64_t>`,
       `vector<bool>`, `vector<vector<double>>`, etc.).
     - Sign-bug-free residual recovery on `hitPhiDirection = ±1` wafers + `< 0.1 um` check.
     - Cluster-width stratification (`1, 2, >=3` strips) and inheritance onto `ckf1`
       with `writeMeasurements=False`.
     - Front-vs-back stereo wafer pairing and exact Pearson / Spearman rho recovery.
     - 1-to-1 `ckf <-> ckf1` cursor alignment with multi-track events, missed events,
       refit failure fallback copy (`CKF2.cxx:328`), and hard error on cursor desync.
     - Exact `MergeTracksAlg` ordering (`n_meas` desc, `chi2_ndof` asc, stable fwd tie).
     - Unrotated vs rotated active-to-FASER slope & surface `ref_z_F` parity.
     - 4-station `p_G4(IFT)` vs paired 3-station `p_G4(S1)` local truth separation.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
REDUCER_SRC = REPO_ROOT / "analysis" / "stage13_gun_reduce.cpp"
BUILD_SCRIPT = REPO_ROOT / "analysis" / "build_stage13_bins.sh"
DEFAULT_BIN = Path(
    "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/bin/stage13_gun_reduce"
)


def _active_to_faser(ax: float, ay: float, az: float, rotated: bool) -> tuple[float, float, float]:
    if rotated:
        return (-az, ay, ax)
    return (ax, ay, az)


def _faser_to_active(fx: float, fy: float, fz: float, rotated: bool) -> tuple[float, float, float]:
    if rotated:
        return (fz, fy, -fx)
    return (fx, fy, fz)


def _pearson(xs: list[float], ys: list[float]) -> float:
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    return sxy / math.sqrt(sxx * syy)


class TestStage13GunReduceStaticContracts(unittest.TestCase):
    def setUp(self) -> None:
        self.src = REDUCER_SRC.read_text(encoding="utf-8")
        self.build_sh = BUILD_SCRIPT.read_text(encoding="utf-8")

    def test_required_cli_flags_and_zstd9_compression(self) -> None:
        required_flags = (
            "--reco-dir",
            "--truth-json",
            "--wafer-geom",
            "--shard-id",
            "--scan-mode",
            "--beam-p-gev",
            "--pdg",
            "--arms",
            "--primary-hit-arm",
            "--output-root",
            "--output-json",
        )
        for flag in required_flags:
            self.assertIn(f'"{flag}"', self.src, f"Missing CLI flag {flag}")
        self.assertIn("EAlgorithm::kZSTD, 9", self.src)
        self.assertIn("stage13_schema_json", self.src)

    def test_exact_frozen_ttree_schemas_present(self) -> None:
        self.assertIn('new TTree("tracks_s13"', self.src)
        self.assertIn('new TTree("hits_micro"', self.src)

        tracks_branches = (
            "shard_hash",
            "source_entry",
            "event_nr",
            "scan_mode",
            "beam_p_GeV",
            "pdg",
            "q_true",
            "p_truth_GeV",
            "qop_truth_GeVinv",
            "p_g4_s1_GeV",
            "p_g4_ift_GeV",
            "t_p_extrap_GeV",
            "x0_F_mm",
            "y0_F_mm",
            "z0_F_mm",
            "tx0_F",
            "ty0_F",
            "s1_x_F_mm",
            "s1_y_F_mm",
            "s1_z_F_mm",
            "n_sihits_primary",
            "n_sihits_s1",
            "n_sihits_s2",
            "n_sihits_s3",
            "n_sihits_ift",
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
            "loc0_fit_mm",
            "loc1_fit_mm",
            "tx_F_fit",
            "ty_F_fit",
            "ref_z_F_mm",
            "n_clus_w1",
            "n_clus_w2",
            "n_clus_w3p",
            "f_2strip",
            "wafer_vol_vec",
            "wafer_lay_vec",
            "wafer_sens_vec",
            "wafer_rdo_vec",
        )
        for br in tracks_branches:
            self.assertIn(f'tTracks->Branch("{br}"', self.src, f"Missing tracks_s13 branch {br}")

        hits_branches = (
            "source_entry",
            "beam_p_GeV",
            "q_true",
            "station",
            "layer",
            "row",
            "module",
            "side",
            "volume_id",
            "layer_id",
            "sensitive_id",
            "rdo_size",
            "num_particles",
            "on_track",
            "du_hit_mc_mm",
            "du_hit_check_mm",
            "sihit_x_F_mm",
            "sihit_y_F_mm",
            "sihit_z_F_mm",
            "tx_hit_F",
            "ty_hit_F",
            "meas_chi2",
        )
        for br in hits_branches:
            self.assertIn(f'tHits->Branch("{br}"', self.src, f"Missing hits_micro branch {br}")

    def test_core_physics_and_alignment_guards_in_source(self) -> None:
        self.assertIn("fx = -az;", self.src)
        self.assertIn("w.hitPhiDirection * siLocY", self.src)
        self.assertIn("w.phiAxis_F[0]", self.src)
        self.assertIn("ckf <-> ckf1 cursor DESYNC", self.src)
        self.assertIn("minRefitMeasurements", self.src)
        self.assertIn("n_refit_skipped_lt_min", self.src)
        self.assertIn("not_available_on_4st_gun", self.src)
        self.assertIn("writer_extrapolated_t_p_at_s1", self.src)
        self.assertIn("mergePreferFwd", self.src)
        self.assertIn("stereo_side_correlation", self.src)
        self.assertIn("by_rdo_size", self.src)

    def test_build_script_syntax_and_strict_flags(self) -> None:
        res = subprocess.run(["bash", "-n", str(BUILD_SCRIPT)], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"bash -n failed: {res.stderr}")
        for token in (
            "CCACHE_DISABLE=1",
            "-O3",
            'ROOT_STD_FLAG="$tok"',
            'CXX_STD_FLAG="${ROOT_STD_FLAG:--std=c++17}"',
            '"$CXX_STD_FLAG"',
            "-march=x86-64-v3",
            "-fopenmp",
            "-Wall",
            "-Wextra",
            "-Werror",
            "stage13_crlb_engine",
            "stage13_gun_reduce",
            "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage13_gluckstern/bin",
            "unset CXX",
            "set +euo pipefail",
            "set -euo pipefail",
            "set --",
            "Athena,24.0.41",
        ):
            self.assertIn(token, self.build_sh, f"Missing build-script token: {token}")

    def test_sign_free_3d_projection_math_identity(self) -> None:
        """Verify 3D projection == locX_clus - hitPhiDir * siHitLocY on ±1 stereo wafers."""
        alpha = 0.020  # 20 mrad stereo
        for side, hit_phi_dir, sign_alpha in ((0, +1.0, +1.0), (1, -1.0, -1.0)):
            phi_axis_F = (math.sin(sign_alpha * alpha), math.cos(sign_alpha * alpha), 0.0)
            eta_axis_F = (math.cos(sign_alpha * alpha), -math.sin(sign_alpha * alpha), 0.0)
            normal_F = (0.0, 0.0, 1.0)
            center_F = (15.0, -22.0, 9.3575 + 6.5 * side)

            si_loc_x = 0.025  # depth offset (mm)
            si_loc_y = 12.500  # hit-local phi coordinate (mm)
            si_loc_z = -7.250  # hit-local eta coordinate (mm)
            true_du_mm = +0.017 if side == 0 else -0.023
            clus_loc_x = hit_phi_dir * si_loc_y + true_du_mm
            clus_loc_y = si_loc_z + 0.15  # strip center differs along eta

            r_sihit_F = tuple(
                center_F[k]
                + (hit_phi_dir * si_loc_y) * phi_axis_F[k]
                + si_loc_z * eta_axis_F[k]
                + si_loc_x * normal_F[k]
                for k in range(3)
            )
            r_clus_F = tuple(
                center_F[k] + clus_loc_x * phi_axis_F[k] + clus_loc_y * eta_axis_F[k]
                for k in range(3)
            )

            for rotated in (True, False):
                r_sihit_A = _faser_to_active(*r_sihit_F, rotated=rotated)
                r_clus_A = _faser_to_active(*r_clus_F, rotated=rotated)
                s_rec_F = _active_to_faser(*r_sihit_A, rotated=rotated)
                c_rec_F = _active_to_faser(*r_clus_A, rotated=rotated)

                du_3d = sum((c_rec_F[k] - s_rec_F[k]) * phi_axis_F[k] for k in range(3))
                du_chk = clus_loc_x - hit_phi_dir * si_loc_y
                self.assertAlmostEqual(du_3d, true_du_mm, places=12)
                self.assertAlmostEqual(du_chk, true_du_mm, places=12)
                self.assertLess(abs(du_3d - du_chk), 1.0e-12)

            if hit_phi_dir < 0.0:
                # Demonstrate that naive buggy (locX - siHitLocY) fails catastrophically (~25 mm)!
                buggy_du = clus_loc_x - si_loc_y
                self.assertGreater(abs(buggy_du - true_du_mm), 24.0)


def _write_wafer_geom_fixture(path: Path) -> None:
    """Create a 4-wafer (+ optional IFT 2-wafer) geometry table with exact ±20 mrad stereo."""
    alpha = 0.020
    wafers = []
    # Station 0 (IFT, vol=2), Station 1 (vol=25), Station 2 (vol=27)
    specs = [
        # (station, layer, row, module, side, vol, lay, sens, z_F, hitPhiDir, sign_alpha)
        (0, 0, 1, -1, 0, 2, 2, 1, -1898.193, +1.0, +1.0),
        (0, 0, 1, -1, 1, 2, 2, 2, -1891.693, -1.0, -1.0),
        (1, 0, 1, -1, 0, 25, 2, 1, 9.3575, +1.0, +1.0),
        (1, 0, 1, -1, 1, 25, 2, 2, 15.8575, -1.0, -1.0),
        (2, 0, 1, -1, 0, 27, 2, 3, 1199.3575, +1.0, +1.0),
        (2, 0, 1, -1, 1, 27, 2, 4, 1205.8575, -1.0, -1.0),
    ]
    for st, lay_i, row, mod, side, vol, lay_id, sens, zf, hpd, sgn in specs:
        sa = sgn * alpha
        phi_ax = [math.sin(sa), math.cos(sa), 0.0]
        eta_ax = [math.cos(sa), -math.sin(sa), 0.0]
        wafers.append(
            {
                "station": st,
                "layer": lay_i,
                "row": row,
                "module": mod,
                "side": side,
                "volume_id": vol,
                "layer_id": lay_id,
                "sensitive_id": sens,
                "center_F_mm": [10.0, 5.0, zf],
                "phiAxis_F": phi_ax,
                "etaAxis_F": eta_ax,
                "normal_F": [0.0, 0.0, 1.0],
                "stereo_angle_rad": sa,
                "width_mm": 63.6,
                "length_mm": 64.0,
                "thickness_mm": 0.3,
                "hitPhiDirection": hpd,
                "hitEtaDirection": 1.0,
                "hitDepthDirection": 1.0,
                "x_bounds_F_mm": [-22.0, 42.0],
                "y_bounds_F_mm": [-27.0, 37.0],
            }
        )
    path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "geometry": "FASERNU-04",
                "conditions": "OFLCOND-FASER-05",
                "calypso_git_sha": "17d5d485789c67ff384141cfd1882231fce3e28f",
                "frame": "physical_faser_F_mm",
                "n_wafers": len(wafers),
                "wafers": wafers,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


class TestStage13GunReduceRuntimeClosure(unittest.TestCase):
    def setUp(self) -> None:
        if not DEFAULT_BIN.is_file():
            self.skipTest(
                f"Compiled binary not present yet (pre-compile gate RU-04): {DEFAULT_BIN}"
            )
        if not Path("/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase/user/atlasLocalSetup.sh").is_file():
            self.skipTest("CVMFS Athena environment unavailable on this host")

    def _run_in_athena(self, script: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        if os.environ.get("AtlasVersion") == "24.0.41" and shutil.which("root"):
            wrapped = "set -euo pipefail\n" + script
        else:
            wrapped = (
                "set -euo pipefail\n"
                "export ATLAS_LOCAL_ROOT_BASE=/cvmfs/atlas.cern.ch/repo/ATLASLocalRootBase\n"
                "TMP_AT=$(mktemp -d /tmp/s13_ut_env_XXXXXX)\n"
                "trap 'rm -rf \"$TMP_AT\"' EXIT\n"
                "set +eu\n"
                "set --\n"
                "pushd \"$TMP_AT\" >/dev/null\n"
                "source \"${ATLAS_LOCAL_ROOT_BASE}/user/atlasLocalSetup.sh\" --quiet >/dev/null 2>&1\n"
                "source \"${AtlasSetup}/scripts/asetup.sh\" --input=/eos/home-x/xcheng/FASER/calypso/asetup.faser Athena,24.0.41 >/dev/null 2>&1\n"
                "popd >/dev/null\n"
                "set -eu\n"
                + script
            )
        res = subprocess.run(["bash", "-c", wrapped], capture_output=True, text=True, check=False)
        if check and res.returncode != 0:
            raise AssertionError(
                f"Athena command failed (rc={res.returncode})\n"
                f"--- STDOUT ---\n{res.stdout}\n"
                f"--- STDERR ---\n{res.stderr}"
            )
        return res

    def test_3st_full_closure_signfree_stereo_refit_merge_unrot(self) -> None:
        with tempfile.TemporaryDirectory(prefix="s13_m4_3st_") as td:
            td_path = Path(td)
            wafer_json = td_path / "wafer_geometry_FASERNU04.json"
            _write_wafer_geom_fixture(wafer_json)

            # 7 events at 100 GeV mu+ (pdg = -13, q = +1)
            # Event 4 tests KalmanFitterTool.cxx:322-325 (nMeasurements=8 < 12 -> 0 ckf1 entry!)
            truth_events = []
            for ev in range(7):
                truth_events.append(
                    {
                        "source_entry": ev,
                        "event_nr": 777 if ev < 3 else (1000 + ev),
                        "barcode": 1,
                        "pdg": -13,
                        "charge": 1,
                        "x0_F": 10.0,
                        "y0_F": 5.0,
                        "z0_F": -10.0,
                        "px0_GeV": 0.2,
                        "py0_GeV": -0.3,
                        "pz0_GeV": 99.99935,
                        "p0_GeV": 100.0,
                        "tx0_F": 0.002,
                        "ty0_F": -0.003,
                    }
                )
            truth_json = td_path / "truth_gun.json"
            truth_json.write_text(json.dumps({"events": truth_events}, indent=2) + "\n", encoding="utf-8")

            # Known stereo pairs (side0, side1) in mm across 7 events on S1 module (st=1,lay=0,row=1,mod=-1)
            du_s0_mm = [0.010, -0.020, 0.030, -0.015, 0.025, -0.005, 0.012]
            du_s1_mm = [0.008, -0.012, 0.018, -0.022, 0.004, -0.016, 0.009]
            expected_pearson = _pearson(du_s0_mm, du_s1_mm)

            gen_macro = td_path / "make_s13_3st_inputs.C"
            gen_macro.write_text(
                r"""
#include <TFile.h>
#include <TTree.h>
#include <cmath>
#include <cstdint>
#include <string>
#include <vector>

void make_s13_3st_inputs(const char* outdir) {
  const std::string d(outdir);
  const double alpha = 0.020;
  // Known FASER direction: tx_F = +0.002, ty_F = -0.003
  const double invN = 1.0 / std::sqrt(0.002 * 0.002 + 0.003 * 0.003 + 1.0);
  const double fx = 0.002 * invN, fy = -0.003 * invN, fz = 1.0 * invN;
  // Rotated active frame A = (z_F, y_F, -x_F)
  const float phi_rot = static_cast<float>(std::atan2(fy, fz));
  const float th_rot  = static_cast<float>(std::acos(-fx));
  // Unrotated active frame A = (x_F, y_F, z_F)
  const float phi_unr = static_cast<float>(std::atan2(fy, fx));
  const float th_unr  = static_cast<float>(std::acos(fz));

  const double du_s0[7] = {0.010, -0.020, 0.030, -0.015, 0.025, -0.005, 0.012};
  const double du_s1[7] = {0.008, -0.012, 0.018, -0.022, 0.004, -0.016, 0.009};
  const uint32_t ev_nrs[7] = {777, 777, 777, 1003, 1004, 1005, 1006};

  // =========================================================================
  // 1. rot_3st_fwd_ckf_summary.root (writeMeasurements=True, 7 events)
  // =========================================================================
  {
    TFile f((d + "/rot_3st_fwd_ckf_summary.root").c_str(), "RECREATE");
    TTree tr("tree", "tree");

    UInt_t event_nr = 0;
    std::vector<double> siHitLocX, siHitLocY, siHitGloX, siHitGloY, siHitGloZ;
    std::vector<unsigned int> siHitStation, siHitVolume, siHitLayer, siHitSensitive;
    std::vector<uint64_t> siHitParticleId;
    std::vector<int> siHitParticleIsFiducial;
    std::vector<double> siHitParticleTheta, siHitParticlePhi;

    std::vector<double> inLocX, inGloX, inGloY, inGloZ;
    std::vector<unsigned int> inVol, inLay, inSens, inNPart, inRDOSize;
    std::vector<uint64_t> inPid;
    std::vector<int> inIdx;

    std::vector<uint32_t> track_nr;
    std::vector<unsigned int> nMeasurements, nOutliers, nHoles, NDF, nMajorityHits;
    std::vector<float> chi2Sum, t_p, surface_x, surface_y, surface_z;
    std::vector<float> eLOC0_fit, eLOC1_fit, ePHI_fit, eTHETA_fit, eQOP_fit, err_eQOP_fit;
    std::vector<double> rMax_hit;
    std::vector<uint64_t> majorityParticleId;
    std::vector<bool> hasFittedParams;
    std::vector<std::vector<double>> measChi2, measVol, measLay;
    std::vector<std::vector<int>> measIdx;
    std::vector<std::vector<unsigned int>> measSens, measRDOSize;

    tr.Branch("event_nr", &event_nr);
    tr.Branch("siHitLocX", &siHitLocX);
    tr.Branch("siHitLocY", &siHitLocY);
    tr.Branch("siHitGloX", &siHitGloX);
    tr.Branch("siHitGloY", &siHitGloY);
    tr.Branch("siHitGloZ", &siHitGloZ);
    tr.Branch("siHitStation", &siHitStation);
    tr.Branch("siHitVolume", &siHitVolume);
    tr.Branch("siHitLayer", &siHitLayer);
    tr.Branch("siHitSensitive", &siHitSensitive);
    tr.Branch("siHitParticleId", &siHitParticleId);
    tr.Branch("siHitParticleIsFiducial", &siHitParticleIsFiducial);
    tr.Branch("siHitParticleTheta", &siHitParticleTheta);
    tr.Branch("siHitParticlePhi", &siHitParticlePhi);

    tr.Branch("inputMeasurementLocX", &inLocX);
    tr.Branch("inputMeasurementGloX", &inGloX);
    tr.Branch("inputMeasurementGloY", &inGloY);
    tr.Branch("inputMeasurementGloZ", &inGloZ);
    tr.Branch("inputMeasurementVolume", &inVol);
    tr.Branch("inputMeasurementLayer", &inLay);
    tr.Branch("inputMeasurementSensitive", &inSens);
    tr.Branch("inputMeasurementNumParticles", &inNPart);
    tr.Branch("inputMeasurementRDOSize", &inRDOSize);
    tr.Branch("inputMeasurementParticleId", &inPid);
    tr.Branch("inputMeasurementIndex", &inIdx);

    tr.Branch("track_nr", &track_nr);
    tr.Branch("nMeasurements", &nMeasurements);
    tr.Branch("nOutliers", &nOutliers);
    tr.Branch("nHoles", &nHoles);
    tr.Branch("chi2Sum", &chi2Sum);
    tr.Branch("NDF", &NDF);
    tr.Branch("rMax_hit", &rMax_hit);
    tr.Branch("nMajorityHits", &nMajorityHits);
    tr.Branch("majorityParticleId", &majorityParticleId);
    tr.Branch("t_p", &t_p);
    tr.Branch("hasFittedParams", &hasFittedParams);
    tr.Branch("surface_x", &surface_x);
    tr.Branch("surface_y", &surface_y);
    tr.Branch("surface_z", &surface_z);
    tr.Branch("eLOC0_fit", &eLOC0_fit);
    tr.Branch("eLOC1_fit", &eLOC1_fit);
    tr.Branch("ePHI_fit", &ePHI_fit);
    tr.Branch("eTHETA_fit", &eTHETA_fit);
    tr.Branch("eQOP_fit", &eQOP_fit);
    tr.Branch("err_eQOP_fit", &err_eQOP_fit);
    tr.Branch("measurementChi2", &measChi2);
    tr.Branch("measurementVolume", &measVol);
    tr.Branch("measurementLayer", &measLay);
    tr.Branch("measurementIndex", &measIdx);
    tr.Branch("measurementSensitive", &measSens);
    tr.Branch("measurementRDOSize", &measRDOSize);

    for (int ev = 0; ev < 7; ++ev) {
      event_nr = ev_nrs[ev];
      siHitLocX.clear(); siHitLocY.clear(); siHitGloX.clear(); siHitGloY.clear(); siHitGloZ.clear();
      siHitStation.clear(); siHitVolume.clear(); siHitLayer.clear(); siHitSensitive.clear();
      siHitParticleId.clear(); siHitParticleIsFiducial.clear();
      siHitParticleTheta.clear(); siHitParticlePhi.clear();
      inLocX.clear(); inGloX.clear(); inGloY.clear(); inGloZ.clear();
      inVol.clear(); inLay.clear(); inSens.clear(); inNPart.clear(); inRDOSize.clear(); inPid.clear(); inIdx.clear();
      track_nr.clear(); nMeasurements.clear(); nOutliers.clear(); nHoles.clear(); NDF.clear();
      chi2Sum.clear(); rMax_hit.clear(); nMajorityHits.clear(); majorityParticleId.clear();
      t_p.clear(); hasFittedParams.clear(); surface_x.clear(); surface_y.clear(); surface_z.clear();
      eLOC0_fit.clear(); eLOC1_fit.clear(); ePHI_fit.clear(); eTHETA_fit.clear(); eQOP_fit.clear(); err_eQOP_fit.clear();
      measChi2.clear(); measVol.clear(); measLay.clear(); measIdx.clear(); measSens.clear(); measRDOSize.clear();

      // Add 3 hits on exact wafers: S1 side0 (hitPhiDir=+1, w=1), S1 side1 (hitPhiDir=-1, w=2), S2 side0 (hitPhiDir=+1, w=3)
      struct HitSpec { unsigned int st, vol, lay, sens, rdo; double zf, hpd, sgn, siLocY, du; int idx; };
      HitSpec hs[3] = {
          {1, 25, 2, 1, 1,    9.3575, +1.0, +1.0,  8.0, du_s0[ev], 10},
          {1, 25, 2, 2, 2,   15.8575, -1.0, -1.0, 12.5, du_s1[ev], 11},
          {2, 27, 2, 3, 3, 1199.3575, +1.0, +1.0, -4.0, 0.012,     12},
      };
      for (int k = 0; k < 3; ++k) {
        const double sa = hs[k].sgn * alpha;
        const double px = std::sin(sa), py = std::cos(sa);
        const double ex = std::cos(sa), ey = -std::sin(sa);
        const double si_eta = -3.0;
        const double sx_F = 10.0 + (hs[k].hpd * hs[k].siLocY) * px + si_eta * ex;
        const double sy_F =  5.0 + (hs[k].hpd * hs[k].siLocY) * py + si_eta * ey;
        const double sz_F = hs[k].zf;

        const double clusLocX = hs[k].hpd * hs[k].siLocY + hs[k].du;
        const double cx_F = 10.0 + clusLocX * px + (si_eta + 0.2) * ex;
        const double cy_F =  5.0 + clusLocX * py + (si_eta + 0.2) * ey;
        const double cz_F = hs[k].zf;

        siHitLocX.push_back(0.0);
        siHitLocY.push_back(hs[k].siLocY);
        // Rotated active frame A = (z_F, y_F, -x_F)
        siHitGloX.push_back(sz_F);
        siHitGloY.push_back(sy_F);
        siHitGloZ.push_back(-sx_F);
        siHitStation.push_back(hs[k].st);
        siHitVolume.push_back(hs[k].vol);
        siHitLayer.push_back(hs[k].lay);
        siHitSensitive.push_back(hs[k].sens);
        siHitParticleId.push_back(1000001ULL);
        siHitParticleIsFiducial.push_back(1);
        siHitParticleTheta.push_back(th_rot);
        siHitParticlePhi.push_back(phi_rot);

        inLocX.push_back(clusLocX);
        inGloX.push_back(cz_F);
        inGloY.push_back(cy_F);
        inGloZ.push_back(-cx_F);
        inVol.push_back(hs[k].vol);
        inLay.push_back(hs[k].lay);
        inSens.push_back(hs[k].sens);
        inNPart.push_back(1U);
        inRDOSize.push_back(hs[k].rdo);
        inPid.push_back(1000001ULL);
        inIdx.push_back(hs[k].idx);
      }

      // Event 3: missed track (n_sel = 0)
      if (ev != 3) {
        int nTrk = (ev == 1) ? 2 : 1;
        for (int t = 0; t < nTrk; ++t) {
          // Event 4: selected CKF track has nMeasurements = 8 < 12 -> KalmanFitterTool::fit
          // returns nullptr BEFORE writing any ckf1 entry (KalmanFitterTool.cxx:322-325)!
          const unsigned int nmVal = (ev == 4) ? 8U : (t == 0 ? 18U : 14U);
          const unsigned int ndfVal = (ev == 4) ? 3U : 13U;
          track_nr.push_back(static_cast<uint32_t>(t));
          nMeasurements.push_back(nmVal);
          nOutliers.push_back(0U);
          nHoles.push_back(0U);
          NDF.push_back(ndfVal);
          chi2Sum.push_back((ev == 6) ? 18.2f : 13.0f);  // ev6: chi2/ndf = 1.4 > bwd(0.9)
          rMax_hit.push_back(20.0);
          nMajorityHits.push_back((ev == 4) ? 8U : (t == 0 ? 18U : 12U));
          majorityParticleId.push_back(1000001ULL);
          t_p.push_back(100.0f);
          hasFittedParams.push_back(true);
          surface_x.push_back(-0.6f);  // ref_z_F in rotated frame
          surface_y.push_back(0.0f);
          surface_z.push_back(0.0f);
          eLOC0_fit.push_back(-5.0f);
          eLOC1_fit.push_back(10.0f);
          ePHI_fit.push_back(phi_rot);
          eTHETA_fit.push_back(th_rot);
          eQOP_fit.push_back((ev == 2) ? 0.01040f : ((ev == 4) ? 0.01077f : 0.01010f));
          err_eQOP_fit.push_back(0.00020f);
          // Deliberately push S2 before S1 to test canonical ascending z_F sorting!
          measChi2.push_back({1.5, 0.8, 0.4});
          measVol.push_back({27.0, 25.0, 25.0});
          measLay.push_back({2.0, 2.0, 2.0});
          measIdx.push_back({12, 11, 10});
          measSens.push_back({3U, 2U, 1U});
          measRDOSize.push_back({3U, 2U, 1U});
        }
      }
      tr.Fill();
    }
    tr.Write();
    f.Close();
  }

  // =========================================================================
  // 2. rot_3st_fwd_ckf1_summary.root (writeMeasurements=False! 6 entries:
  //    ev0:1, ev1:2 [ok, fail], ev2:1 [fail->fallback!], ev3:0 [missed],
  //    ev4:0 [nMeasurements=8 < 12 -> early return!], ev5:1, ev6:1)
  // =========================================================================
  {
    TFile f((d + "/rot_3st_fwd_ckf1_summary.root").c_str(), "RECREATE");
    TTree tr("tree", "tree");

    UInt_t event_nr = 0;
    std::vector<uint32_t> track_nr;
    std::vector<unsigned int> nMeasurements, nOutliers, nHoles, NDF, nMajorityHits;
    std::vector<float> chi2Sum, t_p, surface_x, surface_y, surface_z;
    std::vector<float> eLOC0_fit, eLOC1_fit, ePHI_fit, eTHETA_fit, eQOP_fit, err_eQOP_fit;
    std::vector<double> rMax_hit;
    std::vector<uint64_t> majorityParticleId;
    std::vector<bool> hasFittedParams;
    std::vector<std::vector<double>> measVol, measLay;

    tr.Branch("event_nr", &event_nr);
    tr.Branch("track_nr", &track_nr);
    tr.Branch("nMeasurements", &nMeasurements);
    tr.Branch("nOutliers", &nOutliers);
    tr.Branch("nHoles", &nHoles);
    tr.Branch("chi2Sum", &chi2Sum);
    tr.Branch("NDF", &NDF);
    tr.Branch("rMax_hit", &rMax_hit);
    tr.Branch("nMajorityHits", &nMajorityHits);
    tr.Branch("majorityParticleId", &majorityParticleId);
    tr.Branch("t_p", &t_p);
    tr.Branch("hasFittedParams", &hasFittedParams);
    tr.Branch("surface_x", &surface_x);
    tr.Branch("surface_y", &surface_y);
    tr.Branch("surface_z", &surface_z);
    tr.Branch("eLOC0_fit", &eLOC0_fit);
    tr.Branch("eLOC1_fit", &eLOC1_fit);
    tr.Branch("ePHI_fit", &ePHI_fit);
    tr.Branch("eTHETA_fit", &eTHETA_fit);
    tr.Branch("eQOP_fit", &eQOP_fit);
    tr.Branch("err_eQOP_fit", &err_eQOP_fit);
    tr.Branch("measurementVolume", &measVol);
    tr.Branch("measurementLayer", &measLay);

    auto pushEntry = [&](uint32_t evnr, bool ok, float qop, float err, float c2sum) {
      event_nr = evnr;
      track_nr.clear(); nMeasurements.clear(); nOutliers.clear(); nHoles.clear(); NDF.clear();
      chi2Sum.clear(); rMax_hit.clear(); nMajorityHits.clear(); majorityParticleId.clear();
      t_p.clear(); hasFittedParams.clear(); surface_x.clear(); surface_y.clear(); surface_z.clear();
      eLOC0_fit.clear(); eLOC1_fit.clear(); ePHI_fit.clear(); eTHETA_fit.clear(); eQOP_fit.clear(); err_eQOP_fit.clear();
      measVol.clear(); measLay.clear();
      if (ok) {
        track_nr.push_back(0U);
        nMeasurements.push_back(18U);
        nOutliers.push_back(0U);
        nHoles.push_back(0U);
        NDF.push_back(13U);
        chi2Sum.push_back(c2sum);
        rMax_hit.push_back(20.0);
        nMajorityHits.push_back(18U);
        majorityParticleId.push_back(1000001ULL);
        t_p.push_back(100.0f);
        hasFittedParams.push_back(true);
        surface_x.push_back(-0.6f);
        surface_y.push_back(0.0f);
        surface_z.push_back(0.0f);
        eLOC0_fit.push_back(-5.0f);
        eLOC1_fit.push_back(10.0f);
        ePHI_fit.push_back(phi_rot);
        eTHETA_fit.push_back(th_rot);
        eQOP_fit.push_back(qop);
        err_eQOP_fit.push_back(err);
        measVol.push_back({27.0, 25.0, 25.0});
        measLay.push_back({2.0, 2.0, 2.0});
      }
      tr.Fill();
    };

    pushEntry(ev_nrs[0], true,  0.01005f, 0.00018f, 13.0f);  // ev0 track0: refit ok (chi2/ndf=1.0)
    pushEntry(ev_nrs[1], true,  0.01002f, 0.00018f, 13.0f);  // ev1 track0: refit ok
    pushEntry(ev_nrs[1], false, 0.0f,     0.0f,     0.0f);   // ev1 track1: refit fail
    pushEntry(ev_nrs[2], false, 0.0f,     0.0f,     0.0f);   // ev2 track0: refit fail -> fallback to 0.01040!
    // ev3 has 0 tracks -> 0 entries in ckf1!
    // ev4 has nMeasurements=8 (< 12) -> KalmanFitterTool::fit early-returns -> 0 entries in ckf1!
    pushEntry(ev_nrs[5], true,  0.01008f, 0.00018f, 13.0f);  // ev5 track0: n_meas=18 (< bwd 19)
    pushEntry(ev_nrs[6], true,  0.01009f, 0.00018f, 18.2f);  // ev6 track0: chi2/ndf=1.4 (> bwd 0.9)
    tr.Write();
    f.Close();
  }

  // =========================================================================
  // 3. rot_3st_bwd & unrot_3st_fwd (ckf + ckf1, writeMeasurements=False)
  // =========================================================================
  auto writeSimpleArm = [&](const std::string& prefix, bool rot, bool isBwd) {
    TFile fc((d + "/" + prefix + "_ckf_summary.root").c_str(), "RECREATE");
    TTree tc("tree", "tree");
    TFile fr((d + "/" + prefix + "_ckf1_summary.root").c_str(), "RECREATE");
    TTree tr("tree", "tree");

    UInt_t evc = 0, evr = 0;
    std::vector<uint32_t> tnrc, tnrr;
    std::vector<unsigned int> nmc, nmr, noutc, noutr, nholc, nholr, ndfc, ndfr, nmajc, nmajr;
    std::vector<float> c2c, c2r, tpc, tpr, sxc, syc, szc, sxr, syr, szr;
    std::vector<float> l0c, l1c, phc, thc, qopc, eqopc, l0r, l1r, phr, thr, qopr, eqopr;
    std::vector<double> rmc, rmr;
    std::vector<uint64_t> mbc, mbr;
    std::vector<bool> hfc, hfr;
    std::vector<std::vector<double>> mvc, mlc, mvr, mlr;
    std::vector<std::vector<int>> mic;

    auto bind = [](TTree& t, UInt_t& ev, std::vector<uint32_t>& tnr, std::vector<unsigned int>& nm,
                   std::vector<unsigned int>& nout, std::vector<unsigned int>& nhol,
                   std::vector<float>& c2, std::vector<unsigned int>& ndf, std::vector<double>& rm,
                   std::vector<unsigned int>& nmaj, std::vector<uint64_t>& mb, std::vector<float>& tp,
                   std::vector<bool>& hf, std::vector<float>& sx, std::vector<float>& sy, std::vector<float>& sz,
                   std::vector<float>& l0, std::vector<float>& l1, std::vector<float>& ph, std::vector<float>& th,
                   std::vector<float>& qop, std::vector<float>& eqop,
                   std::vector<std::vector<double>>& mv, std::vector<std::vector<double>>& ml) {
      t.Branch("event_nr", &ev); t.Branch("track_nr", &tnr); t.Branch("nMeasurements", &nm);
      t.Branch("nOutliers", &nout); t.Branch("nHoles", &nhol); t.Branch("chi2Sum", &c2);
      t.Branch("NDF", &ndf); t.Branch("rMax_hit", &rm); t.Branch("nMajorityHits", &nmaj);
      t.Branch("majorityParticleId", &mb); t.Branch("t_p", &tp); t.Branch("hasFittedParams", &hf);
      t.Branch("surface_x", &sx); t.Branch("surface_y", &sy); t.Branch("surface_z", &sz);
      t.Branch("eLOC0_fit", &l0); t.Branch("eLOC1_fit", &l1); t.Branch("ePHI_fit", &ph);
      t.Branch("eTHETA_fit", &th); t.Branch("eQOP_fit", &qop); t.Branch("err_eQOP_fit", &eqop);
      t.Branch("measurementVolume", &mv); t.Branch("measurementLayer", &ml);
    };
    bind(tc, evc, tnrc, nmc, noutc, nholc, c2c, ndfc, rmc, nmajc, mbc, tpc, hfc, sxc, syc, szc, l0c, l1c, phc, thc, qopc, eqopc, mvc, mlc);
    tc.Branch("measurementIndex", &mic);
    bind(tr, evr, tnrr, nmr, noutr, nholr, c2r, ndfr, rmr, nmajr, mbr, tpr, hfr, sxr, syr, szr, l0r, l1r, phr, thr, qopr, eqopr, mvr, mlr);

    for (int ev = 0; ev < 7; ++ev) {
      evc = ev_nrs[ev];
      tnrc.clear(); nmc.clear(); noutc.clear(); nholc.clear(); c2c.clear(); ndfc.clear(); rmc.clear();
      nmajc.clear(); mbc.clear(); tpc.clear(); hfc.clear(); sxc.clear(); syc.clear(); szc.clear();
      l0c.clear(); l1c.clear(); phc.clear(); thc.clear(); qopc.clear(); eqopc.clear(); mvc.clear(); mlc.clear(); mic.clear();

      if (ev != 3) {
        unsigned int nmVal = (isBwd && (ev == 4 || ev == 5)) ? 19U : 18U;
        float c2Val = (isBwd && ev == 6) ? 11.7f : ((isBwd && ev == 0) ? 19.5f : 13.0f);
        float qopVal = isBwd ? 0.00990f : 0.01015f;
        tnrc.push_back(0U); nmc.push_back(nmVal); noutc.push_back(0U); nholc.push_back(0U);
        c2c.push_back(c2Val); ndfc.push_back(13U); rmc.push_back(20.0); nmajc.push_back(nmVal);
        mbc.push_back(1000001ULL); tpc.push_back(100.0f); hfc.push_back(true);
        sxc.push_back(rot ? -0.6f : 0.0f); syc.push_back(0.0f); szc.push_back(rot ? 0.0f : -0.6f);
        l0c.push_back(-5.0f); l1c.push_back(10.0f);
        phc.push_back(rot ? phi_rot : phi_unr); thc.push_back(rot ? th_rot : th_unr);
        qopc.push_back(qopVal); eqopc.push_back(0.00019f);
        mvc.push_back({25.0, 25.0, 27.0}); mlc.push_back({2.0, 2.0, 2.0}); mic.push_back({10, 11, 12});

        evr = ev_nrs[ev];
        tnrr = tnrc; nmr = nmc; noutr = noutc; nholr = nholc; c2r = c2c; ndfr = ndfc; rmr = rmc;
        nmajr = nmajc; mbr = mbc; tpr = tpc; hfr = hfc; sxr = sxc; syr = syc; szr = szc;
        l0r = l0c; l1r = l1c; phr = phc; thr = thc; qopr = qopc; eqopr = eqopc; mvr = mvc; mlr = mlc;
        tr.Fill();
      }
      tc.Fill();
    }
    fc.cd(); tc.Write(); fc.Close();
    fr.cd(); tr.Write(); fr.Close();
  };

  writeSimpleArm("rot_3st_bwd", true, true);
  writeSimpleArm("unrot_3st_fwd", false, false);
}
""",
                encoding="utf-8",
            )

            out_root = td_path / "compact.root"
            out_json = td_path / "summary.json"
            self._run_in_athena(
                f"""
root -l -b -q '{gen_macro}("{td_path}")' >/dev/null
"{DEFAULT_BIN}" \
  --reco-dir "{td_path}" \
  --truth-json "{truth_json}" \
  --wafer-geom "{wafer_json}" \
  --shard-id "s13_b0_3st_100GeV_pos_00" \
  --scan-mode 3st \
  --beam-p-gev 100.0 \
  --pdg -13 \
  --arms rot_3st_fwd,rot_3st_bwd,unrot_3st_fwd \
  --primary-hit-arm rot_3st_fwd \
  --output-root "{out_root}" \
  --output-json "{out_json}" \
  --expected-events 7
"""
            )

            self.assertTrue(out_root.is_file() and out_root.stat().st_size > 0)
            summary = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(summary["status"], "ok")
            self.assertEqual(summary["n_events"], 7)
            self.assertEqual(summary["cursor_integrity"]["min_refit_measurements"], 12)
            self.assertEqual(summary["cursor_integrity"]["total_cursor_desyncs"], 0)
            self.assertEqual(summary["cursor_integrity"]["total_ckf1_entries_checked"], 18)

            # Sign-bug-free micro-hit checks (< 0.1 um cross-check + cluster widths + stereo rho)
            mh = summary["micro_hits"]
            self.assertEqual(mh["n_primary_hits"], 21)  # 7 events x 3 wafers
            self.assertTrue(mh["du_check_pass_0p1um"])
            self.assertLess(mh["max_abs_du_check_diff_um"], 0.1)
            self.assertEqual(mh["by_rdo_size"]["1"]["n"], 7)
            self.assertEqual(mh["by_rdo_size"]["2"]["n"], 7)
            self.assertEqual(mh["by_rdo_size"]["3p"]["n"], 7)
            self.assertEqual(mh["by_side"]["0"]["n"], 14)
            self.assertEqual(mh["by_side"]["1"]["n"], 7)
            corr = mh["stereo_side_correlation"]["all_primary"]
            self.assertEqual(corr["n_pairs"], 7)
            self.assertAlmostEqual(corr["pearson_r"], expected_pearson, places=5)

            # Refit & fallback counts on rot_3st_fwd: 7 CKF tracks total (ev1 had 2, ev4 had n_meas=8<12),
            # 6 ckf1 entries -> 4 ok + 3 fallbacks (incl. 1 skipped_lt_min)!
            fwd = summary["arms"]["rot_3st_fwd"]
            self.assertEqual(fwd["n_ckf_tracks_total"], 7)
            self.assertEqual(fwd["n_ckf1_entries"], 6)
            self.assertEqual(fwd["n_refit_ok_all"], 4)
            self.assertEqual(fwd["n_refit_fallback_all"], 3)
            self.assertEqual(fwd["n_refit_skipped_lt_min"], 1)
            self.assertEqual(fwd["stages"]["1"]["n_refit_ok"], 4)
            self.assertEqual(fwd["stages"]["1"]["n_refit_fallback"], 2)  # ev2 + ev4 primary tracks fell back!
            # Merge counts: ev0 fwd, ev1 fwd, ev2 fwd, ev3 neither, ev4 bwd (19>8), ev5 bwd (19>18), ev6 bwd (0.9<1.4)
            m2 = fwd["stages"]["2"]
            self.assertEqual(m2["n_merge_chose_fwd"], 3)
            self.assertEqual(m2["n_merge_chose_bwd"], 3)
            self.assertEqual(m2["n_merge_neither"], 1)

            # Inspect compact ROOT directly via PyROOT inside Athena
            check_py = td_path / "inspect_compact.py"
            check_py.write_text(
                f"""
import json, math, ROOT
f = ROOT.TFile.Open("{out_root}", "READ")
assert f and not f.IsZombie()
meta = json.loads(str(f.Get("stage13_schema_json").GetTitle()))
assert meta["scan_mode"] == "3st"

t = f.Get("tracks_s13")
# 3 arms x 2 stages x 7 evts + 1 merge stage x 7 evts = 49 rows
assert t.GetEntries() == 49, t.GetEntries()
def _ival(tree, name):
    return int(round(tree.GetLeaf(name).GetValue()))
rows = {{}}
for i in range(t.GetEntries()):
    t.GetEntry(i)
    key = (_ival(t, "source_entry"), _ival(t, "arm_id"), _ival(t, "stage"))
    assert key not in rows, f"Duplicate key {{key}}"
    rows[key] = {{
        "has_track": _ival(t, "has_track"),
        "refit_ok": _ival(t, "refit_ok"),
        "qop_fit": float(t.qop_fit),
        "tx_F_fit": float(t.tx_F_fit),
        "ty_F_fit": float(t.ty_F_fit),
        "ref_z_F_mm": float(t.ref_z_F_mm),
        "n_clus_w1": _ival(t, "n_clus_w1"),
        "n_clus_w2": _ival(t, "n_clus_w2"),
        "n_clus_w3p": _ival(t, "n_clus_w3p"),
        "f_2strip": float(t.f_2strip),
        "vol_vec": [ord(x) if isinstance(x, (str, bytes)) else int(x) for x in t.wafer_vol_vec],
        "sens_vec": [int(x) for x in t.wafer_sens_vec],
        "rdo_vec": [ord(x) if isinstance(x, (str, bytes)) else int(x) for x in t.wafer_rdo_vec],
    }}

# Event 0 rot_3st_fwd (arm_id=0): stage0=0.01010, stage1=0.01005 (refit_ok=1), stage2=0.01005 (fwd)
assert abs(rows[(0, 0, 0)]["qop_fit"] - 0.01010) < 1e-6
assert rows[(0, 0, 1)]["refit_ok"] == 1
assert abs(rows[(0, 0, 1)]["qop_fit"] - 0.01005) < 1e-6
assert abs(rows[(0, 0, 2)]["qop_fit"] - 0.01005) < 1e-6
# Ascending z_F sort verified & inherited onto ckf1 (writeMeasurements=False)!
assert rows[(0, 0, 1)]["vol_vec"] == [25, 25, 27]
assert rows[(0, 0, 1)]["sens_vec"] == [1, 2, 3]
assert rows[(0, 0, 1)]["rdo_vec"] == [1, 2, 3]
assert rows[(0, 0, 1)]["n_clus_w1"] == 1
assert rows[(0, 0, 1)]["n_clus_w2"] == 1
assert rows[(0, 0, 1)]["n_clus_w3p"] == 1
assert abs(rows[(0, 0, 1)]["f_2strip"] - 1.0/3.0) < 1e-5

# Event 2 rot_3st_fwd: refit FAILED -> stage1 refit_ok=0 AND copied CKF 0.01040 verbatim!
assert rows[(2, 0, 1)]["refit_ok"] == 0
assert abs(rows[(2, 0, 1)]["qop_fit"] - 0.01040) < 1e-6

# Event 3: missed track
assert rows[(3, 0, 0)]["has_track"] == 0
assert rows[(3, 0, 1)]["has_track"] == 0
assert rows[(3, 0, 2)]["has_track"] == 0

# Event 4: nMeasurements=8 < 12 -> 0 ckf1 entry, fallback copy 0.01077 verbatim, cursor synced for ev5/6!
assert rows[(4, 0, 1)]["refit_ok"] == 0
assert abs(rows[(4, 0, 1)]["qop_fit"] - 0.01077) < 1e-6
assert rows[(5, 0, 1)]["refit_ok"] == 1
assert abs(rows[(5, 0, 1)]["qop_fit"] - 0.01008) < 1e-6
assert rows[(6, 0, 1)]["refit_ok"] == 1
assert abs(rows[(6, 0, 1)]["qop_fit"] - 0.01009) < 1e-6

# Event 4, 5, 6: merge picked bwd (qop_fit=0.00990)
assert abs(rows[(4, 0, 2)]["qop_fit"] - 0.00990) < 1e-6
assert abs(rows[(5, 0, 2)]["qop_fit"] - 0.00990) < 1e-6
assert abs(rows[(6, 0, 2)]["qop_fit"] - 0.00990) < 1e-6

# Rotated (arm_id=0) vs Unrotated (arm_id=4) FASER-frame slope & ref_z_F parity!
for aid in (0, 4):
    assert abs(rows[(0, aid, 1)]["tx_F_fit"] - 0.002) < 1e-5
    assert abs(rows[(0, aid, 1)]["ty_F_fit"] - (-0.003)) < 1e-5
    assert abs(rows[(0, aid, 1)]["ref_z_F_mm"] - (-0.6)) < 1e-4

# Verify hits_micro sign-free residuals match ground truth on side 0 (+1) & side 1 (-1)
h = f.Get("hits_micro")
assert h.GetEntries() == 21
for i in range(h.GetEntries()):
    h.GetEntry(i)
    assert abs(float(h.du_hit_mc_mm) - float(h.du_hit_check_mm)) < 1e-4
print("COMPACT_ROOT_CHECK_OK")
""",
                encoding="utf-8",
            )
            chk = self._run_in_athena(f'python3 "{check_py}"')
            self.assertIn("COMPACT_ROOT_CHECK_OK", chk.stdout)

    def test_4st_local_g4_truth_ift_vs_s1_and_desync_guard(self) -> None:
        with tempfile.TemporaryDirectory(prefix="s13_m4_4st_") as td:
            td_path = Path(td)
            wafer_json = td_path / "wafer_geometry_FASERNU04.json"
            _write_wafer_geom_fixture(wafer_json)

            truth_events = [
                {
                    "source_entry": 0,
                    "event_nr": 500,
                    "barcode": 1,
                    "pdg": 13,
                    "charge": -1,
                    "x0_F": 0.0,
                    "y0_F": 0.0,
                    "z0_F": -1915.0,
                    "p0_GeV": 15.0,
                    "p_g4_ift_GeV": 15.0,
                    "p_g4_s1_GeV": 14.84,
                    "tx0_F": 0.0,
                    "ty0_F": 0.0,
                },
                {
                    "source_entry": 1,
                    "event_nr": 501,
                    "barcode": 1,
                    "pdg": 13,
                    "charge": -1,
                    "x0_F": 0.0,
                    "y0_F": 0.0,
                    "z0_F": -1915.0,
                    "p0_GeV": 15.0,
                    "p_g4_ift_GeV": 15.0,
                    "p_g4_s1_GeV": 14.82,
                    "tx0_F": 0.0,
                    "ty0_F": 0.0,
                },
            ]
            truth_json = td_path / "truth_gun.json"
            truth_json.write_text(json.dumps(truth_events, indent=2) + "\n", encoding="utf-8")

            gen_macro = td_path / "make_s13_4st_inputs.C"
            gen_macro.write_text(
                r"""
#include <TFile.h>
#include <TTree.h>
#include <cstdint>
#include <string>
#include <vector>

void writeArmPair(const std::string& d, const std::string& name, float qop, float tp, bool desync) {
  for (int is1 = 0; is1 < 2; ++is1) {
    std::string fn = d + "/" + name + (is1 ? "_ckf1_summary.root" : "_ckf_summary.root");
    TFile f(fn.c_str(), "RECREATE");
    TTree tr("tree", "tree");
    UInt_t event_nr = 0;
    std::vector<uint32_t> track_nr = {0U};
    std::vector<unsigned int> nMeasurements = {18U}, nOutliers = {0U}, nHoles = {0U}, NDF = {13U}, nMajorityHits = {18U};
    std::vector<float> chi2Sum = {13.0f}, t_p = {tp}, surface_x = {-1908.0f}, surface_y = {0.0f}, surface_z = {0.0f};
    std::vector<float> eLOC0_fit = {0.0f}, eLOC1_fit = {0.0f}, ePHI_fit = {0.0f}, eTHETA_fit = {1.5707963f};
    std::vector<float> eQOP_fit = {qop}, err_eQOP_fit = {0.001f};
    std::vector<double> rMax_hit = {10.0};
    std::vector<uint64_t> majorityParticleId = {1ULL};
    std::vector<bool> hasFittedParams = {true};
    std::vector<std::vector<double>> measVol = {{25.0}}, measLay = {{2.0}};

    tr.Branch("event_nr", &event_nr); tr.Branch("track_nr", &track_nr);
    tr.Branch("nMeasurements", &nMeasurements); tr.Branch("nOutliers", &nOutliers);
    tr.Branch("nHoles", &nHoles); tr.Branch("chi2Sum", &chi2Sum); tr.Branch("NDF", &NDF);
    tr.Branch("rMax_hit", &rMax_hit); tr.Branch("nMajorityHits", &nMajorityHits);
    tr.Branch("majorityParticleId", &majorityParticleId); tr.Branch("t_p", &t_p);
    tr.Branch("hasFittedParams", &hasFittedParams);
    tr.Branch("surface_x", &surface_x); tr.Branch("surface_y", &surface_y); tr.Branch("surface_z", &surface_z);
    tr.Branch("eLOC0_fit", &eLOC0_fit); tr.Branch("eLOC1_fit", &eLOC1_fit);
    tr.Branch("ePHI_fit", &ePHI_fit); tr.Branch("eTHETA_fit", &eTHETA_fit);
    tr.Branch("eQOP_fit", &eQOP_fit); tr.Branch("err_eQOP_fit", &err_eQOP_fit);
    tr.Branch("measurementVolume", &measVol); tr.Branch("measurementLayer", &measLay);

    for (int ev = 0; ev < 2; ++ev) {
      event_nr = static_cast<UInt_t>((is1 && desync && ev == 1) ? 999 : (500 + ev));
      tr.Fill();
    }
    tr.Write();
    f.Close();
  }
}

void make_s13_4st_inputs(const char* outdir) {
  std::string d(outdir);
  writeArmPair(d, "rot_4st_fwd", -1.0f / 15.0f, 15.0f, false);
  writeArmPair(d, "rot_3st_fwd_paired", -1.0f / 14.84f, 14.84f, false);
  writeArmPair(d, "rot_4st_desync", -1.0f / 15.0f, 15.0f, true);
}
""",
                encoding="utf-8",
            )

            out_root = td_path / "compact_4st.root"
            out_json = td_path / "summary_4st.json"
            self._run_in_athena(
                f"""
root -l -b -q '{gen_macro}("{td_path}")' >/dev/null
"{DEFAULT_BIN}" \
  --reco-dir "{td_path}" \
  --truth-json "{truth_json}" \
  --wafer-geom "{wafer_json}" \
  --shard-id "s13_b0_4st_15GeV_neg_00" \
  --scan-mode 4st \
  --beam-p-gev 15.0 \
  --pdg 13 \
  --arms rot_4st_fwd,rot_3st_fwd_paired \
  --primary-hit-arm rot_4st_fwd \
  --output-root "{out_root}" \
  --output-json "{out_json}"
"""
            )
            summary = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(summary["status"], "ok")
            self.assertEqual(summary["truth_sources"]["p_g4_ift"], "truth_gun_json_p_g4_ift_GeV")
            self.assertEqual(summary["truth_sources"]["p_g4_s1"], "truth_gun_json_p_g4_s1_GeV")

            # Verify p_truth_GeV == 15.0 for rot_4st_fwd (arm_id=5) and 14.84/14.82 for rot_3st_fwd_paired (arm_id=7)
            chk = self._run_in_athena(
                f"""
python3 - <<'PY'
import ROOT
f = ROOT.TFile.Open("{out_root}", "READ")
t = f.Get("tracks_s13")
vals = {{}}
for i in range(t.GetEntries()):
    t.GetEntry(i)
    key = (int(round(t.GetLeaf("source_entry").GetValue())), int(round(t.GetLeaf("arm_id").GetValue())), int(round(t.GetLeaf("stage").GetValue())))
    vals[key] = (float(t.p_truth_GeV), float(t.res_qop_norm))
assert abs(vals[(0, 5, 1)][0] - 15.0) < 1e-6
assert abs(vals[(0, 5, 1)][1]) < 1e-5
assert abs(vals[(0, 7, 1)][0] - 14.84) < 1e-6
assert abs(vals[(0, 7, 1)][1]) < 1e-5
assert abs(vals[(1, 7, 1)][0] - 14.82) < 1e-6
print("LOCAL_TRUTH_4ST_OK")
PY
"""
            )
            self.assertIn("LOCAL_TRUTH_4ST_OK", chk.stdout)

            # Also verify realistic M3 4st truth_gun.json (NO explicit p_g4_s1_GeV / p_g4_ift_GeV):
            # p_g4_s1_GeV MUST stay NaN on BOTH rot_4st_fwd and rot_3st_fwd_paired (never contaminated
            # with IFT/S3/ACTS t_p!), while rot_3st_fwd_paired uses S1 t_p_extrap_GeV for p_truth_GeV.
            truth_no_s1 = [
                {k: v for k, v in ev.items() if k not in ("p_g4_s1_GeV", "p_g4_ift_GeV")}
                for ev in truth_events
            ]
            truth_no_s1_json = td_path / "truth_gun_m3_4st.json"
            truth_no_s1_json.write_text(json.dumps(truth_no_s1, indent=2) + "\n", encoding="utf-8")
            out_root_m3 = td_path / "compact_4st_m3.root"
            out_json_m3 = td_path / "summary_4st_m3.json"
            self._run_in_athena(
                f"""
"{DEFAULT_BIN}" \
  --reco-dir "{td_path}" \
  --truth-json "{truth_no_s1_json}" \
  --wafer-geom "{wafer_json}" \
  --shard-id "s13_b0_4st_15GeV_neg_m3" \
  --scan-mode 4st \
  --beam-p-gev 15.0 \
  --pdg 13 \
  --arms rot_4st_fwd,rot_3st_fwd_paired \
  --primary-hit-arm rot_4st_fwd \
  --output-root "{out_root_m3}" \
  --output-json "{out_json_m3}"
"""
            )
            sum_m3 = json.loads(out_json_m3.read_text(encoding="utf-8"))
            self.assertEqual(sum_m3["truth_sources"]["p_g4_s1"], "not_available_on_4st_gun")
            self.assertEqual(sum_m3["truth_sources"]["p_g4_ift"], "gun_vertex_clean_air_gap_z_m1915mm")
            self.assertEqual(sum_m3["truth_sources"]["p_truth_ref_3st_paired"], "writer_extrapolated_t_p_at_s1")
            chk_m3 = self._run_in_athena(
                f"""
python3 - <<'PY'
import math, ROOT
f = ROOT.TFile.Open("{out_root_m3}", "READ")
t = f.Get("tracks_s13")
vals = {{}}
for i in range(t.GetEntries()):
    t.GetEntry(i)
    key = (int(round(t.GetLeaf("source_entry").GetValue())), int(round(t.GetLeaf("arm_id").GetValue())), int(round(t.GetLeaf("stage").GetValue())))
    vals[key] = (
        float(t.p_truth_GeV), float(t.p_g4_s1_GeV), float(t.p_g4_ift_GeV), float(t.t_p_extrap_GeV)
    )
# rot_4st_fwd (arm_id=5): p_g4_s1_GeV is NaN, p_g4_ift_GeV == p_truth_GeV == 15.0
assert math.isnan(vals[(0, 5, 1)][1])
assert abs(vals[(0, 5, 1)][0] - 15.0) < 1e-6
assert abs(vals[(0, 5, 1)][2] - 15.0) < 1e-6
# rot_3st_fwd_paired (arm_id=7): p_g4_s1_GeV is NaN (never contaminated with ACTS t_p!),
# while p_truth_GeV == t_p_extrap_GeV == 14.84 at S1!
assert math.isnan(vals[(0, 7, 1)][1])
assert abs(vals[(0, 7, 1)][0] - 14.84) < 1e-6
assert abs(vals[(0, 7, 1)][3] - 14.84) < 1e-6
print("LOCAL_TRUTH_4ST_M3_SEPARATION_OK")
PY
"""
            )
            self.assertIn("LOCAL_TRUTH_4ST_M3_SEPARATION_OK", chk_m3.stdout)

            # Verify hard failure on ckf <-> ckf1 cursor desync
            desync = self._run_in_athena(
                f"""
"{DEFAULT_BIN}" \
  --reco-dir "{td_path}" \
  --truth-json "{truth_json}" \
  --wafer-geom "{wafer_json}" \
  --shard-id "s13_desync_test" \
  --scan-mode 4st \
  --beam-p-gev 15.0 \
  --pdg 13 \
  --arms rot_4st_desync \
  --primary-hit-arm rot_4st_desync \
  --output-root "{td_path}/bad.root" \
  --output-json "{td_path}/bad.json"
""",
                check=False,
            )
            self.assertNotEqual(desync.returncode, 0)
            self.assertIn("DESYNC", desync.stderr)


if __name__ == "__main__":
    unittest.main()
