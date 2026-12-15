#!/usr/bin/env python3
"""Keep the VM baseline on the workstation and rotate the files by UTC date."""

import argparse
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import subprocess
import time


def collect(directory, end):
    sampler = Path(__file__).with_name("shell-baseline.py")
    while (now := datetime.now(timezone.utc)) < end:
        midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        count = math.ceil((min(midnight, end) - now).total_seconds() / 60)
        remote = f"sudo -n python3 - --count {count} --redis"
        with sampler.open("rb") as source, subprocess.Popen(
            ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
             "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=2",
             "shell.betaporter.dev", remote],
            stdin=source, stdout=subprocess.PIPE, text=True,
        ) as ssh:
            for line in ssh.stdout:
                result = json.loads(line)
                date = datetime.fromisoformat(result["utc"]).date()
                with (directory / f"{date}.jsonl").open("a") as output:
                    output.write(line)
            ssh.wait()
        remaining = (end - datetime.now(timezone.utc)).total_seconds()
        if remaining > 0:
            time.sleep(min(60, remaining))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--days", type=int, default=7, choices=range(1, 8))
    args = parser.parse_args()
    args.directory.mkdir(mode=0o700, parents=False, exist_ok=True)
    if args.directory.stat().st_mode & 0o077:
        parser.error("the output directory must be private (mode 0700)")
    collect(args.directory, datetime.now(timezone.utc) + timedelta(days=args.days))


if __name__ == "__main__":
    import os

    os.umask(0o077)
    main()
