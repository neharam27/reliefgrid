"""Runs a load test scenario from start to finish:  python loadtest/run.py <scenario>

Scenarios: baseline, worker-stop, worker-kill, postgres-restart, queue-stop, claim-storm.

Each one starts a fresh, separate Docker Compose project (reliefgrid-load, on its own ports, so
nothing of yours is touched), seeds it, runs k6 inside the project's network, injects the fault
for the chaos scenarios, waits for the queue to drain, and checks every acknowledged message
against the database. Everything is saved under loadtest/results/<scenario>/.

Needs Docker, uv (for the database checks) and the k6 image. Python standard library only.
"""

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "loadtest" / "results"
PROJECT = "reliefgrid-load"
K6_IMAGE = "grafana/k6:1.8.3"
PORTS = {"DB_PORT": "5543", "REDIS_PORT": "6390", "ELASTICMQ_PORT": "9334", "API_PORT": "8110"}
SERVICES = ["db", "redis", "elasticmq", "migrate", "api", "worker", "sweeper", "queue-exporter"]
DATABASE_URL = f"postgresql+asyncpg://reliefgrid:reliefgrid@127.0.0.1:{PORTS['DB_PORT']}/reliefgrid"
QUEUE = f"http://127.0.0.1:{PORTS['ELASTICMQ_PORT']}/000000000000"

# scenario -> (fault script, seconds into the run, extra arguments); the burst runs from 55% to 75%.
CHAOS = {
    "worker-stop": ("worker_stop", 0.60, ["60"]),
    "worker-kill": ("worker_kill", 0.60, []),
    "postgres-restart": ("postgres_restart", 0.60, []),
    "queue-stop": ("queue_stop", 0.60, ["60"]),
}
SHAPES = {
    "baseline": {"total": 10000, "minutes": 10},
    "chaos": {"total": 5000, "minutes": 5},
}


OVERRIDE = {"total": 0, "minutes": 0}  # set by --total and --minutes, for a quick trial


def say(message: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {message}", flush=True)


def run(*command: str, env: dict[str, str] | None = None, check: bool = True) -> str:
    done = subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, **(env or {})},
        cwd=ROOT,
    )
    if check and done.returncode != 0:
        sys.exit(f"failed: {' '.join(command[:6])}\n{done.stdout[-800:]}\n{done.stderr[-1500:]}")
    return done.stdout


def compose(*args: str, check: bool = True) -> str:
    return run("docker", "compose", "-p", PROJECT, *args, env=PORTS, check=check)


def fresh_stack() -> None:
    say("Starting a fresh stack (all data from earlier runs is thrown away)")
    compose("down", "-v", "--remove-orphans")
    compose("up", "-d", "--build", "--wait", *SERVICES)
    compose("run", "--rm", "api", "python", "-m", "scripts.seed")
    say("Stack is up and seeded")


def verify(*args: str) -> int:
    done = subprocess.run(
        ["uv", "run", "python", "-m", "scripts.loadtest_verify", *args],
        cwd=ROOT / "backend",
        env={**os.environ, "DATABASE_URL": DATABASE_URL, "DEMO_MODE": "true"},
        check=False,
    )
    return done.returncode


def machine() -> dict[str, object]:
    info: dict[str, object] = {
        "os": platform.platform(),
        "python": platform.python_version(),
        "cpu_threads": os.cpu_count(),
    }
    cpu = subprocess.run(
        ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_Processor).Name"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    if cpu:
        info["cpu"] = cpu
    docker = run("docker", "info", "--format", "{{.NCPU}} {{.MemTotal}} {{.ServerVersion}}").split()
    if len(docker) == 3:
        info["docker_cpus"] = int(docker[0])
        info["docker_memory_gib"] = round(int(docker[1]) / 2**30, 1)
        info["docker_version"] = docker[2]
    info["k6"] = K6_IMAGE
    return info


class Sampler(threading.Thread):
    """Reads the queue's depth every two seconds."""

    def __init__(self, path: Path) -> None:
        super().__init__(daemon=True)
        self.path = path
        self.stop = threading.Event()

    @staticmethod
    def _depth(queue: str) -> tuple[int | None, int | None]:
        url = (
            f"{QUEUE.rsplit('/', 1)[0]}/?Action=GetQueueAttributes&QueueUrl={QUEUE}/{queue}"
            "&AttributeName.1=All"
        )
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                body = response.read().decode()
        except OSError:
            return None, None
        waiting = re.search(r"<Name>ApproximateNumberOfMessages</Name>\s*<Value>(\d+)", body)
        hidden = re.search(r"<Name>ApproximateNumberOfMessagesNotVisible</Name>\s*<Value>(\d+)", body)
        return (int(waiting.group(1)) if waiting else None, int(hidden.group(1)) if hidden else None)

    def run(self) -> None:
        with self.path.open("w", encoding="utf-8") as out:
            out.write("epoch,waiting,in_flight,dlq\n")
            while not self.stop.is_set():
                waiting, hidden = self._depth("intake")
                dlq, _ = self._depth("intake-dlq")
                out.write(f"{time.time():.1f},{waiting if waiting is not None else ''},"
                          f"{hidden if hidden is not None else ''},{dlq if dlq is not None else ''}\n")
                out.flush()
                self.stop.wait(2)


def k6(script: str, out: Path, env: dict[str, str], *, points: bool) -> subprocess.Popen[str]:
    command = [
        "docker", "run", "--rm", "--network", f"{PROJECT}_default",
        "-v", f"{ROOT / 'loadtest'}:/loadtest:ro", "-v", f"{out}:/out",
    ]
    for key, value in env.items():
        command += ["-e", f"{key}={value}"]
    command += [
        K6_IMAGE, "run", "--log-output=file=/out/k6.log", "--log-format=raw",
        "--summary-export=/out/summary.json",
    ]
    if points:
        command += ["--out", "json=/out/points.json.gz"]
    command += [f"/loadtest/{script}"]
    return subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def drop_logins(out: Path) -> None:
    """k6 copies what setup() returned into its summary, and for the claim storm that is the
    volunteers' access tokens. They are worthless once the throwaway stack is gone, but a
    token has no place in a file that is committed."""
    path = out / "summary.json"
    if path.exists():
        summary = json.loads(path.read_text(encoding="utf-8"))
        if summary.pop("setup_data", None) is not None:
            path.write_text(json.dumps(summary, indent=4) + "\n", encoding="utf-8")


def pump(process: subprocess.Popen[str], log: Path) -> threading.Thread:
    def work() -> None:
        assert process.stdout is not None  # noqa: S101
        with log.open("w", encoding="utf-8") as handle:
            last = 0.0
            for line in process.stdout:
                handle.write(line)
                if line.strip().startswith("running") and time.time() - last >= 30:
                    last = time.time()
                    print("   k6:", line.strip()[:120], flush=True)

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    return thread


def fault(name: str, delay: float, extra: list[str], start: float, minutes: int) -> dict[str, object]:
    """Waits until `delay` of the way through the run, then runs the fault script."""
    time.sleep(max(start + delay * minutes * 60 - time.time(), 0))
    windows = sys.platform == "win32"
    suffix = "ps1" if windows else "sh"
    script = str(ROOT / "loadtest" / "chaos" / f"{name}.{suffix}")
    if windows:
        command = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script,
                   "-Project", PROJECT]
        if extra:
            command += ["-Seconds", extra[0]]
    else:
        command = ["bash", script, PROJECT, *extra]
    say(f"Injecting the fault: {name}")
    output = run(*command, env=PORTS)
    events: dict[str, object] = {"script": name}
    for line in output.splitlines():
        if line.startswith("CHAOS_START"):
            events["start_epoch"] = float(line.split()[1])
        elif line.startswith("CHAOS_END"):
            events["end_epoch"] = float(line.split()[1])
    say(f"Fault over ({name})")
    return events


def intake(scenario: str) -> int:
    shape = dict(SHAPES["baseline" if scenario == "baseline" else "chaos"])
    if OVERRIDE["total"]:
        shape["total"] = OVERRIDE["total"]
    if OVERRIDE["minutes"]:
        shape["minutes"] = OVERRIDE["minutes"]
    out = RESULTS / scenario
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    fresh_stack()
    run_id = f"{scenario.replace('-', '')}{int(time.time()) % 100000}"
    (out / "machine.json").write_text(json.dumps(machine(), indent=2), encoding="utf-8")
    sampler = Sampler(out / "queue.csv")
    sampler.start()
    events: dict[str, object] = {}
    started = time.time()
    say(f"k6: {shape['total']} messages over {shape['minutes']} minutes (run {run_id})")
    process = k6(
        "intake_spike.js",
        out,
        {
            "RUN_ID": run_id,
            "TOTAL": str(shape["total"]),
            "DURATION_MIN": str(shape["minutes"]),
            "BASE_URL": "http://api:8000",
            "THRESHOLDS": "strict" if scenario == "baseline" else "off",
        },
        points=True,
    )
    pumper = pump(process, out / "k6-output.txt")
    chaos_thread = None
    if scenario in CHAOS:
        name, delay, extra = CHAOS[scenario]

        def inject() -> None:
            events.update(fault(name, delay, extra, started, int(shape["minutes"])))

        chaos_thread = threading.Thread(target=inject, daemon=True)
        chaos_thread.start()
    k6_exit = process.wait()
    drop_logins(out)
    pumper.join()
    ended = time.time()
    if chaos_thread:
        chaos_thread.join()
    say(f"k6 finished with exit code {k6_exit}; waiting for the queue to drain")
    (out / "events.json").write_text(
        json.dumps({"run": run_id, "k6_start": started, "k6_end": ended, "k6_exit": k6_exit,
                    "chaos": events}, indent=2),
        encoding="utf-8",
    )
    code = verify("intake", "--sent", str(out / "k6.log"), "--run", run_id, "--wait", "1200",
                  "--out", str(out / "verify.json"))
    sampler.stop.set()
    sampler.join()
    say(f"{scenario}: {'0 lost' if code == 0 else 'PROBLEMS FOUND'} (k6 exit {k6_exit})")
    return code or (0 if k6_exit in (0, 99) else k6_exit)


def claim_storm() -> int:
    out = RESULTS / "claim-storm"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    fresh_stack()
    (out / "machine.json").write_text(json.dumps(machine(), indent=2), encoding="utf-8")
    prepare = subprocess.run(
        ["uv", "run", "python", "-m", "scripts.loadtest_prepare", "--tasks", "50", "--out",
         str(out / "tasks.json")],
        cwd=ROOT / "backend",
        env={**os.environ, "DATABASE_URL": DATABASE_URL, "DEMO_MODE": "true"},
        check=False,
    )
    if prepare.returncode != 0:
        return prepare.returncode
    say("k6: 25 volunteers, 50 tasks, 1250 claim attempts")
    process = k6("claim_storm.js", out, {"BASE_URL": "http://api:8000",
                                         "TASKS_FILE": "/out/tasks.json"}, points=False)
    pump(process, out / "k6-output.txt").join()
    k6_exit = process.wait()
    drop_logins(out)
    code = verify("claims", "--log", str(out / "k6.log"), "--tasks", str(out / "tasks.json"),
                  "--out", str(out / "verify.json"))
    say(f"claim-storm: {'0 double claims' if code == 0 else 'PROBLEMS FOUND'} (k6 exit {k6_exit})")
    return code or (0 if k6_exit in (0, 99) else k6_exit)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("scenario", choices=["baseline", *CHAOS, "claim-storm", "all"])
    parser.add_argument("--keep", action="store_true", help="leave the stack running afterwards")
    parser.add_argument("--total", type=int, default=0, help="messages (a quick trial)")
    parser.add_argument("--minutes", type=int, default=0, help="duration (a quick trial)")
    args = parser.parse_args()
    OVERRIDE.update(total=args.total, minutes=args.minutes)
    names = ["baseline", *CHAOS, "claim-storm"] if args.scenario == "all" else [args.scenario]
    worst = 0
    try:
        for name in names:
            code = claim_storm() if name == "claim-storm" else intake(name)
            worst = worst or code
    finally:
        if not args.keep:
            say("Removing the load-test stack")
            compose("down", "-v", "--remove-orphans", check=False)
    sys.exit(worst)


if __name__ == "__main__":
    main()
