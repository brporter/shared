#!/usr/bin/env python3
"""Summarize restricted shell-baseline JSONL locally, without an exporter."""

import argparse
from collections import defaultdict
from datetime import datetime
import json
from pathlib import Path
from statistics import median

GIB = 1024 ** 3
MIB = 1024 ** 2
MAX_SAMPLE_GAP = 180


def time_of(sample):
    return datetime.fromisoformat(sample["utc"])


def group_services(samples):
    history = defaultdict(list)
    for sample in samples:
        for usage in sample["services"]:
            history[usage["project"], usage["service"]].append((sample, usage))
    return history


def deltas(history):
    for (older, prior), (newer, current) in zip(history, history[1:]):
        seconds = (time_of(newer) - time_of(older)).total_seconds()
        if not 0 < seconds <= MAX_SAMPLE_GAP:
            continue
        before_uptime = older.get("host_uptime_seconds", older.get("boot_time_seconds", 0))
        after_uptime = newer.get("host_uptime_seconds", newer.get("boot_time_seconds", 0))
        if (before_uptime >= after_uptime
                or prior["started_ticks"] != current["started_ticks"]):
            continue
        yield seconds, prior, current


def service_summary(history):
    last_sample, latest = history[-1]
    cores = []
    oom = 0
    for elapsed, prior, current in deltas(history):
        cpu = current["cpu"]["usage_usec"] - prior["cpu"]["usage_usec"]
        if cpu < 0:
            continue
        cores.append(cpu / (elapsed * 1_000_000))
        oom += max(0, current["memory_events"].get("oom_kill", 0)
                   - prior["memory_events"].get("oom_kill", 0))
    return {
        "sample_utc": last_sample["utc"],
        "samples": len(history),
        "median_cpu_cores": round(median(cores), 4) if cores else None,
        "peak_charged_mib": round(max(usage["memory_peak"] for _, usage in history) / MIB, 1),
        "last_working_mib": round(max(0, latest["memory_current"] - latest["inactive_file"]) / MIB, 1),
        "observed_oom_kills": oom if cores else None,
        "last_restart_count": latest["restarts"],
    }


def summarize(samples, failed):
    first, last = samples[0], samples[-1]
    days = (time_of(last) - time_of(first)).total_seconds() / 86_400
    free = last["root_available_bytes"]
    consumed = (first["root_available_bytes"] - free) / days if days >= 1 else 0
    runway = round(max(0, free - 5 * GIB) / consumed, 1) if consumed > 0 else None
    return {
        "start_utc": first["utc"],
        "end_utc": last["utc"],
        "valid_snapshots": len(samples),
        "unavailable_snapshots": failed,
        "minimum_available_mib": round(min(row["memory_available_bytes"] for row in samples) / MIB, 1),
        "snapshots_below_768_mib": sum(row["memory_available_bytes"] < 768 * MIB for row in samples),
        "root_free_gib": round(free / GIB, 2),
        "root_free_inodes": last["root_available_inodes"],
        "days_to_5_gib": runway,
        "disk_warning": free < 8 * GIB or (runway is not None and runway < 30),
        "sustained_low_memory": sustained_low_memory(samples),
        "services": {
            f"{project}/{service}": service_summary(history)
            for (project, service), history in group_services(samples).items()
        },
    }


def sustained_low_memory(samples):
    """Require consecutive minute samples spanning at least five minutes."""
    start = last = None
    for sample in samples:
        now = time_of(sample)
        if sample["memory_available_bytes"] >= GIB or (last and (now - last).total_seconds() > 90):
            start = None
        if sample["memory_available_bytes"] < GIB:
            start = start or now
            if (now - start).total_seconds() >= 300:
                return True
        last = now
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshots", type=Path, nargs="+")
    args = parser.parse_args()
    valid = []
    failed = 0
    for file in args.snapshots:
        with file.open() as records:
            for line in records:
                row = json.loads(line)
                if "services" in row:
                    valid.append(row)
                else:
                    failed += 1
    if not valid:
        parser.error("no usable snapshots")
    print(json.dumps(summarize(sorted(valid, key=time_of), failed), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
