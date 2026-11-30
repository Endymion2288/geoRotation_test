#!/usr/bin/env python3
"""Stage 11 Task 4 (S11-B4) Local-Truth Muon Gun Simulation, Digitization,
Multi-Arm Reconstruction (R0, R7, R7_eloss_off), and Compact Worker Reduction.

Generates monoenergetic mu+ / mu- from z_F = -3990.0 mm over a uniform disk
r <= 100 mm across the full FASERNU-04 (OFLCOND-FASER-05) geometry, logs exact
instantaneous Geant4 momentum at z_F = {-3163, -3112, -1970, -1860, -1600,
+47.4, +1237.4, +2427.4} mm and at every SCT sensor hit, digitizes with real
FaserSCT_Digitization, reconstructs in a single pass with real Calypso CKF2
(R0_rot_only, R7_all_stage09, R7_eloss_off), and reduces to a compact JSON.gz
per shard for Task 4 Step 4b and Task 2 outer-bore local-truth closure.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
import csv
import gzip
import json
import math
import os
from pathlib import Path
import random
import statistics
import sys
import time
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from configs.mr_matrix_configs import (  # noqa: E402
    DEFAULT_ROTATED_MATERIAL_MAP,
    DEFAULT_UNROTATED_MATERIAL_MAP,
    get_arm_config,
)
from configs.matrix_tracking_runner import (  # noqa: E402
    _configure_isolated_ckf_arm,
    apply_geometry_rotation_flag,
    build_arm_output_paths,
    collect_loaded_libs,
)

FULL_DETECTORS = [
    "Emulsion",
    "Veto",
    "Trigger",
    "Preshower",
    "VetoNu",
    "FaserSCT",
    "Ecal",
    "Dipole",
    "Trench",
]

PLANE_NAMES = [
    "z_m3163_post_concrete",
    "z_m3112_vetonu",
    "z_m1970_post_fasernu",
    "z_m1860_ift",
    "z_m1600_post_veto_pb",
    "z_p47_4_s1",
    "z_p1237_4_s2",
    "z_p2427_4_s3",
]


def cmd_simulate(args: argparse.Namespace) -> int:
    t0 = time.monotonic()
    # Deterministic seeding for RadialPosSampler (uses Python random module!)
    random.seed(int(args.seed))

    if args.no_truth_logs:
        os.environ.pop("FASER_PLANE_LOCAL_TRUTH_FILE", None)
        os.environ.pop("FASER_SCT_LOCAL_TRUTH_FILE", None)
    else:
        if args.plane_truth_csv:
            os.environ["FASER_PLANE_LOCAL_TRUTH_FILE"] = str(Path(args.plane_truth_csv).resolve())
        if args.sensor_truth_csv:
            os.environ["FASER_SCT_LOCAL_TRUTH_FILE"] = str(Path(args.sensor_truth_csv).resolve())

    from AthenaCommon.Configurable import Configurable
    from AthenaConfiguration.Enums import BeamType, ProductionStep
    from CalypsoConfiguration.AllConfigFlags import initConfigFlags
    from CalypsoConfiguration.DetectorConfigFlags import setupDetectorsFromList
    from CalypsoConfiguration.MainServicesConfig import MainServicesCfg
    from Campaigns.Utils import Campaign

    Configurable.configurableRun3Behavior = True
    flags = initConfigFlags()
    flags.Input.isMC = True
    flags.Input.ProjectName = "mc24"
    flags.IOVDb.DatabaseInstance = "OFLP200"
    flags.IOVDb.GlobalTag = "OFLCOND-FASER-05"
    flags.GeoModel.FaserVersion = "FASERNU-04"
    flags.Concurrency.NumThreads = 0
    flags.Concurrency.NumConcurrentEvents = 1
    setupDetectorsFromList(flags, FULL_DETECTORS, toggle_geometry=True)
    flags.Exec.MaxEvents = int(args.events)

    flags.Common.ProductionStep = ProductionStep.Simulation
    flags.Input.RunNumbers = [int(args.run_number)]
    flags.Input.LumiBlockNumbers = [1]
    flags.Input.OverrideRunNumber = True
    flags.Input.MCCampaign = Campaign.Unknown
    flags.Input.TypedCollections = []
    flags.Input.MetadataItems = []
    flags.Beam.Type = BeamType.Collisions
    flags.Sim.PhysicsList = "FTFP_BERT"
    flags.Sim.ReleaseGeoModel = False
    flags.Sim.IncludeParentsInG4Event = True

    mass_MeV = 105.6583755
    p_MeV = float(args.p_gev) * 1000.0
    energy_MeV = math.hypot(p_MeV, mass_MeV)
    # Negative radius -> RadialPosSampler uniform in area over r <= |radius|
    gun = dict(
        Generator="SingleParticle",
        pid=int(args.pdg),
        energy=energy_MeV,
        mass=mass_MeV,
        x=0.0,
        y=0.0,
        z=float(args.gun_z_mm),
        radius=-abs(float(args.radius_mm)),
        ang_distr="EMThetaXY",
        theta_x=[-float(args.theta_half_rad), float(args.theta_half_rad)],
        theta_y=[-float(args.theta_half_rad), float(args.theta_half_rad)],
        t=0.0,
        axialTiming=True,
        randomSeed=int(args.seed),
    )
    flags.addFlag("Sim.Gun", gun)
    flags.addFlag("Input.InitialTimeStamp", 0)
    flags.Output.HITSFileName = str(Path(args.output).resolve())
    flags.lock()

    acc = MainServicesCfg(flags)
    from FaserParticleGun.FaserParticleGunConfig import FaserParticleGunCfg
    from McEventSelector.McEventSelectorConfig import McEventSelectorCfg
    from xAODEventInfoCnv.xAODEventInfoCnvConfig import EventInfoCnvAlgCfg
    from G4FaserAlg.G4FaserAlgConfig import G4FaserAlgCfg, getG4FaserAlgItemList
    from OutputStreamAthenaPool.OutputStreamConfig import OutputStreamCfg
    from xAODMetaDataCnv.InfileMetaDataConfig import SetupMetaDataForStreamCfg

    acc.merge(FaserParticleGunCfg(flags), sequenceName="AthBeginSeq")
    acc.merge(McEventSelectorCfg(flags))
    acc.merge(EventInfoCnvAlgCfg(flags, disableBeamSpot=True))
    acc.merge(G4FaserAlgCfg(flags))
    acc.merge(
        OutputStreamCfg(
            flags,
            "HITS",
            ItemList=getG4FaserAlgItemList(flags),
            disableEventTag=True,
            AcceptAlgs=["G4FaserAlg"],
        )
    )
    acc.merge(SetupMetaDataForStreamCfg(flags, "HITS", AcceptAlgs=["G4FaserAlg"]))
    acc.getService("MessageSvc").defaultLimit = 20

    sc = acc.run(maxEvents=int(args.events))
    meta = {
        "stage": "simulate",
        "success": bool(sc.isSuccess()),
        "wall_seconds": round(time.monotonic() - t0, 3),
        "events": int(args.events),
        "pdg": int(args.pdg),
        "p_gev": float(args.p_gev),
        "gun_z_mm": float(args.gun_z_mm),
        "radius_mm": float(args.radius_mm),
        "theta_half_rad": float(args.theta_half_rad),
        "seed": int(args.seed),
        "no_truth_logs": bool(args.no_truth_logs),
        "loaded_g4_libs": sorted(
            {
                line.split()[-1]
                for line in Path("/proc/self/maps").read_text(errors="replace").splitlines()
                if "libFaserGeant4" in line and ".so" in line
            }
        ),
    }
    if args.meta_json:
        Path(args.meta_json).write_text(json.dumps(meta, indent=2) + "\n")
    return int(sc.isFailure())


def cmd_digitize(args: argparse.Namespace) -> int:
    t0 = time.monotonic()
    from AthenaCommon.Configurable import Configurable
    from CalypsoConfiguration.AllConfigFlags import initConfigFlags
    from CalypsoConfiguration.DetectorConfigFlags import setupDetectorsFromList
    from CalypsoConfiguration.MainServicesConfig import MainServicesCfg

    Configurable.configurableRun3Behavior = True
    flags = initConfigFlags()
    flags.Input.isMC = True
    flags.Input.ProjectName = "mc24"
    flags.IOVDb.DatabaseInstance = "OFLP200"
    flags.IOVDb.GlobalTag = "OFLCOND-FASER-05"
    flags.GeoModel.FaserVersion = "FASERNU-04"
    flags.Concurrency.NumThreads = 0
    flags.Concurrency.NumConcurrentEvents = 1
    setupDetectorsFromList(flags, FULL_DETECTORS, toggle_geometry=True)
    flags.Input.Files = [str(Path(args.input).resolve())]
    flags.Output.RDOFileName = str(Path(args.output).resolve())
    flags.Digitization.EnableTruth = True
    flags.Beam.NumberOfCollisions = 0.0
    flags.Exec.MaxEvents = int(args.events)
    flags.lock()

    acc = MainServicesCfg(flags)
    from AthenaPoolCnvSvc.PoolReadConfig import PoolReadCfg
    from AthenaPoolCnvSvc.PoolWriteConfig import PoolWriteCfg
    from FaserGeoModel.FaserGeoModelConfig import FaserGeometryCfg
    from FaserSCT_Digitization.FaserSCT_DigitizationConfigNew import FaserSCT_DigitizationCfg
    from OutputStreamAthenaPool.OutputStreamConfig import OutputStreamCfg
    from xAODMetaDataCnv.InfileMetaDataConfig import SetupMetaDataForStreamCfg

    acc.merge(PoolReadCfg(flags))
    acc.merge(PoolWriteCfg(flags))
    acc.merge(FaserGeometryCfg(flags))
    acc.merge(FaserSCT_DigitizationCfg(flags))
    acc.merge(
        OutputStreamCfg(
            flags,
            "RDO",
            ItemList=[
                "McEventCollection#*",
                "FaserSiHitCollection#SCT_Hits",
                "xAOD::FaserEventInfo#*",
                "xAOD::FaserEventInfoAux#*",
            ],
        )
    )
    acc.merge(SetupMetaDataForStreamCfg(flags, "RDO"))
    acc.getService("MessageSvc").defaultLimit = 20

    sc = acc.run(maxEvents=int(args.events))
    if args.meta_json:
        Path(args.meta_json).write_text(
            json.dumps(
                {
                    "stage": "digitize",
                    "success": bool(sc.isSuccess()),
                    "wall_seconds": round(time.monotonic() - t0, 3),
                },
                indent=2,
            )
            + "\n"
        )
    return int(sc.isFailure())


def build_task4_arm_configs(rotated_mat: str) -> list[dict[str, Any]]:
    """Build exact R0_rot_only, R7_all_stage09, and R7_eloss_off configs."""
    r0 = get_arm_config(
        "R0_rot_only",
        unrotated_material_map=DEFAULT_UNROTATED_MATERIAL_MAP,
        rotated_material_map=rotated_mat,
        abs_pdg_hypothesis=13,
        geometry="FASERNU-04",
        conditions="OFLCOND-FASER-05",
        tracking_mode="3station_forward",
    )
    r7 = get_arm_config(
        "R7_all_stage09",
        unrotated_material_map=DEFAULT_UNROTATED_MATERIAL_MAP,
        rotated_material_map=rotated_mat,
        abs_pdg_hypothesis=13,
        geometry="FASERNU-04",
        conditions="OFLCOND-FASER-05",
        tracking_mode="3station_forward",
    )
    r7_no_eloss = deepcopy(r7)
    r7_no_eloss["arm_id"] = "R7_eloss_off"
    r7_no_eloss["faser_acts"]["CkfEnergyLoss"] = False
    return [r0, r7, r7_no_eloss]


def cmd_reconstruct(args: argparse.Namespace) -> int:
    t0 = time.monotonic()
    out_dir = Path(args.output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    arm_configs = build_task4_arm_configs(args.rotated_material_map)

    from AthenaCommon.Configurable import Configurable
    from AthenaPoolCnvSvc.PoolReadConfig import PoolReadCfg
    from CalypsoConfiguration.AllConfigFlags import initConfigFlags
    from CalypsoConfiguration.MainServicesConfig import MainServicesCfg
    from FaserGeoModel.FaserGeoModelConfig import FaserGeometryCfg
    from TrackerPrepRawDataFormation.TrackerPrepRawDataFormationConfig import (
        FaserSCT_ClusterizationCfg,
    )
    from TrackerSegmentFit.GhostBustersConfig import GhostBustersCfg
    from TrackerSegmentFit.TrackerSegmentFitConfig import SegmentFitAlgCfg
    from TrackerSpacePointFormation.TrackerSpacePointFormationConfig import (
        TrackerSpacePointFinderCfg,
    )
    import AthenaPython.PyAthena as PyAthena

    Configurable.configurableRun3Behavior = True
    flags = initConfigFlags()
    flags.Input.isMC = True
    flags.IOVDb.DatabaseInstance = "OFLP200"
    flags.Input.ProjectName = "mc24"
    flags.GeoModel.FaserVersion = "FASERNU-04"
    flags.IOVDb.GlobalTag = "OFLCOND-FASER-05"
    flags.Concurrency.NumThreads = 0
    flags.Concurrency.NumConcurrentEvents = 1
    flags.Output.doWriteESD = False
    apply_geometry_rotation_flag(flags, True)
    flags.TrackingGeometry.MaterialSource = args.rotated_material_map
    flags.Input.Files = [str(Path(args.input).resolve())]
    flags.lock()

    acc = MainServicesCfg(flags)
    acc.merge(PoolReadCfg(flags))
    acc.merge(FaserGeometryCfg(flags))
    acc.merge(
        FaserSCT_ClusterizationCfg(
            flags,
            DataObjectName="SCT_RDOs",
            checkBadChannels=True,
        )
    )
    acc.merge(TrackerSpacePointFinderCfg(flags))
    acc.merge(
        SegmentFitAlgCfg(
            flags,
            ReducedChi2Cut=25.0,
            SharedHitFraction=0.61,
            MinClustersPerFit=5,
            TanThetaXZCut=0.083,
        )
    )
    acc.merge(GhostBustersCfg(flags))

    # Extract TruthEvent discrete continuation vertices (p_disc_st1) during reco pass!
    disc_records: list[dict[str, Any]] = []
    disc_out_path = out_dir / "truth_disc.json"

    class TruthDiscExtractAlg(PyAthena.Alg):
        def __init__(self, name="TruthDiscExtractAlg"):
            super().__init__(name=name)
            self._idx = 0

        def execute(self):
            ev = self.evtStore["TruthEvent"]
            rec: dict[str, Any] = {
                "source_entry": self._idx,
                "p_prod_GeV": None,
                "p_disc_st1_GeV": None,
                "z_disc_st1_mm": None,
                "p_disc_min_GeV": None,
                "n_disc_vtx_up": 0,
            }
            if ev and len(ev) > 0:
                ge = ev[0]
                primary_pdg = None
                p_prod = None
                last_z = -1e9
                p_disc_st1 = None
                p_min = 1e9
                n_up = 0
                for p in ge.particles():
                    if abs(int(p.pdg_id())) != 13:
                        continue
                    # HepMC3 GenParticle: use barcode attribute if present, else particle id
                    bc = -1
                    if hasattr(p, "barcode"):
                        bc = int(p.barcode())
                    elif hasattr(p, "attribute_as_string"):
                        s_bc = str(p.attribute_as_string("barcode"))
                        bc = int(s_bc) if s_bc.isdigit() else int(p.id())
                    elif hasattr(p, "id"):
                        bc = int(p.id())
                    canon = (bc % 1000000) if bc > 0 else 0
                    if primary_pdg is None:
                        primary_pdg = int(p.pdg_id())
                        primary_canon = canon
                    else:
                        if int(p.pdg_id()) != primary_pdg:
                            continue
                        if primary_canon > 0 and canon > 0 and canon != primary_canon:
                            continue
                    mom = p.momentum()
                    pmag = math.sqrt(mom.px() ** 2 + mom.py() ** 2 + mom.pz() ** 2) * 1e-3
                    pv = p.production_vertex()
                    zv = float(pv.position().z()) if pv else -3990.0
                    if p_prod is None:
                        p_prod = pmag
                    if pmag < p_min:
                        p_min = pmag
                    if zv < 15.0:
                        if zv > -3989.0:
                            n_up += 1
                        if zv >= last_z:
                            last_z = zv
                            p_disc_st1 = pmag
                rec["p_prod_GeV"] = p_prod
                rec["p_disc_st1_GeV"] = p_disc_st1
                rec["z_disc_st1_mm"] = last_z if last_z > -1e8 else None
                rec["p_disc_min_GeV"] = p_min if p_min < 1e8 else None
                rec["n_disc_vtx_up"] = n_up
            disc_records.append(rec)
            self._idx += 1
            return PyAthena.StatusCode.Success

        def finalize(self):
            disc_out_path.write_text(json.dumps(disc_records) + "\n")
            return PyAthena.StatusCode.Success

    acc.addEventAlgo(TruthDiscExtractAlg())

    for arm_cfg in arm_configs:
        arm_paths = build_arm_output_paths(
            out_dir,
            arm_cfg["arm_id"],
            write_summary=True,
            write_states=True,
            write_seeds=True,
        )
        _configure_isolated_ckf_arm(
            acc,
            flags,
            arm_cfg=arm_cfg,
            arm_paths=arm_paths,
            masked_layers=[0, 1, 2, 3, 4, 5],
            backward=False,
            write_measurements=False,
            single_arm_mode=False,
            filestem="s11b4",
        )

    acc.getService("MessageSvc").defaultLimit = 20
    sc = acc.run(maxEvents=int(args.events))
    if args.meta_json:
        Path(args.meta_json).write_text(
            json.dumps(
                {
                    "stage": "reconstruct",
                    "success": bool(sc.isSuccess()),
                    "wall_seconds": round(time.monotonic() - t0, 3),
                    "arms": [a["arm_id"] for a in arm_configs],
                    "loaded_libs": collect_loaded_libs(),
                },
                indent=2,
            )
            + "\n"
        )
    return int(sc.isFailure())


def _safe_int(val: Any, default: int = 0) -> int:
    try:
        fv = float(val)
        return int(fv) if math.isfinite(fv) else default
    except Exception:
        return default


def _safe_float(val: Any, default: float = float("nan")) -> float:
    try:
        fv = float(val)
        return fv if math.isfinite(fv) else default
    except Exception:
        return default


def _read_arm_compact(
    reco_dir: Path, arm_id: str, seed_b_tesla: float
) -> dict[int, dict[str, Any]]:
    """Extract compact per-event seed, track, and 9-layer smoothed p from ROOT files.

    Strictly disables buggy RootSeedWriteTool t_p / t_pT branches!
    """
    import ROOT

    out: dict[int, dict[str, Any]] = {}

    # 1. Seeds (disable buggy t_p / t_pT!)
    seeds_path = reco_dir / f"{arm_id}_seeds.root"
    if seeds_path.is_file():
        f = ROOT.TFile.Open(str(seeds_path), "READ")
        tree = (f.Get("tree") or f.Get("seeds")) if f else None
        if tree:
            if tree.GetBranch("t_p"):
                tree.SetBranchStatus("t_p", 0)
            if tree.GetBranch("t_pT"):
                tree.SetBranchStatus("t_pT", 0)
            for idx in range(tree.GetEntries()):
                tree.GetEntry(idx)
                n_s = len(tree.track_p)
                best_i = -1
                best_key = None
                for k in range(n_s):
                    maj = _safe_int(tree.nMajorityHits[k], 0) if k < len(tree.nMajorityHits) else 0
                    rat = _safe_float(tree.t_truthHitRatio[k], 0.0) if k < len(tree.t_truthHitRatio) else 0.0
                    key = (maj, rat if math.isfinite(rat) else 0.0, -k)
                    if best_key is None or key > best_key:
                        best_key = key
                        best_i = k
                d = out.setdefault(idx, {})
                d["n_seeds"] = n_s
                if best_i >= 0:
                    p_seed = _safe_float(tree.track_p[best_i])
                    q_seed = _safe_int(tree.track_charge[best_i], 0)
                    qop_seed = _safe_float(tree.track_QoverP[best_i])
                    phi_a = _safe_float(tree.track_phi[best_i])
                    th_a = _safe_float(tree.track_theta[best_i])
                    # Rotated ACTS frame -> Physical FASER slopes:
                    # (dx_A, dy_A, dz_A) = (sin(th)cos(phi), sin(th)sin(phi), cos(th)) = (dz_F, dy_F, -dx_F)
                    dx_a = math.sin(th_a) * math.cos(phi_a) if (math.isfinite(th_a) and math.isfinite(phi_a)) else float("nan")
                    dy_a = math.sin(th_a) * math.sin(phi_a) if (math.isfinite(th_a) and math.isfinite(phi_a)) else float("nan")
                    dz_a = math.cos(th_a) if math.isfinite(th_a) else float("nan")
                    tx_f = (-dz_a / dx_a) if (math.isfinite(dx_a) and abs(dx_a) > 1e-12) else float("nan")
                    ty_f = (dy_a / dx_a) if (math.isfinite(dx_a) and abs(dx_a) > 1e-12) else float("nan")
                    t_qop = _safe_float(tree.t_QoverP[best_i]) if best_i < len(tree.t_QoverP) else float("nan")
                    r_taubin_mm = (
                        abs(p_seed) / (0.3e-3 * seed_b_tesla)
                        if (math.isfinite(p_seed) and p_seed < 1e6 and seed_b_tesla > 0)
                        else float("nan")
                    )
                    d["seed"] = {
                        "p_seed_GeV": p_seed,
                        "q_seed": q_seed,
                        "qop_seed": qop_seed,
                        "r_taubin_mm": r_taubin_mm,
                        "tx_F": tx_f,
                        "ty_F": ty_f,
                        "purity": _safe_float(tree.t_truthHitRatio[best_i], 0.0) if best_i < len(tree.t_truthHitRatio) else 0.0,
                        "n_maj_hits": _safe_int(tree.nMajorityHits[best_i], 0) if best_i < len(tree.nMajorityHits) else 0,
                        "t_p_from_qop_GeV": (1.0 / abs(t_qop)) if (math.isfinite(t_qop) and abs(t_qop) > 1e-12) else None,
                    }
        if f:
            f.Close()

    # 2. Summary tracks
    sum_path = reco_dir / f"{arm_id}_summary.root"
    if sum_path.is_file():
        f = ROOT.TFile.Open(str(sum_path), "READ")
        tree = (f.Get("tree") or f.Get("tracksummary")) if f else None
        if tree:
            for idx in range(tree.GetEntries()):
                tree.GetEntry(idx)
                n_tr = len(tree.hasFittedParams)
                best_i = -1
                best_key = None
                for k in range(n_tr):
                    if not bool(tree.hasFittedParams[k]):
                        continue
                    nmeas = _safe_int(tree.nMeasurements[k], 0)
                    ndf = _safe_int(tree.NDF[k], 0)
                    chi2 = _safe_float(tree.chi2Sum[k], 999.0)
                    rmax = _safe_float(tree.rMax_hit[k], 999.0)
                    nmaj = _safe_int(tree.nMajorityHits[k], 0)
                    pur = (nmaj / nmeas) if nmeas > 0 else 0.0
                    c2n = (chi2 / ndf) if (ndf > 0 and math.isfinite(chi2)) else 999.0
                    is_g95 = (nmeas >= 12 and ndf >= 1 and c2n < 25.0 and math.isfinite(rmax) and rmax < 95.0)
                    key = (1 if is_g95 else 0, nmaj, pur, -c2n, -k)
                    if best_key is None or key > best_key:
                        best_key = key
                        best_i = k
                d = out.setdefault(idx, {})
                d["n_tracks"] = n_tr
                if best_i >= 0:
                    nmeas = _safe_int(tree.nMeasurements[best_i], 0)
                    ndf = _safe_int(tree.NDF[best_i], 0)
                    chi2 = _safe_float(tree.chi2Sum[best_i], 999.0)
                    rmax = _safe_float(tree.rMax_hit[best_i], 999.0)
                    nmaj = _safe_int(tree.nMajorityHits[best_i], 0)
                    c2n = (chi2 / ndf) if (ndf > 0 and math.isfinite(chi2)) else 999.0
                    qop = _safe_float(tree.eQOP_fit[best_i])
                    err_qop = _safe_float(tree.err_eQOP_fit[best_i])
                    p_reco = (1.0 / abs(qop)) if (math.isfinite(qop) and abs(qop) > 1e-12) else float("nan")
                    q_reco = (1 if qop > 0 else -1) if math.isfinite(qop) else 0
                    phi_a = _safe_float(tree.ePHI_fit[best_i])
                    th_a = _safe_float(tree.eTHETA_fit[best_i])
                    dx_a = math.sin(th_a) * math.cos(phi_a) if (math.isfinite(th_a) and math.isfinite(phi_a)) else float("nan")
                    dy_a = math.sin(th_a) * math.sin(phi_a) if (math.isfinite(th_a) and math.isfinite(phi_a)) else float("nan")
                    dz_a = math.cos(th_a) if math.isfinite(th_a) else float("nan")
                    tx_f = (-dz_a / dx_a) if (math.isfinite(dx_a) and abs(dx_a) > 1e-12) else float("nan")
                    ty_f = (dy_a / dx_a) if (math.isfinite(dx_a) and abs(dx_a) > 1e-12) else float("nan")
                    d["track"] = {
                        "track_nr": best_i,
                        "is_good95": bool(nmeas >= 12 and ndf >= 1 and c2n < 25.0 and math.isfinite(rmax) and rmax < 95.0),
                        "n_meas": nmeas,
                        "ndf": ndf,
                        "chi2_ndof": c2n,
                        "rmax_hit_mm": rmax,
                        "n_maj_hits": nmaj,
                        "purity": (nmaj / nmeas) if nmeas > 0 else 0.0,
                        "q_reco": q_reco,
                        "qop_fit": qop,
                        "err_qop_fit": err_qop,
                        "p_reco_GeV": p_reco,
                        "t_p_writer_GeV": _safe_float(tree.t_p[best_i]),
                        "loc0_fit": _safe_float(tree.eLOC0_fit[best_i]),
                        "loc1_fit": _safe_float(tree.eLOC1_fit[best_i]),
                        "tx_F_fit": tx_f,
                        "ty_F_fit": ty_f,
                    }
        if f:
            f.Close()

    # 3. States: per-station smoothed p (S1, S2, S3 medians across layers) for best track
    states_path = reco_dir / f"{arm_id}_states.root"
    if states_path.is_file():
        f = ROOT.TFile.Open(str(states_path), "READ")
        tree = (f.Get("tree") or f.Get("trackstates")) if f else None
        if tree:
            # Map (event_entry_idx, track_nr) -> per-layer smoothed p
            ev_track_map: dict[int, int] = {}
            for ev_i, rec in out.items():
                if "track" in rec:
                    ev_track_map[ev_i] = rec["track"]["track_nr"]
            # trackstates has 1 entry per trajectory (event_nr may be 1-based or 0-based)
            # Match by sequential event_nr grouping (single-muon events have 0..few tracks)
            ev_seq = -1
            prev_evnr = None
            for ient in range(tree.GetEntries()):
                tree.GetEntry(ient)
                evnr = int(tree.event_nr)
                if prev_evnr is None or evnr != prev_evnr:
                    ev_seq += 1
                    prev_evnr = evnr
                # Find matching source_entry (event_nr is 1-based in McEventSelector: event_nr - 1)
                src_e = evnr - 1 if (evnr - 1) in out else ev_seq
                target_tnr = ev_track_map.get(src_e, -1)
                if target_tnr < 0 or int(tree.track_nr) != target_tnr:
                    continue
                layer_p: dict[str, list[float]] = {}
                n_st = len(tree.volume_id)
                for s in range(n_st):
                    if not bool(tree.smoothed[s]):
                        continue
                    vol = int(tree.volume_id[s])
                    lay = int(tree.layer_id[s])
                    qop_s = float(tree.eQOP_smt[s])
                    if abs(qop_s) < 1e-12:
                        continue
                    st_name = {25: "S1", 27: "S2", 29: "S3"}.get(vol)
                    if st_name is None:
                        continue
                    lay_idx = {2: 0, 4: 1, 6: 2}.get(lay)
                    if lay_idx is None:
                        continue
                    layer_p.setdefault(f"{st_name}L{lay_idx}", []).append(1.0 / abs(qop_s))
                out[src_e]["layer_p_smt_GeV"] = {
                    k: round(sum(v) / len(v), 5) for k, v in sorted(layer_p.items())
                }
        if f:
            f.Close()

    return out


def cmd_reduce(args: argparse.Namespace) -> int:
    t_start = time.monotonic()
    reco_dir = Path(args.reco_dir).resolve()
    out_dir = Path(args.output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Load plane_truth.csv
    planes_by_evt: dict[int, dict[str, Any]] = {}
    if Path(args.plane_truth_csv).is_file():
        with open(args.plane_truth_csv, newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                if not row.get("source_entry") or not row.get("p_MeV"):
                    continue
                se = int(row["source_entry"])
                pidx = int(row["plane_idx"])
                rec = planes_by_evt.setdefault(se, {"planes": {}})
                entry = {
                    "x_mm": round(float(row["x_mm"]), 4),
                    "y_mm": round(float(row["y_mm"]), 4),
                    "z_mm": round(float(row["z_mm"]), 4),
                    "px_GeV": round(float(row["px_MeV"]) * 1e-3, 6),
                    "py_GeV": round(float(row["py_MeV"]) * 1e-3, 6),
                    "pz_GeV": round(float(row["pz_MeV"]) * 1e-3, 6),
                    "p_GeV": round(float(row["p_MeV"]) * 1e-3, 6),
                }
                if pidx == -1:
                    rec["prod"] = entry
                    rec["pdg"] = int(row["pdg"])
                    rec["barcode"] = int(row["barcode"])
                elif 0 <= pidx < len(PLANE_NAMES):
                    rec["planes"][PLANE_NAMES[pidx]] = entry

    # 2. Load sensor_truth.csv (primary track parent==0 summarized per station 0..3)
    sensor_by_evt: dict[int, dict[int, list[float]]] = {}
    if Path(args.sensor_truth_csv).is_file():
        with open(args.sensor_truth_csv, newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                if not row.get("parent") or not row.get("source_entry") or not row.get("pz_MeV"):
                    continue
                if int(row["parent"]) != 0:
                    continue
                se = int(row["source_entry"])
                st = int(row["station"])
                pmag = math.sqrt(
                    float(row["px_MeV"]) ** 2 + float(row["py_MeV"]) ** 2 + float(row["pz_MeV"]) ** 2
                ) * 1e-3
                sensor_by_evt.setdefault(se, {}).setdefault(st, []).append(pmag)

    # 3. Load truth_disc.json
    disc_by_evt: dict[int, dict[str, Any]] = {}
    disc_path = reco_dir / "truth_disc.json"
    if disc_path.is_file():
        for rec in json.loads(disc_path.read_text()):
            disc_by_evt[int(rec["source_entry"])] = rec

    # 4. Load R0_rot_only, R7_all_stage09, R7_eloss_off
    arm_b = {"R0_rot_only": 0.55, "R7_all_stage09": 0.473662, "R7_eloss_off": 0.473662}
    arm_data = {aid: _read_arm_compact(reco_dir, aid, b) for aid, b in arm_b.items()}

    # 5. Merge per-event compact records
    n_events = int(args.events)
    events_out: list[dict[str, Any]] = []
    for se in range(n_events):
        pinfo = planes_by_evt.get(se, {})
        prod = pinfo.get("prod", {})
        planes = pinfo.get("planes", {})
        s_map = sensor_by_evt.get(se, {})
        sensor_summary = {
            f"S{st}": {
                "n_hits": len(vals),
                "p_first_GeV": round(vals[0], 6),
                "p_mean_GeV": round(sum(vals) / len(vals), 6),
                "p_last_GeV": round(vals[-1], 6),
            }
            for st, vals in sorted(s_map.items())
        }
        ev_rec = {
            "shard_id": args.shard_id,
            "source_entry": se,
            "beam_p_GeV": float(args.p_gev),
            "pdg": int(args.pdg),
            "charge_true": 1 if int(args.pdg) == -13 else -1,
            "prod": prod,
            "planes": planes,
            "sensor_truth": sensor_summary,
            "truth_disc": disc_by_evt.get(se, {}),
            "arms": {aid: arm_data[aid].get(se, {}) for aid in arm_b},
        }
        events_out.append(ev_rec)

    compact_path = out_dir / "events_compact.json.gz"
    with gzip.open(compact_path, "wt", encoding="utf-8") as gz:
        json.dump(
            {
                "shard_id": args.shard_id,
                "beam_p_GeV": float(args.p_gev),
                "pdg": int(args.pdg),
                "seed": int(args.seed),
                "n_events": n_events,
                "events": events_out,
            },
            gz,
        )

    # Quick shard summary metrics for immediate health verification
    s1_losses = []
    r7_vs_s1 = []
    r7_vs_prod = []
    r7_noeloss_diff = []
    n_reach_s1 = 0
    n_g95_r0 = 0
    n_g95_r7 = 0
    n_g95_r7no = 0
    for ev in events_out:
        p0 = ev["prod"].get("p_GeV", float(args.p_gev))
        ps1 = ev["planes"].get("z_p47_4_s1", {}).get("p_GeV")
        if ps1 is not None:
            n_reach_s1 += 1
            s1_losses.append(p0 - ps1)
        t0 = ev["arms"]["R0_rot_only"].get("track")
        t7 = ev["arms"]["R7_all_stage09"].get("track")
        t7n = ev["arms"]["R7_eloss_off"].get("track")
        if t0 and t0.get("is_good95"):
            n_g95_r0 += 1
        if t7 and t7.get("is_good95"):
            n_g95_r7 += 1
            if ps1 is not None and ps1 > 0:
                r7_vs_s1.append((t7["p_reco_GeV"] - ps1) / ps1)
            r7_vs_prod.append((t7["p_reco_GeV"] - p0) / p0)
        if t7n and t7n.get("is_good95"):
            n_g95_r7no += 1
            if t7 and t7.get("is_good95"):
                r7_noeloss_diff.append(t7["p_reco_GeV"] - t7n["p_reco_GeV"])

    summary = {
        "status": "ok",
        "shard_id": args.shard_id,
        "beam_p_GeV": float(args.p_gev),
        "pdg": int(args.pdg),
        "seed": int(args.seed),
        "n_events": n_events,
        "n_reach_S1": n_reach_s1,
        "n_good95_R0": n_g95_r0,
        "n_good95_R7": n_g95_r7,
        "n_good95_R7_eloss_off": n_g95_r7no,
        "median_dE_upstream_S1_GeV": round(statistics.median(s1_losses), 5) if s1_losses else None,
        "median_R7_res_vs_p_prod": round(statistics.median(r7_vs_prod), 5) if r7_vs_prod else None,
        "median_R7_res_vs_p_G4_S1": round(statistics.median(r7_vs_s1), 5) if r7_vs_s1 else None,
        "median_R7_minus_R7_eloss_off_GeV": round(statistics.median(r7_noeloss_diff), 6) if r7_noeloss_diff else None,
        "compact_file": str(compact_path),
        "compact_bytes": compact_path.stat().st_size,
        "reduce_wall_seconds": round(time.monotonic() - t_start, 3),
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2), flush=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 11 Task 4 S11-B4 local-truth muon gun runner")
    sub = parser.add_subparsers(dest="mode", required=True)

    p_sim = sub.add_parser("simulate")
    p_sim.add_argument("--pdg", type=int, required=True)
    p_sim.add_argument("--p-gev", type=float, required=True)
    p_sim.add_argument("--events", type=int, default=250)
    p_sim.add_argument("--seed", type=int, required=True)
    p_sim.add_argument("--run-number", type=int, default=1104001)
    p_sim.add_argument("--gun-z-mm", type=float, default=-3990.0)
    p_sim.add_argument("--radius-mm", type=float, default=100.0)
    p_sim.add_argument("--theta-half-rad", type=float, default=0.0015)
    p_sim.add_argument("--output", required=True)
    p_sim.add_argument("--plane-truth-csv", default="")
    p_sim.add_argument("--sensor-truth-csv", default="")
    p_sim.add_argument("--no-truth-logs", action="store_true")
    p_sim.add_argument("--meta-json", default="")

    p_dig = sub.add_parser("digitize")
    p_dig.add_argument("--input", required=True)
    p_dig.add_argument("--output", required=True)
    p_dig.add_argument("--events", type=int, default=250)
    p_dig.add_argument("--meta-json", default="")

    p_rec = sub.add_parser("reconstruct")
    p_rec.add_argument("--input", required=True)
    p_rec.add_argument("--output-dir", required=True)
    p_rec.add_argument("--events", type=int, default=250)
    p_rec.add_argument("--rotated-material-map", default=DEFAULT_ROTATED_MATERIAL_MAP)
    p_rec.add_argument("--meta-json", default="")

    p_red = sub.add_parser("reduce")
    p_red.add_argument("--shard-id", required=True)
    p_red.add_argument("--pdg", type=int, required=True)
    p_red.add_argument("--p-gev", type=float, required=True)
    p_red.add_argument("--seed", type=int, required=True)
    p_red.add_argument("--events", type=int, default=250)
    p_red.add_argument("--plane-truth-csv", required=True)
    p_red.add_argument("--sensor-truth-csv", required=True)
    p_red.add_argument("--reco-dir", required=True)
    p_red.add_argument("--output-dir", required=True)

    args = parser.parse_args()
    if args.mode == "simulate":
        return cmd_simulate(args)
    if args.mode == "digitize":
        return cmd_digitize(args)
    if args.mode == "reconstruct":
        return cmd_reconstruct(args)
    return cmd_reduce(args)


if __name__ == "__main__":
    raise SystemExit(main())
