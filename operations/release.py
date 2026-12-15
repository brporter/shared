"""Reconcile only digest selections from merged brporter/shared pull requests."""
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
STATE = Path("/var/lib/shell-release")
OPT = Path("/opt")
REPO = "brporter/shared"
INVENTORY = json.loads((ROOT / "inventory.json").read_text())
IMAGES = {f"{project}.{service}": spec for project, app in INVENTORY.items()
          for service, spec in app.get("images", {}).items()}


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Duplicate service")
    return dict(pairs)


def pins(text):
    data = json.loads(text, object_pairs_hook=unique)
    if not isinstance(data, dict) or data.keys() != IMAGES.keys():
        raise ValueError("Unexpected service list")
    for key, image in data.items():
        spec = IMAGES[key]
        if not isinstance(image, str) or not (
                re.fullmatch(re.escape(spec["repository"]) + r"@sha256:[a-f0-9]{64}", image)
                or image == spec.get("archive")):
            raise ValueError(f"Invalid image for {key}")
    return data


def render(project, selection):
    text = (ROOT / "applications" / project / "compose.yaml.in").read_text()
    for service in INVENTORY[project]["images"]:
        key = f"{project}.{service}"
        token = "{{" + key + "}}"
        if text.count(token) != 1:
            raise ValueError(f"Expected one placeholder for {key}")
        text = text.replace(token, selection[key])
    return text


def write(path, text):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def run(*args, cwd=STATE, timeout=90):
    return subprocess.check_output(args, cwd=cwd, text=True, timeout=timeout).strip()


def approved(prs, sha):
    return any(p["merged_at"] and p["base"]["ref"] == "main"
               and p["base"]["repo"]["full_name"] == REPO
               and p["merge_commit_sha"] == sha for p in prs)


def candidate():
    # Bare repository. Never check out or execute code fetched from GitHub.
    if not (STATE / "repo.git").exists():
        run("git", "init", "--bare", "repo.git")

    def git(*args):
        return run("git", "--git-dir=repo.git", *args)

    git("fetch", "--quiet", "--no-tags", f"https://github.com/{REPO}.git", "refs/heads/main")
    sha = git("log", "-1", "--first-parent", "--format=%H", "FETCH_HEAD", "--", "images.json")
    if not sha:
        print("Waiting for the initial manifest merge")
        return None
    # Configuration changes are reported separately from digest promotion.
    tracked = git("ls-tree", "-r", "FETCH_HEAD", "--", "Caddyfile", "inventory.json",
                  "docker-compose.yml", "applications", "telemetry", "operations")
    drift = []
    for row in tracked.splitlines():
        meta, path = row.split("\t", 1)
        if not path.endswith((".yaml", ".yml", ".json", ".in", ".ini", ".service", ".timer")) and path not in (
                "Caddyfile", "operations/release.py", "operations/reconcile.sh",
                "operations/verify-shell.py", "telemetry/sample-containers.py"):
            continue
        local = ROOT / path
        if not local.is_file() or git("hash-object", "--", str(local)) != meta.split()[2]:
            drift.append(path)
    if drift:
        raise RuntimeError(f"Install reviewed infrastructure changes before promotion: {drift}")
    if (STATE / "applied").exists() and (STATE / "applied").read_text() == sha:
        return None
    with urlopen(f"https://api.github.com/repos/{REPO}/commits/{sha}/pulls", timeout=15) as response:
        if not approved(json.load(response), sha):
            raise RuntimeError("Manifest commit is not a merged main PR")
    if int(git("cat-file", "-s", sha + ":images.json")) > 16384:
        raise ValueError("Oversized manifest")
    return sha, pins(git("show", sha + ":images.json"))


def smoke(key):
    for _ in range(15):
        try:
            with urlopen(IMAGES[key]["probe"], timeout=5) as response:
                if response.status == 200:
                    return
        except OSError:
            pass
        time.sleep(2)
    raise RuntimeError(f"{key} HTTPS check failed")


def start(project, service, image):
    directory = OPT / project
    def compose(*args):
        return run("docker", "compose", *args, cwd=directory, timeout=150)
    compose("config", "--quiet")
    compose("up", "-d", "--pull", "never", "--no-deps", "--wait", "--wait-timeout", "100", service)
    ident = compose("ps", "--status", "running", "-q", service)
    if not re.fullmatch("[0-9a-f]{12,64}", ident):
        raise RuntimeError("Expected one running container")
    if run("docker", "inspect", "--format", "{{.Image}}", ident) != run(
            "docker", "image", "inspect", "--format", "{{.Id}}", image):
        raise RuntimeError("Wrong running image")
    smoke(f"{project}.{service}")


def change(key, old, new):
    project, service = key.split(".")
    live = OPT / project / "docker-compose.yml"
    before = render(project, old)
    after = render(project, {**old, key: new})
    # A previous invocation may have stopped between writing the file and verification.
    if live.read_text() not in (before, after):
        raise RuntimeError(f"Resolve Compose drift for {project}")
    if new == IMAGES[key].get("archive"):
        run("docker", "image", "inspect", "--format", "{{.Id}}", new)
    else:
        run("docker", "pull", "--platform", "linux/amd64", new, timeout=600)
    write(live, after)
    try:
        start(project, service, new)
    except Exception:
        write(live, before)
        start(project, service, old[key])
        raise
    old[key] = new
    write(ROOT / "images.json", json.dumps(old, indent=2) + "\n")


def reconcile():
    release = candidate()
    if not release:
        return
    sha, desired = release
    failed = STATE / "failed"
    if failed.exists() and failed.read_text() == sha:
        raise RuntimeError("Release paused pending a new manifest or operator retry")
    current = pins((ROOT / "images.json").read_text())
    for key, image in desired.items():
        if current[key] != image:
            print(f"{sha} deploying {key} {image}", flush=True)
            try:
                change(key, current, image)
            except Exception:
                write(failed, sha)
                raise
    write(STATE / "applied", sha)
    failed.unlink(missing_ok=True)
    print(f"Verified {sha}")


if __name__ == "__main__":
    if sys.argv[1:] == ["--apply"]:
        with open("/run/lock/shell-release.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            reconcile()
    elif len(sys.argv) == 3 and sys.argv[1] == "--render" and sys.argv[2] in INVENTORY:
        print(render(sys.argv[2], pins((ROOT / "images.json").read_text())), end="")
    else:
        sys.exit("Usage: release.py --apply | --render PROJECT")
