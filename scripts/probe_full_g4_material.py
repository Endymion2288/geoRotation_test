#!/usr/bin/env python3
"""1-event live initialized FASERNU-04 Calypso G4Navigator ray-trace.

Triggers the env-gated native C++ G4Navigator ray-tracer inside the live
FASERNU-04 (OFLCOND-FASER-05) Geant4 world (diag_task4_g4 overlay built off
mr/integration e74961b0caf0), tracing 25 (x_F, y_F) rays covering r <= 100 mm
across z_F = -3990.0 .. +2650.0 mm over strictly contiguous, non-overlapping
intervals I0..I9 (zero double-counting), and attaches provenance + aperture
statistics to the output JSON.
"""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import time


def main() -> int:
    parser = argparse.ArgumentParser(description="Live FASERNU-04 G4Navigator material ray-trace")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(
            "/eos/home-x/xcheng/FASER/geoRotation_test_results/stage11_physics_tasks/"
            "task04_muon_eloss/g4_material_raytrace.json"
        ),
        help="Output JSON path",
    )
    args = parser.parse_args()
    output_path = args.output.resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()

    raw_tmp = output_path.with_suffix(".raw.json")
    os.environ["FASER_G4_MATERIAL_PROBE_OUT"] = str(raw_tmp)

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
    detectors = [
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
    setupDetectorsFromList(flags, detectors, toggle_geometry=True)
    flags.Exec.MaxEvents = 1

    flags.Common.ProductionStep = ProductionStep.Simulation
    flags.Input.RunNumbers = [1000001]
    flags.Input.LumiBlockNumbers = [1]
    flags.Input.OverrideRunNumber = True
    flags.Input.MCCampaign = Campaign.Unknown
    flags.Input.TypedCollections = []
    flags.Input.MetadataItems = []
    flags.Beam.Type = BeamType.Collisions
    flags.Sim.PhysicsList = "FTFP_BERT"
    flags.Sim.ReleaseGeoModel = False
    flags.Sim.IncludeParentsInG4Event = True

    mass = 105.6583755
    energy = math.hypot(100.0 * 1000.0, mass)
    flags.addFlag(
        "Sim.Gun",
        dict(
            Generator="SingleParticle",
            pid=-13,
            energy=energy,
            mass=mass,
            x=0.0,
            y=0.0,
            z=-3990.0,
            theta=0.0,
            phi=0.0,
            t=0.0,
            axialTiming=False,
            randomSeed=110401,
        ),
    )
    flags.addFlag("Input.InitialTimeStamp", 0)
    flags.lock()

    acc = MainServicesCfg(flags)
    from FaserParticleGun.FaserParticleGunConfig import FaserParticleGunCfg
    from McEventSelector.McEventSelectorConfig import McEventSelectorCfg
    from xAODEventInfoCnv.xAODEventInfoCnvConfig import EventInfoCnvAlgCfg
    from G4FaserAlg.G4FaserAlgConfig import G4FaserAlgBasicCfg

    acc.merge(FaserParticleGunCfg(flags), sequenceName="AthBeginSeq")
    acc.merge(McEventSelectorCfg(flags))
    acc.merge(EventInfoCnvAlgCfg(flags, disableBeamSpot=True))
    acc.merge(G4FaserAlgBasicCfg(flags))
    acc.getService("MessageSvc").defaultLimit = 20

    with tempfile.TemporaryDirectory(prefix="g4_probe_run_") as tmpdir:
        old_cwd = os.getcwd()
        os.chdir(tmpdir)
        try:
            sc = acc.run(maxEvents=1)
        finally:
            os.chdir(old_cwd)

    if sc.isFailure() or not raw_tmp.is_file():
        print(f"ERROR: G4 material probe failed (sc={sc}, raw_exists={raw_tmp.is_file()})", file=sys.stderr)
        return 1

    data = json.loads(raw_tmp.read_text())
    raw_tmp.unlink(missing_ok=True)

    mappings = Path("/proc/self/maps").read_text(errors="replace").splitlines()
    loaded_libs = sorted(
        {
            line.split()[-1]
            for line in mappings
            if ".so" in line and ("diag_task4_g4" in line or "mr_integration" in line or "FaserGeant4" in line)
        }
    )
    data["provenance"] = {
        "script": str(Path(__file__).resolve()),
        "detectors": detectors,
        "wall_seconds": round(time.monotonic() - t0, 3),
        "loaded_key_libs": loaded_libs,
    }

    iv_ids = [d["id"] for d in data["intervals_definition"]]
    iv_summary = {}
    for iv_id in iv_ids:
        masses = [r["intervals"][iv_id]["mass_g_cm2"] for r in data["rays"]]
        x0s = [r["intervals"][iv_id]["X0"] for r in data["rays"]]
        iv_summary[iv_id] = {
            "axis_mass_g_cm2": masses[0],
            "mean_mass_g_cm2": sum(masses) / len(masses),
            "min_mass_g_cm2": min(masses),
            "max_mass_g_cm2": max(masses),
            "axis_X0": x0s[0],
            "mean_X0": sum(x0s) / len(x0s),
            "min_X0": min(x0s),
            "max_X0": max(x0s),
        }
    up_masses = [r["upstream_S1_mass_g_cm2"] for r in data["rays"]]
    up_x0s = [r["upstream_S1_X0"] for r in data["rays"]]
    s13_masses = [r["S1_to_S3_mass_g_cm2"] for r in data["rays"]]
    s13_x0s = [r["S1_to_S3_X0"] for r in data["rays"]]
    data["aperture_summary"] = {
        "n_rays": len(data["rays"]),
        "max_r_mm": max(r["r_F_mm"] for r in data["rays"]),
        "upstream_S1_mass_g_cm2": {
            "axis": up_masses[0],
            "mean": sum(up_masses) / len(up_masses),
            "min": min(up_masses),
            "max": max(up_masses),
        },
        "upstream_S1_X0": {
            "axis": up_x0s[0],
            "mean": sum(up_x0s) / len(up_x0s),
            "min": min(up_x0s),
            "max": max(up_x0s),
        },
        "S1_to_S3_mass_g_cm2": {
            "axis": s13_masses[0],
            "mean": sum(s13_masses) / len(s13_masses),
            "min": min(s13_masses),
            "max": max(s13_masses),
        },
        "S1_to_S3_X0": {
            "axis": s13_x0s[0],
            "mean": sum(s13_x0s) / len(s13_x0s),
            "min": min(s13_x0s),
            "max": max(s13_x0s),
        },
        "by_interval": iv_summary,
    }
    output_path.write_text(json.dumps(data, indent=2) + "\n")
    print(
        f"[probe_full_g4_material] Wrote {output_path} | "
        f"axis upstream S1 = {up_masses[0]:.2f} g/cm2 ({up_x0s[0]:.2f} X0), "
        f"mean(25 rays) = {sum(up_masses)/len(up_masses):.2f} g/cm2 "
        f"[{min(up_masses):.2f}, {max(up_masses):.2f}], "
        f"S1-S3 axis = {s13_masses[0]:.3f} g/cm2 ({s13_x0s[0]:.4f} X0)",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
