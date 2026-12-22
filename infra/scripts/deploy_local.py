"""Deploys ReliefGrid to the dev environment from a developer's machine.

The same steps as .github/workflows/deploy.yml, for when CD is not set up (or on a machine
without jq). Run it with AWS credentials already in the environment:

    python infra/scripts/deploy_local.py [--seed]

It builds the backend image once, pushes it to both ECR repositories tagged with the git commit,
registers a task definition revision that differs only in its image, runs the migration (and stops
if it fails), rolls the API and worker out, publishes the frontend and clears the CDN cache.
"""

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENV_DIR = ROOT / "infra" / "envs" / "dev"
FIELDS_ECS_FILLS_IN = (
    "taskDefinitionArn",
    "revision",
    "status",
    "requiresAttributes",
    "compatibilities",
    "registeredAt",
    "registeredBy",
)


def say(message: str) -> None:
    print(f"\n== {message}", flush=True)


def run(*command: str, cwd: Path | None = None, input_text: str | None = None) -> str:
    done = subprocess.run(
        command, cwd=cwd, input=input_text, capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        sys.exit(f"command failed: {' '.join(command[:4])} ...\n{done.stderr.strip()[-1500:]}")
    return done.stdout


def stream(*command: str, cwd: Path | None = None) -> None:
    if subprocess.run(command, cwd=cwd, check=False).returncode != 0:
        sys.exit(f"command failed: {' '.join(command[:4])} ...")


def aws(*args: str) -> object:
    out = run("aws", *args, "--output", "json")
    return json.loads(out) if out.strip() else None


def image_exists(repository: str, tag: str) -> bool:
    done = subprocess.run(
        ["aws", "ecr", "describe-images", "--repository-name", repository, "--image-ids",
         f"imageTag={tag}"],
        capture_output=True,
        text=True,
        check=False,
    )
    return done.returncode == 0


def register_revision(family: str, image: str) -> str:
    definition = aws("ecs", "describe-task-definition", "--task-definition", family)["taskDefinition"]
    for field in FIELDS_ECS_FILLS_IN:
        definition.pop(field, None)
    definition["containerDefinitions"][0]["image"] = image
    path = Path(os.environ.get("TEMP", "/tmp")) / f"{family}.json"
    path.write_text(json.dumps(definition), encoding="utf-8")
    try:
        registered = aws("ecs", "register-task-definition", "--cli-input-json", f"file://{path}")
    finally:
        path.unlink(missing_ok=True)
    return registered["taskDefinition"]["taskDefinitionArn"]


def run_one_off(cluster: str, service: str, task_definition: str, log_group: str,
                command: list[str] | None = None) -> None:
    network = aws("ecs", "describe-services", "--cluster", cluster, "--services", service)[
        "services"
    ][0]["networkConfiguration"]
    arguments = [
        "ecs", "run-task", "--cluster", cluster, "--launch-type", "FARGATE",
        "--task-definition", task_definition, "--network-configuration", json.dumps(network),
    ]
    if command:
        name = aws("ecs", "describe-task-definition", "--task-definition", task_definition)[
            "taskDefinition"
        ]["containerDefinitions"][0]["name"]
        overrides = {"containerOverrides": [{"name": name, "command": command}]}
        arguments += ["--overrides", json.dumps(overrides)]
    started = aws(*arguments)
    if not started["tasks"]:
        sys.exit(f"ECS did not start the task: {started['failures']}")
    task_arn = started["tasks"][0]["taskArn"]
    task_id = task_arn.rsplit("/", 1)[1]
    print(f"started {task_id}; waiting for it to finish", flush=True)
    run("aws", "ecs", "wait", "tasks-stopped", "--cluster", cluster, "--tasks", task_arn)
    finished = aws("ecs", "describe-tasks", "--cluster", cluster, "--tasks", task_arn)["tasks"][0]
    container = finished["containers"][0]
    stream_name = f"{container['name']}/{container['name']}/{task_id}"
    logs = subprocess.run(
        ["aws", "logs", "get-log-events", "--log-group-name", log_group, "--log-stream-name",
         stream_name, "--limit", "40", "--output", "json"],
        capture_output=True, text=True, check=False,
    )
    if logs.returncode == 0:
        for event in json.loads(logs.stdout)["events"]:
            print("   ", event["message"][:220])
    code = container.get("exitCode")
    if code != 0:
        sys.exit(f"the task exited with {code}: {finished.get('stoppedReason')}")


def smoke(url: str) -> None:
    deadline = time.time() + 300
    last = ""
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{url}/readyz", timeout=15) as response:
                print("/readyz ->", response.status, response.read().decode()[:200])
                break
        except urllib.error.HTTPError as problem:
            last = f"{problem.code} {problem.read().decode()[:200]}"
        except OSError as problem:
            last = str(problem)
        print("not ready yet:", last, flush=True)
        time.sleep(10)
    else:
        sys.exit("the site never became ready")
    for path in ("/", "/coord"):
        with urllib.request.urlopen(f"{url}{path}", timeout=15) as response:
            print(path, "->", response.status)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", action="store_true", help="also load the demo data")
    parser.add_argument("--skip-frontend", action="store_true")
    options = parser.parse_args()

    values = json.loads(run("terraform", "output", "-json", "github_variables", cwd=ENV_DIR))
    prefix, bucket = values["PREFIX"], values["FRONTEND_BUCKET"]
    distribution, url = values["CLOUDFRONT_DISTRIBUTION_ID"], values["APP_URL"]
    region = values["AWS_REGION"]
    identity = aws("sts", "get-caller-identity")
    print("deploying as", identity["Arn"])
    registry = f"{identity['Account']}.dkr.ecr.{region}.amazonaws.com"
    tag = run("git", "rev-parse", "HEAD", cwd=ROOT).strip()

    say("Build the backend image")
    image_local = f"reliefgrid-backend:{tag}"
    stream("docker", "build", "-t", image_local, "backend", cwd=ROOT)

    say("Push it to both repositories")
    # ECR's login token is too long for the Windows credential store, so keep it in a temporary
    # Docker config file instead, and delete that afterwards.
    scratch = Path(tempfile.mkdtemp(prefix="docker-ecr-"))
    try:
        settings = scratch / "config.json"
        # Write the token into the config file ourselves: "docker login" would hand it to the
        # credential helper, which rejects a token this long.
        password = run("aws", "ecr", "get-login-password", "--region", region).strip()
        token = base64.b64encode(f"AWS:{password}".encode()).decode()
        settings.write_text(json.dumps({"auths": {registry: {"auth": token}}}), encoding="utf-8")
        os.environ["DOCKER_CONFIG"] = str(scratch)
        for repository in ("api", "worker"):
            full = f"{registry}/{prefix}-{repository}:{tag}"
            if image_exists(f"{prefix}-{repository}", tag):
                print(f"{prefix}-{repository}:{tag[:8]} is already there")
                continue
            run("docker", "tag", image_local, full)
            stream("docker", "push", full)
    finally:
        os.environ.pop("DOCKER_CONFIG", None)
        shutil.rmtree(scratch, ignore_errors=True)

    say("Register the new task definitions")
    api_image = f"{registry}/{prefix}-api:{tag}"
    worker_image = f"{registry}/{prefix}-worker:{tag}"
    migrate_task = register_revision(f"{prefix}-migrate", api_image)
    api_task = register_revision(f"{prefix}-api", api_image)
    worker_task = register_revision(f"{prefix}-worker", worker_image)
    register_revision(f"{prefix}-sweeper", worker_image)  # the schedule uses the newest revision
    print("migrate:", migrate_task.rsplit("/", 1)[1])

    say("Migrate the database")
    run_one_off(prefix, f"{prefix}-api", migrate_task, f"/ecs/{prefix}/migrate")
    if options.seed:
        say("Load the demo data")
        run_one_off(prefix, f"{prefix}-api", migrate_task, f"/ecs/{prefix}/migrate",
                    ["python", "-m", "scripts.seed"])

    say("Roll out the API and the worker")
    aws("ecs", "update-service", "--cluster", prefix, "--service", f"{prefix}-api",
        "--task-definition", api_task)
    aws("ecs", "update-service", "--cluster", prefix, "--service", f"{prefix}-worker",
        "--task-definition", worker_task)
    run("aws", "ecs", "wait", "services-stable", "--cluster", prefix, "--services",
        f"{prefix}-api", f"{prefix}-worker")
    print("both services are stable")

    if not options.skip_frontend:
        say("Build and publish the frontend")
        pnpm = shutil.which("pnpm") or shutil.which("pnpm.cmd")
        if not pnpm:
            sys.exit("pnpm not found on PATH")
        stream(pnpm, "install", "--frozen-lockfile", cwd=ROOT / "frontend")
        stream(pnpm, "build", cwd=ROOT / "frontend")
        dist = ROOT / "frontend" / "dist"
        run("aws", "s3", "sync", str(dist / "assets"), f"s3://{bucket}/assets",
            "--cache-control", "public,max-age=31536000,immutable")
        run("aws", "s3", "sync", str(dist), f"s3://{bucket}", "--exclude", "assets/*",
            "--delete", "--cache-control", "no-cache")
        invalidation = aws("cloudfront", "create-invalidation", "--distribution-id", distribution,
                           "--paths", "/*")["Invalidation"]["Id"]
        run("aws", "cloudfront", "wait", "invalidation-completed", "--distribution-id",
            distribution, "--id", invalidation)

    say("Smoke test")
    smoke(url)
    print(f"\nDone: {url}")


if __name__ == "__main__":
    main()
