"""Regression cases for the platform checks applied to published manifests."""

import copy
import unittest

from check_manifest import validate


class ManifestTests(unittest.TestCase):
    def setUp(self):
        # Include a provenance entry to exercise BuildKit's usual index layout.
        self.manifest = {"manifests": [{"platform": platform} for platform in (
            {"os": "linux", "architecture": "amd64"},
            {"os": "linux", "architecture": "arm64", "variant": "v8"},
            {"os": "linux", "architecture": "arm", "variant": "v7"},
            {"os": "unknown", "architecture": "unknown"},
        )]}

    def test_supported_platforms_with_attestation(self):
        # Provenance must not be mistaken for an extra runnable platform.
        validate(self.manifest)

    def test_missing_duplicate_and_wrong_arm_variant_are_rejected(self):
        # Mutate separate copies so one invalid case cannot contaminate another.
        missing = copy.deepcopy(self.manifest)
        missing["manifests"].pop(2)
        duplicate = copy.deepcopy(self.manifest)
        duplicate["manifests"].append(duplicate["manifests"][0])
        wrong_arm = copy.deepcopy(self.manifest)
        wrong_arm["manifests"][2]["platform"]["variant"] = "v6"
        for manifest in (missing, duplicate, wrong_arm):
            with self.subTest(manifest=manifest), self.assertRaises(ValueError):
                validate(manifest)

