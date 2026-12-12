"""Check Docker compatibility and smoke-test diagnostics without a daemon."""

from contextlib import redirect_stderr
import copy
import io
import json
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

import smoke_image as smoke


# Fixed image metadata lets these tests run on any development host.
VERSION = "v10.0.2"
METADATA = {
    "Os": "linux",
    "Architecture": "arm64",
    "Config": {
        "Entrypoint": ["sh", "/addon/run.standalone.sh"],
        "Labels": {"org.opencontainers.image.version": VERSION},
    },
}


class ImageInspectionTests(unittest.TestCase):
    def test_platform_is_resolved_before_inspecting_a_concrete_image_id(self):
        for platform in ("linux/amd64", "linux/arm64", "linux/arm/v7"):
            with self.subTest(platform=platform):
                def legacy_docker(*args, **kwargs):
                    # Simulate a runner that rejects platform flags on inspection.
                    if args[:2] == ("image", "inspect"):
                        self.assertNotIn("--platform", args)
                        self.assertEqual(args[2], "sha256:resolved-image")
                        return Mock(stdout=json.dumps([METADATA]))
                    if args[0] == "create":
                        self.assertEqual(args[args.index("--platform") + 1], platform)
                        self.assertIn("none", args)
                        return Mock(stdout="temporary-container\n")
                    if args[:2] == ("container", "inspect"):
                        return Mock(stdout="sha256:resolved-image\n")
                    return Mock(returncode=0)

                with patch.object(smoke, "docker", side_effect=legacy_docker) as docker:
                    self.assertEqual(smoke.inspect_image("predbat:test", platform), METADATA)
                # Metadata inspection must not run the application or leak a container.
                self.assertFalse(any(call.args[0] in ("run", "start") for call in docker.call_args_list))
                self.assertEqual(docker.call_args.args, ("rm", "--force", "temporary-container"))

    def test_temporary_container_is_removed_when_inspection_fails(self):
        failure = subprocess.CalledProcessError(1, ["docker", "image", "inspect"])
        with patch.object(smoke, "docker", side_effect=[
            Mock(stdout="temporary-container\n"), Mock(stdout="sha256:image\n"), failure, Mock(returncode=1),
        ]) as docker:
            with self.assertRaises(subprocess.CalledProcessError) as raised:
                smoke.inspect_image("predbat:test", "linux/arm64")
        self.assertIs(raised.exception, failure)
        self.assertEqual(docker.call_args.args, ("rm", "--force", "temporary-container"))
        self.assertFalse(docker.call_args.kwargs["check"])

    def test_captured_docker_error_is_visible_and_still_fails(self):
        error = subprocess.CalledProcessError(
            125, ["docker", "image", "inspect"], stderr="unknown flag: --platform\n",
        )
        diagnostics = io.StringIO()
        with patch.object(smoke.subprocess, "run", side_effect=error), redirect_stderr(diagnostics):
            with self.assertRaises(subprocess.CalledProcessError) as raised:
                smoke.docker("image", "inspect", "predbat:test", capture_output=True)
        self.assertIs(raised.exception, error)
        self.assertIn("unknown flag: --platform", diagnostics.getvalue())

    def test_wrong_architecture_is_rejected_before_application_checks(self):
        metadata = copy.deepcopy(METADATA)
        metadata["Architecture"] = "amd64"
        with patch.object(sys, "argv", ["smoke_image.py", "predbat:test", "--platform", "linux/arm64", "--version", VERSION]):
            with patch.object(smoke, "inspect_image", return_value=metadata), patch.object(smoke, "docker") as docker:
                with self.assertRaisesRegex(RuntimeError, "architecture"):
                    smoke.main()
                docker.assert_not_called()

    def test_wrong_arm_variant_is_rejected_before_application_checks(self):
        metadata = copy.deepcopy(METADATA)
        metadata.update(Architecture="arm", Variant="v6")
        with patch.object(sys, "argv", ["smoke_image.py", "predbat:test", "--platform", "linux/arm/v7", "--version", VERSION]):
            with patch.object(smoke, "inspect_image", return_value=metadata), patch.object(smoke, "docker") as docker:
                with self.assertRaisesRegex(RuntimeError, "ARMv7"):
                    smoke.main()
                docker.assert_not_called()


if __name__ == "__main__":
    unittest.main()
