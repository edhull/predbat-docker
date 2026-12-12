"""Check upstream releases and dispatch a versioned build on main."""

import argparse
import json
import os
from pathlib import Path
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


UPSTREAM = "springfall2008/batpred"
BUILD_WORKFLOW = "docker-image.yml"
RELEASE_TAG = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+")


def github_api(path, token, payload=None):
    # A dispatch can return an empty response; GET requests must return JSON.
    request = Request(
        f"https://api.github.com/{path}",
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "predbat-docker-release-check",
            "X-GitHub-Api-Version": "2026-03-10",
        },
        method="POST" if payload is not None else "GET",
    )
    with urlopen(request, timeout=30) as response:
        content = response.read()
    return json.loads(content) if content else None


def validate_tag(tag):
    # The same value is used in Docker tags, Git URLs, and workflow inputs.
    if not isinstance(tag, str) or not RELEASE_TAG.fullmatch(tag):
        raise ValueError(f"Expected a Predbat release tag such as v10.0.2, got {tag!r}")
    return tag


def stable_release(release):
    if not isinstance(release, dict):
        raise ValueError("GitHub did not return a release object")
    if release.get("draft") is not False or release.get("prerelease") is not False:
        raise ValueError("Only published stable Predbat releases can be built")
    return validate_tag(release.get("tag_name"))


def check_latest(current, repository, token):
    version = stable_release(github_api(f"repos/{UPSTREAM}/releases/latest", token))
    changed = version != current
    if changed:
        # Dispatch creates a new run, so its version is available to run-name.
        github_api(
            f"repos/{repository}/actions/workflows/{BUILD_WORKFLOW}/dispatches",
            token,
            {"ref": "main", "inputs": {"predbat_version": version}},
        )
    return version, changed


def validate_requested(version, current, token):
    validate_tag(version)
    release = github_api(f"repos/{UPSTREAM}/releases/tags/{version}", token)
    if stable_release(release) != version:
        raise ValueError("The upstream release tag does not match the requested version")
    # Recheck after the build acquires its concurrency slot to skip duplicates.
    return version, version != current


def report(version, changed, mode):
    if output := os.environ.get("GITHUB_OUTPUT"):
        with open(output, "a") as stream:
            stream.write(f"predbat_version={version}\nshould_build={str(changed).lower()}\n")
    if not changed:
        message = f"Predbat {version} is already recorded; no build needed."
    elif mode == "check":
        message = f"Dispatched Build Predbat {version} on main."
    else:
        message = f"Validated Predbat {version}; building the requested release."
    print(message)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a") as stream:
            stream.write(f"### Predbat release\n\n{message}\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="Dispatch a build if the latest release has changed")
    validate = commands.add_parser("validate", help="Validate an explicitly requested build version")
    validate.add_argument("--version", required=True)
    args = parser.parse_args()
    token = os.environ["GITHUB_TOKEN"]
    current = Path("predbat_version.txt").read_text().strip()
    if args.command == "check":
        result = check_latest(current, os.environ["GITHUB_REPOSITORY"], token)
    else:
        result = validate_requested(args.version, current, token)
    report(*result, args.command)


if __name__ == "__main__":
    try:
        main()
    except (HTTPError, URLError, ValueError) as error:
        print(f"Predbat release check failed: {error}", file=sys.stderr)
        raise SystemExit(1)
