"""Run storage under history/<timestamp>.json."""
import datetime
import json
import os
import re

_NAME = re.compile(r"^(\d{8}T\d{6}Z)(?:-(\d+))?\.json$")


def now_stamp():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def save_run(history_dir, run, stamp=None):
    os.makedirs(history_dir, exist_ok=True)
    stamp = stamp or now_stamp()
    n = 0
    while True:
        name = stamp + (".json" if n == 0 else "-%d.json" % n)
        path = os.path.join(history_dir, name)
        try:
            with open(path, "x", encoding="utf-8") as fh:
                json.dump(run, fh, indent=2, ensure_ascii=False)
            return path
        except FileExistsError:
            n += 1


def _key(name):
    m = _NAME.match(name)
    return (m.group(1), int(m.group(2) or 0)) if m else None


def load_runs(history_dir):
    """All runs, oldest first. Unreadable files are skipped."""
    if not os.path.isdir(history_dir):
        return []
    entries = sorted((k, n) for n in os.listdir(history_dir) for k in [_key(n)] if k)
    runs = []
    for _, name in entries:
        try:
            with open(os.path.join(history_dir, name), "r", encoding="utf-8") as fh:
                run = json.load(fh)
            run["_file"] = name
            runs.append(run)
        except (OSError, ValueError):
            continue
    return runs
