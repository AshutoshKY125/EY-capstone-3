"""Builds, pushes and deploys every container, then prepares the databases.

    python infra/deploy_apps.py            # everything
    python infra/deploy_apps.py --no-push  # redeploy images that are already in the registry
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parents[1]
GROUP = os.environ.get("AZURE_GROUP", "Azure")
SUFFIX = "ashu-capstone3"
REGISTRY = f"acr{SUFFIX.replace('-', '')}.azurecr.io"
SERVICES = {"identity": "identity", "patient": "patient", "doctor-staff": "doctor_staff", "appointment": "appointment",
            "emr": "emr", "lab": "lab", "pharmacy": "pharmacy", "billing": "billing", "bed-ward": "bed_ward",
            "notification": "notification"}
DOCKERFILES = {**{k: f"services/{v}/Dockerfile" for k, v in SERVICES.items()},
               "gateway": "gateway/Dockerfile", "web": "web/Dockerfile", "agents": "agents/Dockerfile"}


def run(*command: str, capture: bool = False) -> str:
    result = subprocess.run([shutil.which(command[0]), *command[1:]], cwd=ROOT, check=True, text=True,
                            stdout=subprocess.PIPE if capture else None)
    return (result.stdout or "").strip()


def run_job(name: str) -> None:
    execution = run("az", "containerapp", "job", "start", "-g", GROUP, "-n", name, "--query", "name", "-o", "tsv",
                    capture=True)
    for _ in range(60):
        try:
            status = run("az", "containerapp", "job", "execution", "show", "-g", GROUP, "-n", name, "--job-execution-name",
                         execution, "--query", "properties.status", "-o", "tsv", capture=True)
        except subprocess.CalledProcessError:
            status = "Unknown"  # the management API is sometimes unavailable for a moment; ask again
        if status == "Succeeded":
            print(f"job {name}: done", flush=True)
            return
        if status in ("Failed", "Degraded", "Stopped"):
            raise SystemExit(f"job {name} ended as {status}")
        time.sleep(8)
    raise SystemExit(f"job {name} did not finish in time")


def main() -> None:
    if run("git", "status", "--porcelain", capture=True):
        raise SystemExit("Commit your changes first: images are tagged with the commit id")
    tag = run("git", "rev-parse", "--short=12", "HEAD", capture=True)
    if "--no-push" not in sys.argv:
        run("az", "acr", "login", "-n", REGISTRY.split(".")[0])
        for name, dockerfile in DOCKERFILES.items():
            image = f"{REGISTRY}/{name}:{tag}"
            run("docker", "build", "-q", "--platform", "linux/amd64", "-t", image, "-f", dockerfile, ".")
            run("docker", "push", "-q", image)
    extra = [a for a in sys.argv[1:] if "=" in a]  # for example useServiceBus=true
    outputs = run("az", "deployment", "group", "create", "-g", GROUP, "-n", f"{SUFFIX}-apps", "--mode", "Incremental",
                  "-f", "infra/apps.bicep", "-p", f"imageTag={tag}", *extra, "--query", "properties.outputs", "-o", "json",
                  capture=True)
    run_job(f"{SUFFIX}-createdb")
    for name in [*SERVICES, "agents"]:
        run_job(f"{SUFFIX}-mig-{name}")
    values = {k: v["value"] for k, v in json.loads(outputs).items()}
    run("az", "deployment", "group", "create", "-g", GROUP, "-n", f"{SUFFIX}-monitoring", "--mode", "Incremental",
        "-f", "infra/monitoring.bicep", "-p", f"gatewayUrl={values['gatewayUrl']}", f"webUrl={values['webUrl']}", "-o", "none")
    print(json.dumps({k: v["value"] for k, v in json.loads(outputs).items()} | {"tag": tag}, indent=2))


if __name__ == "__main__":
    main()
