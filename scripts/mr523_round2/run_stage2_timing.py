#!/usr/bin/env python3
"""Stage 2 Same-Worker Matched Timing Orchestrator.

Runs inside a single EL9 HTCondor worker (`request_cpus=1`) on ONE staged RDO file
(`100047`, 100 events) across ALL 5 arms:
  - master            : dbe925de exact default CLI
  - cand_unrot_legacy : 92edaf0d exact default CLI (ZERO overrides!)
  - cand_rot_legacy   : 92edaf0d --geometryRotation
  - cand_unrot_tuned  : 92edaf0d --trackingPreset tuned
  - cand_rot_tuned    : 92edaf0d --geometryRotation --trackingPreset tuned

Protocol:
  1) 1 cold warmup round (round 0) + 5 warm interleaved rounds (rounds 1..5),
     rotating arm execution order cyclically per round to cancel thermal/host drift.
     Every run executes the exact `faser_reco.py` CLI wrapped ONLY in `/usr/bin/time -v`
     (after Athena setup completes in the subshell, so setup time never contaminates
     Athena timing or RSS), with zero-overhead line timestamping in Python to measure:
       - startup_wall_s   : launch -> Application Manager Started successfully
       - event_loop_wall_s: Started -> Stopped
       - finalize_wall_s  : Stopped -> process exit
       - total_wall_s, user_s, sys_s, cpu_s, cpu_ms_per_evt, max_rss_kb
  2) 1 dedicated per-event profiling pass per arm (`run_stage2_perevent_athena.py` with
     `EventPrintoutInterval=1` and `ChronoStatSvc` enabled) on the exact same CPU & RDO
     to measure per-event wall tails (`p50`, `p95`, `p99`, `max` [ms/evt]) and per-alg
     `ChronoStatSvc` CPU times for `CKF2`, `CKF_Back`, `CKF_woIFT`, `CKF_Back_woIFT`.

Writes compact `timing_matched.json` to `--out-dir`.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import socket
import subprocess
import sys
import time
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from config import (  # noqa: E402
    ALL_FIVE_ARMS,
    ARM_SPECS,
    FINAL_SHA,
    MASTER_SHA,
    atomic_write_json,
    parse_reco_log,
    parse_time_v,
)

_RE_EVT_START = re.compile(r"===>+>\s*start processing event #(\d+)")
_RE_EVT_DONE = re.compile(r"===>+>\s*done processing event #(\d+)")
_RE_CHRONO_EXEC = re.compile(
    r"^\s*(?P<alg>CKF2|CKF_Back|CKF_woIFT|CKF_Back_woIFT|Tracker::SegmentFitAlg|GhostBusters):Execute"
    r"\s+INFO\s+Time\s*(?P<kind>User|System|Elapsed)\s*:\s*"
    r"Tot=\s*(?P<tot>[0-9.eE+-]+)\s*\[(?P<tu>us|ms|s)\]\s*"
    r"Ave/Min/Max=\s*(?P<ave>[0-9.eE+-]+)\(\+-\s*(?P<err>[0-9.eE+-]+)\)/\s*"
    r"(?P<min>[0-9.eE+-]+)/\s*(?P<max>[0-9.eE+-]+)\s*\[(?P<au>us|ms|s)\]\s*#=\s*(?P<n>\d+)"
)


def _to_ms(val: float, unit: str) -> float:
    if unit == "us":
        return val * 1.0e-3
    if unit == "s":
        return val * 1.0e3
    return val


def _host_info() -> dict[str, Any]:
    info: dict[str, Any] = {
        "hostname": socket.getfqdn(),
        "platform": platform.platform(),
        "kernel": platform.release(),
        "cpu_model": None,
        "cpu_count_logical": os.cpu_count(),
    }
    try:
        lscpu = subprocess.check_output(["lscpu"], text=True, stderr=subprocess.DEVNULL)
        for line in lscpu.splitlines():
            if line.startswith("Model name:"):
                info["cpu_model"] = line.split(":", 1)[1].strip()
            elif line.startswith("CPU MHz:") or line.startswith("CPU max MHz:"):
                k = line.split(":", 1)[0].strip().lower().replace(" ", "_")
                info[k] = line.split(":", 1)[1].strip()
    except Exception:
        pass
    return info


def _build_env_bash_cmd(
    common_env_sh: Path,
    setup_sh: str,
    run_dir: Path,
    time_file: Path,
    inner_argv: list[str],
) -> list[str]:
    """Build a bash invocation that sources Athena+Calypso FIRST, prints a ready marker,
    and THEN executes `/usr/bin/time -v -o <time_file> <inner_argv...>` so setup time
    is excluded from `/usr/bin/time -v` and startup wall timing."""
    inner_q = " ".join(shlex.quote(a) for a in inner_argv)
    bash_code = (
        f"set -euo pipefail\n"
        f"source {shlex.quote(str(common_env_sh))}\n"
        f"run_in_calypso_env {shlex.quote(setup_sh)} {shlex.quote(str(run_dir))} "
        f"bash -c {shlex.quote(f'echo __STAGE2_LAUNCH_MARKER__; exec /usr/bin/time -v -o {shlex.quote(str(time_file))} {inner_q}')}\n"
    )
    return ["bash", "-c", bash_code]


def _run_timed_process(
    cmd: list[str],
    log_path: Path,
    track_per_event: bool = False,
) -> dict[str, Any]:
    t_proc_start = time.perf_counter()
    t_launch: float | None = None
    t_started: float | None = None
    t_stopped: float | None = None
    faser_reco_reported_s: float | None = None

    cur_ev_id: int | None = None
    cur_ev_t0: float | None = None
    per_event_ms: list[float] = []
    per_event_ids: list[int] = []
    chrono_algs: dict[str, str] = {}

    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("w", encoding="utf-8", errors="replace") as lf:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            errors="replace",
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            now = time.perf_counter()
            lf.write(line)
            if "__STAGE2_LAUNCH_MARKER__" in line:
                t_launch = now
            elif t_started is None and "Application Manager Started successfully" in line:
                t_started = now
            elif "Application Manager Stopped successfully" in line:
                t_stopped = now
            elif "Finish execution in " in line:
                m_f = re.search(r"Finish execution in\s+([0-9.]+)\s+seconds", line)
                if m_f:
                    faser_reco_reported_s = float(m_f.group(1))

            if track_per_event:
                ms = _RE_EVT_START.search(line)
                if ms:
                    cur_ev_id = int(ms.group(1))
                    cur_ev_t0 = now
                else:
                    md = _RE_EVT_DONE.search(line)
                    if md and cur_ev_t0 is not None:
                        ev_done = int(md.group(1))
                        if cur_ev_id is None or ev_done == cur_ev_id:
                            per_event_ms.append((now - cur_ev_t0) * 1000.0)
                            per_event_ids.append(ev_done)
                        cur_ev_id = None
                        cur_ev_t0 = None
                mc = _RE_CHRONO_EXEC.match(line)
                if mc:
                    alg_name = mc.group("alg")
                    kind = mc.group("kind").lower()
                    tu = mc.group("tu")
                    au = mc.group("au")
                    chrono_algs.setdefault(alg_name, {})[kind] = {
                        "tot_ms": round(_to_ms(float(mc.group("tot")), tu), 4),
                        "ave_ms": round(_to_ms(float(mc.group("ave")), au), 4),
                        "min_ms": round(_to_ms(float(mc.group("min")), au), 4),
                        "max_ms": round(_to_ms(float(mc.group("max")), au), 4),
                        "n": int(mc.group("n")),
                    }

        rc = proc.wait()
    t_proc_end = time.perf_counter()

    t0 = t_launch if t_launch is not None else t_proc_start
    startup_s = (t_started - t0) if t_started is not None else None
    event_loop_s = (t_stopped - t_started) if (t_started is not None and t_stopped is not None) else None
    finalize_s = (t_proc_end - t_stopped) if t_stopped is not None else None

    return {
        "exit_code": int(rc),
        "measured_total_wall_s": round(t_proc_end - t0, 4),
        "setup_overhead_s": round((t_launch - t_proc_start), 4) if t_launch is not None else None,
        "startup_wall_s": round(startup_s, 4) if startup_s is not None else None,
        "event_loop_wall_s": round(event_loop_s, 4) if event_loop_s is not None else None,
        "finalize_wall_s": round(finalize_s, 4) if finalize_s is not None else None,
        "faser_reco_reported_s": round(faser_reco_reported_s, 4) if faser_reco_reported_s is not None else None,
        "per_event_wall_ms": [round(x, 3) for x in per_event_ms] if track_per_event else None,
        "per_event_ids": per_event_ids if track_per_event else None,
        "chrono_lines": chrono_algs if track_per_event else None,
    }


def _summarize_floats(vals: list[float]) -> dict[str, Any]:
    if not vals:
        return {"n": 0, "mean": None, "std": None, "median": None, "min": None, "max": None, "p95": None}
    s = sorted(vals)
    n = len(s)
    mean = sum(s) / n
    var = sum((x - mean) ** 2 for x in s) / (n - 1) if n > 1 else 0.0

    def _pct(p: float) -> float:
        if n == 1:
            return s[0]
        idx = (p / 100.0) * (n - 1)
        lo = int(math.floor(idx))
        hi = min(n - 1, lo + 1)
        frac = idx - lo
        return s[lo] * (1.0 - frac) + s[hi] * frac

    return {
        "n": n,
        "mean": round(mean, 4),
        "std": round(math.sqrt(var), 4),
        "median": round(_pct(50.0), 4),
        "min": round(s[0], 4),
        "max": round(s[-1], 4),
        "p95": round(_pct(95.0), 4),
    }


def _summarize_per_event(ms_vals: list[float]) -> dict[str, Any]:
    if not ms_vals:
        return {"n_events": 0, "mean_ms": None, "p50_ms": None, "p95_ms": None, "p99_ms": None, "max_ms": None}
    s = sorted(ms_vals)
    n = len(s)

    def _pct(p: float) -> float:
        if n == 1:
            return s[0]
        idx = (p / 100.0) * (n - 1)
        lo = int(math.floor(idx))
        hi = min(n - 1, lo + 1)
        frac = idx - lo
        return s[lo] * (1.0 - frac) + s[hi] * frac

    return {
        "n_events": n,
        "mean_ms": round(sum(s) / n, 3),
        "p50_ms": round(_pct(50.0), 3),
        "p95_ms": round(_pct(95.0), 3),
        "p99_ms": round(_pct(99.0), 3),
        "max_ms": round(s[-1], 3),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 2 same-worker matched timing benchmark.")
    parser.add_argument("--staged-rdo", required=True)
    parser.add_argument("--master-setup", required=True)
    parser.add_argument("--cand-setup", required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--nevents", type=int, default=100)
    parser.add_argument("--warm-rounds", type=int, default=5)
    args = parser.parse_args()

    common_env_sh = SCRIPT_DIR / "common_env.sh"
    perevent_py = SCRIPT_DIR / "run_stage2_perevent_athena.py"
    args.out_dir.mkdir(parents=True, exist_ok=True)

    host = _host_info()
    t_start_utc = datetime.now(timezone.utc).isoformat()
    print(f"[stage2_timing] Start on {host['hostname']} ({host.get('cpu_model')}) nevents={args.nevents} warm_rounds={args.warm_rounds}")

    def _setup_for(arm: str) -> str:
        return args.master_setup if ARM_SPECS[arm]["build_kind"] == "master" else args.cand_setup

    # 1) Cold warmup (round 0) + warm interleaved rounds (1..warm_rounds)
    round_records: list[dict[str, Any]] = []
    total_rounds = 1 + int(args.warm_rounds)
    for r_idx in range(total_rounds):
        is_cold = r_idx == 0
        # Cyclic Latin-square rotation cancels linear drift across arms
        order = list(ALL_FIVE_ARMS[r_idx % len(ALL_FIVE_ARMS) :]) + list(
            ALL_FIVE_ARMS[: r_idx % len(ALL_FIVE_ARMS)]
        )
        print(f"[stage2_timing] Round {r_idx} ({'cold' if is_cold else 'warm'}): order={order}", flush=True)
        for slot_idx, arm in enumerate(order):
            spec = ARM_SPECS[arm]
            rdir = args.work_dir / f"r{r_idx:02d}_s{slot_idx}_{arm}"
            rdir.mkdir(parents=True, exist_ok=True)
            log_p = rdir / "reco.log"
            time_p = rdir / "reco.time"

            # EXACT faser_reco.py CLI (ZERO overrides on master & cand_unrot_legacy!)
            inner_cmd = [
                "faser_reco.py",
                args.staged_rdo,
                "--isMC",
                "--geom",
                "TI12MC04",
                "--skip",
                "0",
                "--nevents",
                str(args.nevents),
            ] + list(spec["reco_extra_args"])

            bash_cmd = _build_env_bash_cmd(common_env_sh, _setup_for(arm), rdir, time_p, inner_cmd)
            res = _run_timed_process(bash_cmd, log_p, track_per_event=False)
            tv = parse_time_v(time_p)
            log_info = parse_reco_log(log_p)

            if res["exit_code"] != 0:
                shutil.copy2(log_p, args.out_dir / f"failed_r{r_idx:02d}_{arm}.log")
                raise RuntimeError(f"Stage 2 round {r_idx} arm={arm} failed rc={res['exit_code']}")

            cpu_s = tv.get("cpu_s")
            cpu_ms_per_evt = round(1000.0 * cpu_s / args.nevents, 3) if cpu_s is not None else None
            evloop_ms_per_evt = (
                round(1000.0 * res["event_loop_wall_s"] / args.nevents, 3)
                if res["event_loop_wall_s"] is not None
                else None
            )

            rec = {
                "round_index": r_idx,
                "is_cold": is_cold,
                "slot_in_round": slot_idx,
                "arm": arm,
                "cli_extra_args": list(spec["reco_extra_args"]),
                "exit_code": res["exit_code"],
                "time_v": tv,
                "measured_total_wall_s": res["measured_total_wall_s"],
                "startup_wall_s": res["startup_wall_s"],
                "event_loop_wall_s": res["event_loop_wall_s"],
                "finalize_wall_s": res["finalize_wall_s"],
                "faser_reco_reported_s": res["faser_reco_reported_s"],
                "cpu_ms_per_evt": cpu_ms_per_evt,
                "event_loop_ms_per_evt": evloop_ms_per_evt,
                "max_rss_mb": round(tv["max_rss_kb"] / 1024.0, 2) if tv.get("max_rss_kb") else None,
                "n_overlap_errors": log_info["n_overlap_errors"],
                "n_fatal": log_info["n_fatal"],
                "n_effective_cfg_logs": log_info["n_effective_cfg_logs"],
                "ckf_counters": log_info["ckf_counters"],
            }
            round_records.append(rec)
            print(
                f"  [r{r_idx:02d} {arm}] wall={tv.get('wall_s')}s startup={res['startup_wall_s']}s "
                f"evloop={res['event_loop_wall_s']}s cpu={cpu_s}s ({cpu_ms_per_evt} ms/evt) "
                f"rss={rec['max_rss_mb']} MB",
                flush=True,
            )

            # Immediately clean scratch xAOD and logs for this run
            shutil.rmtree(rdir, ignore_errors=True)

    # 2) Dedicated per-event tail & ChronoStatSvc profiling pass (1 pass per arm)
    perevent_profiles: dict[str, Any] = {}
    print("[stage2_timing] Running per-event tail + ChronoStatSvc profiling pass (1x per arm)...", flush=True)
    for arm in ALL_FIVE_ARMS:
        spec = ARM_SPECS[arm]
        pdir = args.work_dir / f"perevent_{arm}"
        pdir.mkdir(parents=True, exist_ok=True)
        log_p = pdir / "perevent.log"
        time_p = pdir / "perevent.time"

        inner_cmd = [
            "python3",
            str(perevent_py),
            "--input-file",
            args.staged_rdo,
            "--skip",
            "0",
            "--nevents",
            str(args.nevents),
            "--arm",
            arm,
            "--tracking-preset",
            spec["tracking_preset"],
            "--out-xaod",
            str(pdir / f"pe_{arm}-xAOD.root"),
        ]
        if spec["geometry_rotation"]:
            inner_cmd.append("--geometry-rotation")

        bash_cmd = _build_env_bash_cmd(common_env_sh, _setup_for(arm), pdir, time_p, inner_cmd)
        res = _run_timed_process(bash_cmd, log_p, track_per_event=True)
        tv = parse_time_v(time_p)
        if res["exit_code"] != 0:
            shutil.copy2(log_p, args.out_dir / f"failed_perevent_{arm}.log")
            raise RuntimeError(f"Stage 2 per-event pass arm={arm} failed rc={res['exit_code']}")

        ms_all = res["per_event_wall_ms"] or []
        # Also summarize excluding event 0 (first-event lazy-init spike)
        ms_steady = ms_all[1:] if len(ms_all) > 1 else ms_all
        perevent_profiles[arm] = {
            "time_v": tv,
            "startup_wall_s": res["startup_wall_s"],
            "event_loop_wall_s": res["event_loop_wall_s"],
            "all_events_stats": _summarize_per_event(ms_all),
            "steady_events_1_to_N_stats": _summarize_per_event(ms_steady),
            "event0_wall_ms": ms_all[0] if ms_all else None,
            "per_event_wall_ms": ms_all,
            "chrono_lines": res["chrono_lines"],
        }
        print(
            f"  [perevent {arm}] n={len(ms_all)} p50={perevent_profiles[arm]['all_events_stats']['p50_ms']}ms "
            f"p95={perevent_profiles[arm]['all_events_stats']['p95_ms']}ms "
            f"p99={perevent_profiles[arm]['all_events_stats']['p99_ms']}ms "
            f"max={perevent_profiles[arm]['all_events_stats']['max_ms']}ms",
            flush=True,
        )
        shutil.rmtree(pdir, ignore_errors=True)

    # 3) Aggregate per-arm warm & cold summary statistics
    by_arm: dict[str, Any] = {}
    for arm in ALL_FIVE_ARMS:
        cold_recs = [r for r in round_records if r["arm"] == arm and r["is_cold"]]
        warm_recs = [r for r in round_records if r["arm"] == arm and not r["is_cold"]]

        def _vals(recs: list[dict[str, Any]], key: str) -> list[float]:
            out = []
            for r in recs:
                v = r.get(key)
                if v is None and key in ("wall_s", "user_s", "sys_s", "cpu_s", "max_rss_kb"):
                    v = r["time_v"].get(key)
                if v is not None:
                    out.append(float(v))
            return out

        by_arm[arm] = {
            "label": ARM_SPECS[arm]["label"],
            "cli_extra_args": list(ARM_SPECS[arm]["reco_extra_args"]),
            "cold": cold_recs[0] if cold_recs else None,
            "n_warm_rounds": len(warm_recs),
            "warm_wall_s": _summarize_floats(_vals(warm_recs, "wall_s")),
            "warm_startup_wall_s": _summarize_floats(_vals(warm_recs, "startup_wall_s")),
            "warm_event_loop_wall_s": _summarize_floats(_vals(warm_recs, "event_loop_wall_s")),
            "warm_event_loop_ms_per_evt": _summarize_floats(_vals(warm_recs, "event_loop_ms_per_evt")),
            "warm_cpu_s": _summarize_floats(_vals(warm_recs, "cpu_s")),
            "warm_user_s": _summarize_floats(_vals(warm_recs, "user_s")),
            "warm_sys_s": _summarize_floats(_vals(warm_recs, "sys_s")),
            "warm_cpu_ms_per_evt": _summarize_floats(_vals(warm_recs, "cpu_ms_per_evt")),
            "warm_max_rss_mb": _summarize_floats(_vals(warm_recs, "max_rss_mb")),
            "perevent_tails": perevent_profiles[arm]["all_events_stats"],
            "perevent_tails_steady": perevent_profiles[arm]["steady_events_1_to_N_stats"],
            "perevent_event0_ms": perevent_profiles[arm]["event0_wall_ms"],
        }

    # Relative ratios vs master (warm medians)
    master_cpu = by_arm["master"]["warm_cpu_ms_per_evt"]["median"]
    master_wall = by_arm["master"]["warm_wall_s"]["median"]
    master_evloop = by_arm["master"]["warm_event_loop_wall_s"]["median"]
    master_rss = by_arm["master"]["warm_max_rss_mb"]["median"]
    ratios_vs_master: dict[str, Any] = {}
    for arm in ALL_FIVE_ARMS:
        ac = by_arm[arm]["warm_cpu_ms_per_evt"]["median"]
        aw = by_arm[arm]["warm_wall_s"]["median"]
        ae = by_arm[arm]["warm_event_loop_wall_s"]["median"]
        ar = by_arm[arm]["warm_max_rss_mb"]["median"]
        ratios_vs_master[arm] = {
            "wall_ratio_vs_master": round(aw / master_wall, 4) if (aw and master_wall) else None,
            "evloop_ratio_vs_master": round(ae / master_evloop, 4) if (ae and master_evloop) else None,
            "cpu_ratio_vs_master": round(ac / master_cpu, 4) if (ac and master_cpu) else None,
            "rss_delta_mb_vs_master": round(ar - master_rss, 2) if (ar and master_rss) else None,
        }

    payload = {
        "schema_version": "mr523_round2_stage2_timing_v1",
        "status": "ok",
        "final_sha": FINAL_SHA,
        "master_sha": MASTER_SHA,
        "timestamp_start_utc": t_start_utc,
        "timestamp_end_utc": datetime.now(timezone.utc).isoformat(),
        "host_info": host,
        "input_rdo_basename": Path(args.staged_rdo).name,
        "nevents": int(args.nevents),
        "n_cold_rounds": 1,
        "n_warm_rounds": int(args.warm_rounds),
        "arms": list(ALL_FIVE_ARMS),
        "by_arm": by_arm,
        "ratios_vs_master": ratios_vs_master,
        "rounds": round_records,
        "perevent_profiles": perevent_profiles,
    }
    out_json = args.out_dir / "timing_matched.json"
    atomic_write_json(out_json, payload)
    print(f"[stage2_timing] OK -> {out_json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
