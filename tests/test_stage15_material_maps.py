#!/usr/bin/env python3
"""Unit tests for Stage 15 complete 24-surface FASERNU-04 ACTS material map generator (RU-02)."""

from __future__ import annotations

import contextlib
import copy
import gzip
import io
import json
import math
from pathlib import Path
import re
import sys
import tempfile
import unittest

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.generate_stage15_material_maps import (  # noqa: E402
    DEFAULT_FROZEN_CVMFS_MAP,
    EXPECTED_24_GIDS,
    EXPECTED_ROTATED_MATRIX_FLAT,
    PASSIVE_BY_VOL,
    R_F_TO_A,
    REF_PASSIVE_SLABS,
    ROTATED_BASENAME,
    SCT_LAYERS,
    SCT_NX,
    SCT_NY,
    SCT_VOLUMES,
    UNROTATED_BASENAME,
    _average_slabs_acts,
    _gid_key,
    build_complete_fasernu04_maps,
    lookup_surface_tx0,
    main,
    resolve_passive_slabs,
    verify_complete_maps,
)

CVMFS_X_MAX = 122.87999725341797
CVMFS_Y_MAX = 126.08999633789062

SCT_Z_TRANSFORMS = {
    (2, 2): -1885.1075,
    (2, 4): -1853.6075,
    (2, 6): -1822.1075,
    (25, 2): 9.35750000000008,
    (25, 4): 40.85750000000009,
    (25, 6): 72.35750000000009,
    (27, 2): 1199.3575,
    (27, 4): 1230.8575,
    (27, 6): 1262.3575,
    (29, 2): 2389.3575,
    (29, 4): 2420.8575,
    (29, 6): 2452.3575,
}

# Verified FASERNU-04 elemental materials for synthetic M0a catalog fixtures
SYNTHETIC_G4_CATALOG = {
    "Lead": {
        "radlen_mm": 5.61180141357,
        "nuc_inter_len_mm": 182.471529917,
        "density_g_cm3": 11.35,
        "elements": [{"Z": 82.0, "A_g_mol": 207.19, "mass_fraction": 1.0}],
    },
    "Scintillator": {
        "radlen_mm": 425.417033681,
        "nuc_inter_len_mm": 699.938347411,
        "density_g_cm3": 1.032,
        "elements": [
            {"Z": 6.0, "A_g_mol": 12.0112, "mass_fraction": 0.915},
            {"Z": 1.0, "A_g_mol": 1.00797, "mass_fraction": 0.085},
        ],
    },
    "Aluminium": {
        "radlen_mm": 88.9302282572,
        "nuc_inter_len_mm": 388.800048663,
        "density_g_cm3": 2.7,
        "elements": [{"Z": 13.0, "A_g_mol": 26.9815, "mass_fraction": 1.0}],
    },
    "CFRP": {
        "radlen_mm": 238.532731001,
        "nuc_inter_len_mm": 440.260228087,
        "density_g_cm3": 1.78,
        "elements": [
            {"Z": 6.0, "A_g_mol": 12.0112, "mass_fraction": 0.928093481765},
            {"Z": 1.0, "A_g_mol": 1.00797, "mass_fraction": 0.0212682410135},
            {"Z": 8.0, "A_g_mol": 15.9994, "mass_fraction": 0.0506382772212},
        ],
    },
    "Polystyrene": {
        "radlen_mm": 424.349947203,
        "nuc_inter_len_mm": 706.159986635,
        "density_g_cm3": 1.032,
        "elements": [
            {"Z": 6.0, "A_g_mol": 12.0112, "mass_fraction": 0.922578013806},
            {"Z": 1.0, "A_g_mol": 1.00797, "mass_fraction": 0.0774219861942},
        ],
    },
    "Air": {
        "radlen_mm": 301519.52933,
        "nuc_inter_len_mm": 704079.868158,
        "density_g_cm3": 0.001214,
        "elements": [
            {"Z": 7.0, "A_g_mol": 14.0067, "mass_fraction": 0.7494},
            {"Z": 8.0, "A_g_mol": 15.9994, "mass_fraction": 0.2369},
            {"Z": 18.0, "A_g_mol": 39.948, "mass_fraction": 0.0129},
            {"Z": 1.0, "A_g_mol": 1.00797, "mass_fraction": 0.0008},
        ],
    },
}


def _make_synthetic_cvmfs_source_map() -> dict:
    """Create a minimal frozen CVMFS material-maps-alma9.json fixture with stale placeholders."""
    entries = []
    dummy_row = [[{"material": None, "thickness": 0.0} for _ in range(SCT_NX)] for _ in range(SCT_NY)]
    for vol in SCT_VOLUMES:
        for lay in SCT_LAYERS:
            entries.append(
                {
                    "approach": 1,
                    "layer": lay,
                    "volume": vol,
                    "value": {
                        "material": {
                            "binUtility": {
                                "binningdata": [
                                    {
                                        "bins": SCT_NX,
                                        "max": CVMFS_X_MAX,
                                        "min": -CVMFS_X_MAX,
                                        "option": "open",
                                        "type": "equidistant",
                                        "value": "binX",
                                    },
                                    {
                                        "bins": SCT_NY,
                                        "max": CVMFS_Y_MAX,
                                        "min": -CVMFS_Y_MAX,
                                        "option": "open",
                                        "type": "equidistant",
                                        "value": "binY",
                                    },
                                ],
                                "transform": {
                                    "rotation": None,
                                    "translation": [0.0, 0.0, SCT_Z_TRANSFORMS[(vol, lay)]],
                                },
                            },
                            # Intentionally include legacy junk to confirm generator overwrites 100% from M0a
                            "data": copy.deepcopy(dummy_row),
                            "mapMaterial": True,
                            "mappingType": "Default",
                            "type": "binned",
                        }
                    },
                }
            )

    # Stale zero-material placeholders present in legacy CVMFS map (must NOT survive into Stage 15!)
    for stale_vol in (3, 5, 6, 8, 10, 26, 28):
        entries.append(
            {
                "layer": 2,
                "sensitive": 1,
                "volume": stale_vol,
                "value": {
                    "material": {
                        "binUtility": {
                            "binningdata": [
                                {"bins": 2, "max": 100.0, "min": -100.0, "option": "open", "type": "equidistant", "value": "binX"},
                                {"bins": 2, "max": 100.0, "min": -100.0, "option": "open", "type": "equidistant", "value": "binY"},
                            ],
                            "transform": {"rotation": None, "translation": [0.0, 0.0, 0.0]},
                        },
                        "data": [[{"material": None, "thickness": 0.0}] * 2] * 2,
                        "mapMaterial": True,
                        "mappingType": "Default",
                        "type": "binned",
                    }
                },
            }
        )
    entries.sort(key=_gid_key)

    return {
        "Surfaces": {
            "acts-geometry-hierarchy-map": {
                "format-version": 0,
                "value-identifier": "Material Surface Map",
            },
            "entries": entries,
        },
        "Volumes": {
            "acts-geometry-hierarchy-map": {
                "format-version": 0,
                "value-identifier": "Material Volume Map",
            },
            "entries": [],
        },
    }


def _make_synthetic_sct_60x120(*, include_catalog: bool = True) -> dict:
    """Build a realistic Section 1.2 M0a `g4_fasernu04_sct_60x120` fixture.

    At clean (25, 0), each station has 3 planes * 0.57 mm Si + 2 * 0.40 mm CFRP + 94 mm intra-station Air,
    totalling ~0.02193 X0/station -> S1..S3 (+ 2 ShortDipole Air discs) = 0.07305 X0 (0.05% vs G4 0.07309).
    Also includes realistic x=0 Si overlap (~0.025 X0/plane), outer hybrid cells (~0.06 X0), and corner vacuum.
    """
    si_mat = (93.662834, 456.606498, 28.086, 14.0, 8.2959481592e-5)
    cfrp_mat = tuple(REF_PASSIVE_SLABS["dipole0_cfrp"]["material"])
    air_mat = tuple(REF_PASSIVE_SLABS["short_dipole_air"]["material"])

    def _slab6(layers):
        avg = _average_slabs_acts(layers)
        return list(avg["material"]) + [avg["thickness"]]

    # Clean Si+Air (+ front/back 0.40 mm CFRP on lay=2 and lay=6)
    l2_clean = _slab6([(cfrp_mat, 0.40), (si_mat, 0.57), (air_mat, 33.28)])
    l4_clean = _slab6([(si_mat, 0.57), (air_mat, 30.93)])
    l6_clean = _slab6([(si_mat, 0.57), (cfrp_mat, 0.40), (air_mat, 33.28)])

    # Slightly thicker central x=0 overlap and outer hybrid strip (well below 0.25 X0 chimera guard)
    l2_overlap = _slab6([(cfrp_mat, 0.40), (si_mat, 1.14), (air_mat, 32.71)])
    l4_overlap = _slab6([(si_mat, 1.14), (air_mat, 30.36)])
    l6_overlap = _slab6([(si_mat, 1.14), (cfrp_mat, 0.40), (air_mat, 32.71)])

    l_hybrid = _slab6([(cfrp_mat, 0.40), (si_mat, 2.50), (air_mat, 30.0)])
    vac_cell = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0]

    def _build_layer_grid(clean_cell, ovl_cell):
        grid = []
        for iy in range(SCT_NY):
            row = []
            for ix in range(SCT_NX):
                if (ix == 0 or ix == SCT_NX - 1) and (iy == 0 or iy == SCT_NY - 1):
                    row.append(list(vac_cell))
                elif ix in (29, 30):
                    row.append(list(ovl_cell))
                elif ix in (15, 44):
                    row.append(list(l_hybrid))
                else:
                    row.append(list(clean_cell))
            grid.append(row)
        return grid

    base_layers = {
        "2": _build_layer_grid(l2_clean, l2_overlap),
        "4": _build_layer_grid(l4_clean, l4_overlap),
        "6": _build_layer_grid(l6_clean, l6_overlap),
    }

    z_centers = {"2": -1860.15, "25": 47.40, "27": 1237.40, "29": 2427.40}
    stations = {
        vol_k: {"z_center_mm": z_centers[vol_k], "layers": copy.deepcopy(base_layers)}
        for vol_k in ("2", "25", "27", "29")
    }

    return {
        "schema_version": 1,
        "geometry": "FASERNU-04",
        "conditions": "OFLCOND-FASER-05",
        "frame": "physical_faser_F_mm",
        "subrays_per_cell": 9,
        "binning": {
            "x_min_mm": -CVMFS_X_MAX,
            "x_max_mm": CVMFS_X_MAX,
            "n_x": SCT_NX,
            "y_min_mm": -CVMFS_Y_MAX,
            "y_max_mm": CVMFS_Y_MAX,
            "n_y": SCT_NY,
        },
        "plane_windows_z_local_mm": {
            "2": [-50.0, -15.75],
            "4": [-15.75, 15.75],
            "6": [15.75, 50.0],
        },
        "materials_catalog": copy.deepcopy(SYNTHETIC_G4_CATALOG) if include_catalog else {},
        "stations": stations,
        "station_parity_max_abs_diff_tx0": 0.0,
    }


class TestStage15MaterialMaps(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.source_map = _make_synthetic_cvmfs_source_map()
        cls.sct_payload = _make_synthetic_sct_60x120(include_catalog=True)

    def test_24_surface_inventory_ascending_gids_and_empty_volumes(self) -> None:
        slabs, sources = resolve_passive_slabs(self.sct_payload)
        self.assertTrue(all(src == "g4_materials_catalog" for src in sources.values()))

        unrot, rot, sct_stats = build_complete_fasernu04_maps(self.source_map, self.sct_payload, slabs)
        summary = verify_complete_maps(self.source_map, unrot, rot)

        self.assertEqual(summary["total_surface_entries"], 24)
        self.assertEqual(summary["nonzero_surface_entries"], 24)
        self.assertEqual(summary["volumes_entries_count"], 0)
        self.assertEqual(unrot["Volumes"]["entries"], [])
        self.assertEqual(rot["Volumes"]["entries"], [])

        unrot_gids = tuple(_gid_key(e) for e in unrot["Surfaces"]["entries"])
        rot_gids = tuple(_gid_key(e) for e in rot["Surfaces"]["entries"])
        self.assertEqual(unrot_gids, EXPECTED_24_GIDS)
        self.assertEqual(rot_gids, EXPECTED_24_GIDS)
        self.assertEqual(len(sct_stats), 12)

        # Verify vacuum corner cells were mapped cleanly to ACTS {"material": None, "thickness": 0.0}
        s1_l2 = next(e for e in unrot["Surfaces"]["entries"] if _gid_key(e) == (25, 0, 2, 1, 0))
        self.assertEqual(s1_l2["value"]["material"]["data"][0][0], {"material": None, "thickness": 0.0})
        self.assertEqual(
            s1_l2["value"]["material"]["data"][SCT_NY - 1][SCT_NX - 1],
            {"material": None, "thickness": 0.0},
        )
        # Non-vacuum clean cell is strictly populated
        self.assertIsNotNone(s1_l2["value"]["material"]["data"][60][36]["material"])

        # Confirm stale vol=3,5,6,8,10 placeholders are completely gone
        vols_present = {int(e["volume"]) for e in unrot["Surfaces"]["entries"]}
        self.assertTrue(vols_present.isdisjoint({3, 5, 6, 8, 10}))
        self.assertEqual(vols_present, {2, 4, 7, 9, 11, 14, 16, 17, 18, 20, 23, 25, 26, 27, 28, 29})

    def test_trigger_staggered_y_transforms_and_4mm_overlap_both_frames(self) -> None:
        slabs, _ = resolve_passive_slabs(self.sct_payload)
        unrot, rot, _ = build_complete_fasernu04_maps(self.source_map, self.sct_payload, slabs)

        unrot_by_gid = {_gid_key(e): e for e in unrot["Surfaces"]["entries"]}
        rot_by_gid = {_gid_key(e): e for e in rot["Surfaces"]["entries"]}

        e20_u = unrot_by_gid[(20, 0, 2, 0, 1)]
        e23_u = unrot_by_gid[(23, 0, 2, 0, 1)]
        e20_r = rot_by_gid[(20, 0, 2, 0, 1)]
        e23_r = rot_by_gid[(23, 0, 2, 0, 1)]

        # Exact staggered translations in FASER F and ACTS rotated A frames
        self.assertEqual(e20_u["value"]["material"]["binUtility"]["transform"]["translation"], [0.0, 93.0, -36.65])
        self.assertEqual(e23_u["value"]["material"]["binUtility"]["transform"]["translation"], [0.0, -103.0, -21.75])
        self.assertEqual(e20_r["value"]["material"]["binUtility"]["transform"]["translation"], [-36.65, 93.0, 0.0])
        self.assertEqual(e23_r["value"]["material"]["binUtility"]["transform"]["translation"], [-21.75, -103.0, 0.0])
        self.assertEqual(e20_r["value"]["material"]["binUtility"]["transform"]["rotation"], EXPECTED_ROTATED_MATRIX_FLAT)
        self.assertEqual(e23_r["value"]["material"]["binUtility"]["transform"]["rotation"], EXPECTED_ROTATED_MATRIX_FLAT)

        # Exact 11.0 mm Scint+Al slab properties & 0.034751 X0 per plate
        c20 = e20_u["value"]["material"]["data"][0][0]
        self.assertAlmostEqual(c20["thickness"], 11.0, places=9)
        self.assertAlmostEqual(c20["thickness"] / c20["material"][0], 0.03475112, places=6)

        # Verify exact 4 mm overlap y in [-7, -3] in BOTH frames
        for y_f, expected_sum in (
            (93.0, 0.03475112),
            (0.0, 0.03475112),
            (-2.99, 0.03475112),
            (-3.01, 0.06950223),
            (-5.0, 0.06950223),
            (-6.99, 0.06950223),
            (-7.01, 0.03475112),
            (-50.0, 0.03475112),
            (-103.0, 0.03475112),
        ):
            p20_f = (25.0, y_f, -36.65)
            p23_f = (25.0, y_f, -21.75)
            p20_a = tuple(float(v) for v in (R_F_TO_A @ np.array(p20_f)))
            p23_a = tuple(float(v) for v in (R_F_TO_A @ np.array(p23_f)))

            tx20_u, _, _ = lookup_surface_tx0(e20_u, p20_f, shape="plane")
            tx23_u, _, _ = lookup_surface_tx0(e23_u, p23_f, shape="plane")
            tx20_r, _, _ = lookup_surface_tx0(e20_r, p20_a, shape="plane")
            tx23_r, _, _ = lookup_surface_tx0(e23_r, p23_a, shape="plane")

            self.assertEqual(tx20_u, tx20_r)
            self.assertEqual(tx23_u, tx23_r)
            self.assertAlmostEqual(tx20_u + tx23_u, expected_sum, places=5)

    def test_dipole_windows_and_air_discs_geometry_and_radial_clip(self) -> None:
        slabs, _ = resolve_passive_slabs(self.sct_payload)
        unrot, rot, _ = build_complete_fasernu04_maps(self.source_map, self.sct_payload, slabs)
        unrot_by_gid = {_gid_key(e): e for e in unrot["Surfaces"]["entries"]}
        rot_by_gid = {_gid_key(e): e for e in rot["Surfaces"]["entries"]}

        expected_dipoles = (
            (16, -1565.50, 101.0, 0.40, 0.001677),
            (17, -815.30, 100.0, 1561.2, 0.005178),
            (18, -63.80, 101.0, 3.00, 0.007070),
            (26, 637.40, 100.0, 1095.19, 0.003632),
            (28, 1837.40, 100.0, 1095.19, 0.003632),
        )
        for vol, z_f, r_max, thick, exp_tx0 in expected_dipoles:
            gid = (vol, 0, 2, 0, 1)
            eu = unrot_by_gid[gid]
            er = rot_by_gid[gid]
            self.assertEqual(PASSIVE_BY_VOL[vol]["shape"], "disc")
            self.assertEqual(eu["value"]["material"]["binUtility"]["transform"]["translation"], [0.0, 0.0, z_f])
            self.assertEqual(er["value"]["material"]["binUtility"]["transform"]["translation"], [z_f, 0.0, 0.0])
            bd = eu["value"]["material"]["binUtility"]["binningdata"]
            self.assertEqual([(b["min"], b["max"], b["bins"]) for b in bd], [(-r_max, r_max, 2), (-r_max, r_max, 2)])
            cell = eu["value"]["material"]["data"][0][0]
            self.assertAlmostEqual(cell["thickness"], thick, places=6)
            self.assertAlmostEqual(cell["thickness"] / cell["material"][0], exp_tx0, places=5)

            # Check radial clipping in both frames
            for r_test, exp_in in ((0.0, True), (95.0, True), (100.5, r_max > 100.5), (105.0, False)):
                pt_f = (r_test, 0.0, z_f)
                pt_a = tuple(float(v) for v in (R_F_TO_A @ np.array(pt_f)))
                tx_u, in_u, _ = lookup_surface_tx0(eu, pt_f, shape="disc")
                tx_r, in_r, _ = lookup_surface_tx0(er, pt_a, shape="disc")
                self.assertEqual(in_u, exp_in)
                self.assertEqual(in_r, exp_in)
                self.assertEqual(tx_u, tx_r)
                if not exp_in:
                    self.assertEqual(tx_u, 0.0)

    def test_chimera_and_corrupted_input_fail_fast_guards(self) -> None:
        slabs, _ = resolve_passive_slabs(self.sct_payload)

        # 1. Exact boundary t/X0 == 0.25 MUST raise ValueError
        bad_edge = copy.deepcopy(self.sct_payload)
        bad_edge["stations"]["27"]["layers"]["4"][10][10] = [100.0, 400.0, 28.0, 14.0, 8e-5, 25.0]
        with self.assertRaisesRegex(ValueError, "Chimera"):
            build_complete_fasernu04_maps(self.source_map, bad_edge, slabs)

        # 2. NdFeB yoke chimera (~51 X0 on S2) MUST raise ValueError
        bad_yoke = copy.deepcopy(self.sct_payload)
        bad_yoke["stations"]["27"]["layers"]["2"][0][30] = [14.0, 150.0, 60.0, 28.0, 1.2e-4, 714.0]
        with self.assertRaisesRegex(ValueError, "Chimera"):
            build_complete_fasernu04_maps(self.source_map, bad_yoke, slabs)

        # 3. Legacy S3 l=2 ring (~5.4 X0) MUST raise ValueError
        bad_s3 = copy.deepcopy(self.sct_payload)
        bad_s3["stations"]["29"]["layers"]["2"][5][5] = [18.0, 170.0, 55.0, 26.0, 1.4e-4, 97.2]
        with self.assertRaisesRegex(ValueError, "Chimera"):
            build_complete_fasernu04_maps(self.source_map, bad_s3, slabs)

        # 4. Legacy Trigger leak on S1 l=2 (+0.035 X0 at clean (25,0)) MUST fail verify_complete_maps
        bad_trig_leak = copy.deepcopy(self.sct_payload)
        for iy in range(SCT_NY):
            for ix in range(SCT_NX):
                if bad_trig_leak["stations"]["25"]["layers"]["2"][iy][ix][5] > 0.0:
                    bad_trig_leak["stations"]["25"]["layers"]["2"][iy][ix] = [
                        316.5366, 652.4709, 7.4125, 3.9215, 1.5968e-4, 14.0
                    ]
        unrot_leak, rot_leak, _ = build_complete_fasernu04_maps(self.source_map, bad_trig_leak, slabs)
        with self.assertRaisesRegex(ValueError, "S1 l=2 Trigger leak"):
            verify_complete_maps(self.source_map, unrot_leak, rot_leak)

        # 5. NaN, negative thickness, positive thickness with X0==0, and wrong grid shape MUST raise
        bad_nan = copy.deepcopy(self.sct_payload)
        bad_nan["stations"]["2"]["layers"]["2"][10][10][5] = float("nan")
        with self.assertRaisesRegex(ValueError, "Non-finite"):
            build_complete_fasernu04_maps(self.source_map, bad_nan, slabs)

        bad_neg = copy.deepcopy(self.sct_payload)
        bad_neg["stations"]["2"]["layers"]["2"][10][10][5] = -0.1
        with self.assertRaisesRegex(ValueError, "Negative"):
            build_complete_fasernu04_maps(self.source_map, bad_neg, slabs)

        bad_zero_x0 = copy.deepcopy(self.sct_payload)
        bad_zero_x0["stations"]["2"]["layers"]["2"][10][10] = [0.0, 400.0, 28.0, 14.0, 8e-5, 0.5]
        with self.assertRaisesRegex(ValueError, "Invalid positive-thickness"):
            build_complete_fasernu04_maps(self.source_map, bad_zero_x0, slabs)

        bad_shape = copy.deepcopy(self.sct_payload)
        bad_shape["stations"]["2"]["layers"]["2"] = bad_shape["stations"]["2"]["layers"]["2"][:-1]
        with self.assertRaisesRegex(ValueError, "expected 120 rows"):
            build_complete_fasernu04_maps(self.source_map, bad_shape, slabs)

        # 6. Corrupted G4 materials_catalog (wrong density / molarRho) MUST fail resolve_passive_slabs
        bad_cat = copy.deepcopy(self.sct_payload)
        bad_cat["materials_catalog"]["Lead"]["density_g_cm3"] = 113.5  # 10x error
        with self.assertRaisesRegex(ValueError, "Passive slab 'lead'"):
            resolve_passive_slabs(bad_cat)

    def test_budget_closure_and_r_f_to_a_invariance(self) -> None:
        # Also verify fallback to verified Section 2.2 constants when materials_catalog is absent
        sct_no_cat = _make_synthetic_sct_60x120(include_catalog=False)
        slabs, sources = resolve_passive_slabs(sct_no_cat)
        self.assertTrue(all(src == "verified_section_2_2_constants" for src in sources.values()))

        unrot, rot, _ = build_complete_fasernu04_maps(self.source_map, sct_no_cat, slabs)
        summary = verify_complete_maps(self.source_map, unrot, rot)

        b = summary["budgets_t_over_X0"]
        self.assertAlmostEqual(b["lead_100mm"], 17.819590, places=5)
        self.assertAlmostEqual(b["veto_scint_al_21mm"], 0.058257, places=5)
        self.assertAlmostEqual(b["trigger_scint_al_11mm"], 0.034751, places=5)
        self.assertAlmostEqual(b["trigger_4mm_overlap"], 0.069502, places=5)
        self.assertAlmostEqual(b["i4_total"], 18.052620, places=4)
        self.assertLess(b["i4_rel_diff"], 1e-4)
        self.assertAlmostEqual(b["i5_clean_incl_s1_cfrp"], 0.050352, places=5)
        self.assertLess(b["i5_clean_rel_diff"], 1e-3)
        self.assertAlmostEqual(b["i5_overlap_incl_s1_cfrp"], 0.085103, places=5)
        self.assertLess(b["i5_overlap_rel_diff"], 1e-3)
        self.assertAlmostEqual(b["s1_s3_total_clean_25_0"], 0.07305, places=4)
        self.assertLess(b["s1_s3_rel_diff"], 1e-3)

        r_check = summary["r_f_to_a_closure"]
        self.assertEqual(r_check["points_per_surface"], 4096)
        self.assertEqual(r_check["surfaces_checked"], 24)
        self.assertLess(r_check["max_local_coordinate_diff_mm"], 1e-11)
        self.assertTrue(r_check["data_bit_identical"])
        self.assertTrue(r_check["zero_negative_zero_verified"])
        self.assertTrue(r_check["fasernu03_04_z_invariance_verified"])

    def test_cli_end_to_end_deterministic_gz_zero_neg_zero_and_optional_pkg_dir(self) -> None:
        with tempfile.TemporaryDirectory(prefix="stage15_mat_maps_test_") as tmp_str:
            tmp = Path(tmp_str)
            src_path = tmp / "cvmfs_source.json"
            sct_gz_path = tmp / "g4_fasernu04_sct_60x120.json.gz"
            src_path.write_text(json.dumps(self.source_map), encoding="utf-8")
            with gzip.open(sct_gz_path, "wt", encoding="utf-8") as gz_out:
                json.dump(self.sct_payload, gz_out)

            eos_dir_1 = tmp / "eos1"
            pkg_dir_1 = tmp / "pkg1"
            buf1 = io.StringIO()
            with contextlib.redirect_stdout(buf1):
                main(
                    [
                        "--sct-grid", str(sct_gz_path),
                        "--source", str(src_path),
                        "--eos-out-dir", str(eos_dir_1),
                        "--package-data-dir", str(pkg_dir_1),
                    ]
                )

            eos_dir_2 = tmp / "eos2"
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                main(
                    [
                        "--sct-grid", str(sct_gz_path),
                        "--source", str(src_path),
                        "--eos-out-dir", str(eos_dir_2),
                    ]
                )

            for base in (UNROTATED_BASENAME, ROTATED_BASENAME):
                j1 = eos_dir_1 / f"{base}.json"
                g1 = eos_dir_1 / f"{base}.json.gz"
                j2 = eos_dir_2 / f"{base}.json"
                g2 = eos_dir_2 / f"{base}.json.gz"
                pg = pkg_dir_1 / f"{base}.json.gz"

                self.assertTrue(j1.is_file() and g1.is_file() and pg.is_file())
                # Byte-identical deterministic outputs across runs and EOS vs package data dir
                self.assertEqual(j1.read_bytes(), j2.read_bytes())
                self.assertEqual(g1.read_bytes(), g2.read_bytes())
                self.assertEqual(g1.read_bytes(), pg.read_bytes())

                # Zero "-0.0" tokens in serialized JSON
                raw_text = j1.read_text(encoding="utf-8")
                self.assertIsNone(re.search(r"(?<![0-9])-0\.0(?![0-9])", raw_text))
                # Gzip payload matches uncompressed JSON byte-for-byte
                self.assertEqual(gzip.decompress(g1.read_bytes()), j1.read_bytes())
                # Gzip header mtime bytes [4:8] must be 0x00000000 (deterministic mtime=0)
                self.assertEqual(g1.read_bytes()[4:8], b"\x00\x00\x00\x00")

            summary_file = eos_dir_1 / "material_map_generation_summary.json"
            self.assertTrue(summary_file.is_file())
            summary = json.loads(summary_file.read_text(encoding="utf-8"))
            self.assertEqual(summary, json.loads(buf1.getvalue()))
            self.assertEqual(summary["total_surface_entries"], 24)
            self.assertIsNotNone(summary["outputs"]["pkg_unrotated_gz"])

            summary_2 = json.loads((eos_dir_2 / "material_map_generation_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary_2, json.loads(buf2.getvalue()))
            self.assertIsNone(summary_2["outputs"]["pkg_unrotated_gz"])

    def test_real_frozen_cvmfs_template_readonly_compatibility(self) -> None:
        if not DEFAULT_FROZEN_CVMFS_MAP.is_file():
            self.skipTest("Frozen CVMFS material-maps-alma9.json not mounted in this environment")
        real_source = json.loads(DEFAULT_FROZEN_CVMFS_MAP.read_text(encoding="utf-8"))
        slabs, _ = resolve_passive_slabs(self.sct_payload)
        unrot, rot, _ = build_complete_fasernu04_maps(real_source, self.sct_payload, slabs)
        summary = verify_complete_maps(real_source, unrot, rot)
        self.assertEqual(summary["total_surface_entries"], 24)
        self.assertEqual(summary["nonzero_surface_entries"], 24)
        self.assertLess(summary["r_f_to_a_closure"]["max_local_coordinate_diff_mm"], 1e-11)


if __name__ == "__main__":
    unittest.main()
