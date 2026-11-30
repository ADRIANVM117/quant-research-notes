"""Single local entry point for DMN Operational Bridge 01."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
env = dict(__import__("os").environ)
env["PYTHONPATH"] = str(SRC) + __import__("os").pathsep + env.get("PYTHONPATH", "")
commands = [
    [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
    [sys.executable, "-m", "dmn_operational_bridge.replay", "--config", "config/op_01_executable_replay.json"],
    [sys.executable, "-m", "dmn_operational_bridge.package_review", "--config", "config/op_01_executable_replay.json"],
]
for command in commands:
    subprocess.run(command, cwd=ROOT, env=env, check=True)
