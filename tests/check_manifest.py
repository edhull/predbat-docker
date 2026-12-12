"""Validate published runnable platforms while ignoring provenance descriptors."""

import json
import sys


def validate(manifest):
    platforms = []
    for entry in manifest["manifests"]:
        platform = entry.get("platform", {})
        # BuildKit provenance entries do not represent runnable architectures.
        if platform.get("os") == "unknown" and platform.get("architecture") == "unknown":
            continue
        value = (platform.get("os"), platform.get("architecture"), platform.get("variant", ""))
        # Both forms describe the same supported ARM64 platform.
        if value == ("linux", "arm64", "v8"):
            value = ("linux", "arm64", "")
        platforms.append(value)
    expected = {("linux", "amd64", ""), ("linux", "arm64", ""), ("linux", "arm", "v7")}
    # Checking length as well as membership also catches duplicate platforms.
    if len(platforms) != 3 or set(platforms) != expected:
        raise ValueError(f"Unexpected image platforms: {platforms}")
    print("Manifest contains exactly AMD64, ARM64, and ARMv7")


if __name__ == "__main__":
    validate(json.load(sys.stdin))
