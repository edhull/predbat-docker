"""Offline regression tests for the startup code shipped in the images."""

from contextlib import ExitStack, redirect_stdout
import io
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
STARTUPS = sorted((ROOT / "predbat/rootfs").rglob("startup.py"))
# Fixed regression data exercises release selection; Renovate should not change it.
STABLE_TAG = "v10.0.2"
PRERELEASE_TAG = "v99.0.0-beta"


class StartupTests(unittest.TestCase):
    def execute(self, path, *, configured=False, releases=None, network_error=None, invalid_json=False):
        # Supply a fake requests module so the suite needs no network or packages.
        response = Mock()
        response.json.return_value = releases
        if invalid_json:
            response.json.side_effect = json.JSONDecodeError("invalid JSON", "!", 0)
        requests = SimpleNamespace(
            get=Mock(return_value=response, side_effect=network_error),
            exceptions=SimpleNamespace(JSONDecodeError=json.JSONDecodeError),
        )
        code = compile(path.read_text(), str(path), "exec")
        with ExitStack() as stack:
            # Replace filesystem, download, process, and sleep effects before exec.
            stack.enter_context(patch.dict("sys.modules", {"requests": requests}))
            stack.enter_context(patch("os.path.exists", side_effect=lambda name: name == "/config" or (configured and name == "/config/apps.yaml")))
            system = stack.enter_context(patch("os.system", return_value=0))
            stack.enter_context(patch("os.makedirs"))
            stack.enter_context(patch("shutil.unpack_archive"))
            download = stack.enter_context(patch("urllib.request.urlretrieve"))
            sleep = stack.enter_context(patch("time.sleep"))
            stack.enter_context(redirect_stdout(io.StringIO()))
            exit_code = None
            try:
                exec(code, {"__name__": "__main__"})
            except SystemExit as error:
                exit_code = error.code
        return requests, system, download, sleep, exit_code

    def test_existing_config_avoids_downloads_and_starts_predbat(self):
        # Check every shipped startup variant honors an existing user config.
        for path in STARTUPS:
            with self.subTest(path=path):
                requests, system, download, _, exit_code = self.execute(path, configured=True)
                self.assertIsNone(exit_code)
                requests.get.assert_not_called()
                download.assert_not_called()
                self.assertEqual(system.call_count, 1)
                self.assertIn("python3", system.call_args.args[0])
                self.assertIn("hass.py", system.call_args.args[0])

    def test_download_selects_stable_release_and_skips_prereleases(self):
        for path in STARTUPS:
            with self.subTest(path=path):
                _, system, download, _, exit_code = self.execute(path, releases=[
                    # Put the prerelease first to prove it is deliberately skipped.
                    {"tag_name": PRERELEASE_TAG, "prerelease": True},
                    {"tag_name": STABLE_TAG, "prerelease": False},
                ])
                self.assertIsNone(exit_code)
                self.assertEqual(download.call_args.args, (
                    f"https://github.com/springfall2008/batpred/archive/refs/tags/{STABLE_TAG}.zip",
                    f"/config/predbat_{STABLE_TAG}.zip",
                ))
                self.assertIn("hass.py", system.call_args.args[0])

    def test_network_json_and_release_errors_do_not_launch_application(self):
        # Failures should back off and exit without downloading or launching code.
        cases = ({"network_error": RuntimeError("offline")}, {"invalid_json": True}, {"releases": []}, {"releases": {"message": "rate limited"}})
        for path in STARTUPS:
            for case in cases:
                with self.subTest(path=path, case=case):
                    _, system, download, sleep, exit_code = self.execute(path, **case)
                    self.assertEqual(exit_code, 1)
                    system.assert_not_called()
                    download.assert_not_called()
                    sleep.assert_called_once_with(300)


if __name__ == "__main__":
    unittest.main()
