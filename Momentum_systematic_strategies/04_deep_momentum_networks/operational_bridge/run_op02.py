"""Build OP-02 review evidence; it does not process a live market session."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results" / "op_02_daily_shadow"
env = dict(os.environ)
env["PYTHONPATH"] = str(ROOT / "src") + os.pathsep + env.get("PYTHONPATH", "")
RESULTS.mkdir(parents=True, exist_ok=True)
test = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"], cwd=ROOT, env=env, text=True, capture_output=True)
(RESULTS / "test_execution.txt").write_text(test.stdout + test.stderr, encoding="utf-8")
if test.returncode:
    raise SystemExit(test.returncode)
subprocess.run([sys.executable, "-m", "dmn_operational_bridge.op02_review", "--config", "config/op_02_daily_shadow.json"], cwd=ROOT, env=env, check=True)
subprocess.run([sys.executable, "-m", "dmn_operational_bridge.package_op02", "--config", "config/op_02_daily_shadow.json"], cwd=ROOT, env=env, check=True)
