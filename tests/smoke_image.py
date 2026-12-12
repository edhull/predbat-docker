"""Validate an image's runtime and entrypoint without contacting HA or an inverter."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
import uuid


def docker(*args, **kwargs):
    kwargs.setdefault("check", True)
    try:
        return subprocess.run(["docker", *args], text=True, **kwargs)
    except subprocess.CalledProcessError as error:
        # Captured diagnostics would otherwise be missing from CI tracebacks.
        for output in (error.stdout, error.stderr):
            if output:
                print(output.rstrip(), file=sys.stderr)
        raise


def inspect_image(image, platform):
    # Container creation selects the platform on older Docker engines too.
    # Never start this container: inspect its resolved image ID, then remove it.
    container = docker(
        "create", "--platform", platform, "--network", "none",
        "--entrypoint", "python3", image, "-c", "pass", capture_output=True,
    ).stdout.strip()
    try:
        image_id = docker("container", "inspect", "--format", "{{.Image}}", container, capture_output=True).stdout.strip()
        return json.loads(docker("image", "inspect", image_id, capture_output=True).stdout)[0]
    finally:
        # Keep the original inspection error if cleanup also fails.
        docker("rm", "--force", container, check=False, stdout=subprocess.DEVNULL)


def wait_for(container, predicate, timeout=90):
    # Poll observable behavior; fail early if the entrypoint exits unexpectedly.
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        logs = docker("logs", container, capture_output=True).stdout
        if predicate(logs):
            return
        state = docker("inspect", "--format", "{{.State.Running}}", container, capture_output=True).stdout.strip()
        if state != "true":
            raise RuntimeError(f"Container stopped unexpectedly:\n{logs}")
        time.sleep(1)
    raise RuntimeError(f"Timed out waiting for container behavior:\n{logs}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image")
    parser.add_argument("--platform", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--pull", action="store_true", help="Pull an uploaded image, ideally referenced by digest")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    if args.pull:
        docker("pull", "--platform", args.platform, args.image)
    # Resolve the actual platform without requiring image inspect's API 1.49 flag.
    metadata = inspect_image(args.image, args.platform)
    if metadata["Config"]["Entrypoint"] != ["sh", "/addon/run.standalone.sh"]:
        raise RuntimeError("Unexpected image entrypoint")
    if metadata["Config"]["Labels"].get("org.opencontainers.image.version") != args.version:
        raise RuntimeError("Image version label does not match the requested Predbat release")
    expected_arch = args.platform.split("/")[1]
    if metadata["Os"] != "linux" or metadata["Architecture"] != expected_arch:
        raise RuntimeError("Image architecture does not match the requested platform")
    if expected_arch == "arm" and metadata.get("Variant") != "v7":
        raise RuntimeError("Expected the ARMv7 image variant")

    # Test the final image with networking disabled, using its default user.
    docker(
        "run", "--rm", "--network", "none", "--platform", args.platform,
        "--env", "MPLCONFIGDIR=/tmp/matplotlib", "--env", "PYTHONDONTWRITEBYTECODE=1",
        "--env", "PIP_NO_CACHE_DIR=1",
        "--entrypoint", "python3", "-i", args.image, "-",
        input=(root / "container_checks.py").read_text(),
    )

    # Unique resources let matrix jobs run without sharing configuration state.
    name = f"predbat-test-{uuid.uuid4().hex}"
    volume = f"{name}-config"
    marker = "PREDBAT_TEST_STARTUP:"
    custom_config = "# user configuration must survive a restart\ntemplate: False\n"
    docker("volume", "create", volume, capture_output=True)
    try:
        # All image files are real except the application startup Python script.
        # Its controlled failure makes the wrapper's restart loop observable.
        docker(
            "run", "--detach", "--name", name, "--network", "none",
            "--platform", args.platform,
            "--mount", f"type=volume,src={volume},dst=/config",
            "--mount", f"type=bind,src={root / 'fixtures' / 'startup.py'},dst=/addon/startup.py,readonly",
            args.image, capture_output=True,
        )
        # Upstream releases may ship either a template or a ready-to-edit config.
        wait_for(name, lambda logs: "Please Update apps.yaml" in logs or marker in logs)
        actual = docker("exec", name, "cat", "/config/apps.yaml", capture_output=True).stdout
        default = docker("exec", name, "cat", "/addon/apps.yaml", capture_output=True).stdout
        if actual != default:
            raise RuntimeError("First boot did not copy the default configuration")

        # Exercise the template gate with a controlled input instead of relying
        # on the contents of whichever default config upstream ships this time.
        docker("exec", "-i", name, "sh", "-c", "cat > /config/apps.yaml", input="template: True\n")
        docker("stop", "-t", "1", name, capture_output=True)
        previous_logs = docker("logs", name, capture_output=True).stdout
        previous_starts = previous_logs.count(marker)
        docker("start", name, capture_output=True)
        # Ignore old log lines when checking the gate after a container restart.
        wait_for(name, lambda logs: "Please Update apps.yaml" in logs[len(previous_logs):])
        if docker("logs", name, capture_output=True).stdout.count(marker) != previous_starts:
            raise RuntimeError("Application started before template configuration was edited")
        docker("exec", "-i", name, "sh", "-c", "cat > /config/apps.yaml", input=custom_config)
        # Two launches prove that the wrapper retries after the controlled crash.
        wait_for(name, lambda logs: logs.count(marker) >= previous_starts + 2)
        docker("stop", "-t", "1", name, capture_output=True)
        previous_starts = docker("logs", name, capture_output=True).stdout.count(marker)
        docker("start", name, capture_output=True)
        wait_for(name, lambda logs: logs.count(marker) > previous_starts)
        actual = docker("exec", name, "cat", "/config/apps.yaml", capture_output=True).stdout
        if actual != custom_config:
            raise RuntimeError("Existing user configuration was overwritten")
        print("First boot, configuration gate, application restart, and config persistence passed")
    finally:
        # Preserve failure diagnostics, then clean up even when an assertion fails.
        if sys.exc_info()[0] is not None:
            subprocess.run(["docker", "logs", "--tail", "100", name], check=False)
        subprocess.run(["docker", "rm", "--force", name], check=False, stdout=subprocess.DEVNULL)
        subprocess.run(["docker", "volume", "rm", volume], check=False, stdout=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
