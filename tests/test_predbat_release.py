"""Offline regression tests for the checker-to-builder release handoff."""

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.error import URLError

from scripts import predbat_release as release


# These tags are fixed test data, independent of actual upstream releases.
CURRENT = "v10.0.0"
NEXT = "v10.0.2"
PUBLISHED = {"tag_name": NEXT, "draft": False, "prerelease": False}


class ReleaseHandoffTests(unittest.TestCase):
    def test_new_release_dispatches_the_exact_version_on_main(self):
        with patch.object(release, "github_api", side_effect=[PUBLISHED, None]) as api:
            self.assertEqual(release.check_latest(CURRENT, "edhull/predbat-docker", "test-token"), (NEXT, True))
        self.assertEqual(api.call_count, 2)
        # The builder receives a real input before its run title is evaluated.
        self.assertEqual(api.call_args.args, (
            "repos/edhull/predbat-docker/actions/workflows/docker-image.yml/dispatches",
            "test-token",
            {"ref": "main", "inputs": {"predbat_version": NEXT}},
        ))

    def test_unchanged_release_does_not_dispatch_a_build(self):
        with patch.object(release, "github_api", return_value=PUBLISHED) as api:
            self.assertEqual(release.check_latest(NEXT, "edhull/predbat-docker", "test-token"), (NEXT, False))
        api.assert_called_once_with("repos/springfall2008/batpred/releases/latest", "test-token")

    def test_invalid_release_responses_never_dispatch(self):
        invalid = (
            None, [], {"message": "API rate limit exceeded"},
            {**PUBLISHED, "draft": True},
            {**PUBLISHED, "prerelease": True},
            {**PUBLISHED, "tag_name": "null"},
        )
        for response in invalid:
            with self.subTest(response=response), patch.object(release, "github_api", return_value=response) as api:
                with self.assertRaises(ValueError):
                    release.check_latest(CURRENT, "edhull/predbat-docker", "test-token")
                self.assertEqual(api.call_count, 1)

    def test_api_failure_never_dispatches(self):
        with patch.object(release, "github_api", side_effect=URLError("offline")) as api:
            with self.assertRaises(URLError):
                release.check_latest(CURRENT, "edhull/predbat-docker", "test-token")
            self.assertEqual(api.call_count, 1)

    def test_build_validates_the_requested_tag_instead_of_fetching_latest(self):
        with patch.object(release, "github_api", return_value=PUBLISHED) as api:
            self.assertEqual(release.validate_requested(NEXT, CURRENT, "test-token"), (NEXT, True))
        api.assert_called_once_with(f"repos/springfall2008/batpred/releases/tags/{NEXT}", "test-token")

    def test_already_recorded_build_is_skipped_after_queueing(self):
        # Another build may finish between the initial check and this run starting.
        with patch.object(release, "github_api", return_value=PUBLISHED):
            self.assertEqual(release.validate_requested(NEXT, NEXT, "test-token"), (NEXT, False))

    def test_invalid_inputs_are_rejected_before_network_access(self):
        for version in ("", "null", "main", "v10.0.2-beta", "v10.0.2\nshould_build=true", "v10.0.2;echo bad"):
            with self.subTest(version=version), patch.object(release, "github_api") as api:
                with self.assertRaises(ValueError):
                    release.validate_requested(version, CURRENT, "test-token")
                api.assert_not_called()

    def test_mismatched_release_response_is_rejected(self):
        with patch.object(release, "github_api", return_value={**PUBLISHED, "tag_name": CURRENT}):
            with self.assertRaises(ValueError):
                release.validate_requested(NEXT, CURRENT, "test-token")

    def test_dispatch_http_request_and_empty_response(self):
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.return_value = b""
        payload = {"ref": "main", "inputs": {"predbat_version": NEXT}}
        with patch.object(release, "urlopen", return_value=response) as open_request:
            self.assertIsNone(release.github_api("repos/owner/repo/actions/workflows/docker-image.yml/dispatches", "test-token", payload))
        request = open_request.call_args.args[0]
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.full_url, "https://api.github.com/repos/owner/repo/actions/workflows/docker-image.yml/dispatches")
        self.assertEqual(json.loads(request.data), payload)
        self.assertEqual(request.get_header("Authorization"), "Bearer test-token")
        self.assertEqual(open_request.call_args.kwargs["timeout"], 30)

    def test_outputs_and_summary_describe_the_selected_release(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "output"
            summary = Path(directory) / "summary"
            with patch.dict(os.environ, {"GITHUB_OUTPUT": str(output), "GITHUB_STEP_SUMMARY": str(summary)}), redirect_stdout(io.StringIO()):
                release.report(NEXT, True, "check")
            self.assertEqual(output.read_text(), f"predbat_version={NEXT}\nshould_build=true\n")
            self.assertIn(f"Dispatched Build Predbat {NEXT} on main", summary.read_text())


if __name__ == "__main__":
    unittest.main()
