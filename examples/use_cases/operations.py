"""Things an on-call engineer does. Looking is free, changing waits, and running commands is dangerous."""

import json
import subprocess
import sys
from pathlib import Path

from toolscout import tool

FLAGS = Path(__file__).with_name("flags.json")


def read_flags() -> dict:
    return json.loads(FLAGS.read_text(encoding="utf-8")) if FLAGS.exists() else {}


@tool(examples=["is the new checkout on"])
def feature_flags() -> dict:
    """Show every feature flag and whether it is on."""
    return read_flags()


@tool(examples=["turn off the new checkout, it is broken"])
def set_feature_flag(name: str, on: bool) -> dict:
    """Turn one feature flag on or off."""
    flags = {**read_flags(), name: on}
    FLAGS.write_text(json.dumps(flags), encoding="utf-8")
    return flags


# Written out, so an agent chooses from a list and can never pass a command of its own.
JOBS = {"clear-cache": [sys.executable, "-c", "print('cache cleared')"]}


@tool(examples=["pages are showing old prices"])
def run_job(name: str) -> str:
    """Run a maintenance job. Jobs: clear-cache."""
    if name not in JOBS:
        return f"No such job. Choose from: {', '.join(JOBS)}"
    return subprocess.run(JOBS[name], capture_output=True, text=True, check=True).stdout.strip()
