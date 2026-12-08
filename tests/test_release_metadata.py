import copy
import unittest

from ci.check_published_image import require_match
from ci.release_metadata import metadata


class ReleaseMetadataTests(unittest.TestCase):
    def environment(self):
        return {
            "GITHUB_REPOSITORY": "Owner/calendar", "GITHUB_SHA": "a" * 40,
            "GITHUB_REF": "refs/heads/main", "GITHUB_RUN_ID": "123", "GITHUB_RUN_ATTEMPT": "1",
            "PUBLISHED_IMAGE": "ghcr.io/owner/zjuical@sha256:" + "b" * 64,
        }

    def test_release_binds_image_to_actual_source_run(self):
        result = metadata(self.environment())
        self.assertEqual(result["source"]["run_id"], 123)
        self.assertEqual(result["source"]["repository"], "Owner/calendar")
        self.assertEqual(result["source"]["commit"], "a" * 40)

    def test_mutable_or_foreign_images_and_forged_run_identity_are_rejected(self):
        for key, value in [
            ("PUBLISHED_IMAGE", "ghcr.io/owner/zjuical:latest"),
            ("PUBLISHED_IMAGE", "ghcr.io/other/zjuical@sha256:" + "b" * 64),
            ("PUBLISHED_IMAGE", "ghcr.io/owner/zjuical@sha256:" + "b" * 64 + "\n"),
            ("GITHUB_SHA", "main"), ("GITHUB_RUN_ID", "0"),
            ("GITHUB_RUN_ATTEMPT", "1\n"), ("GITHUB_REF", "refs/pull/1/merge"),
        ]:
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                metadata({**self.environment(), key: value})

    def test_publication_must_preserve_tested_files_and_runtime(self):
        tested = {"Architecture": "amd64", "Os": "linux", "RootFS": {"Layers": ["tested-layer"]},
                  "Config": {"User": "10001:10001", "Cmd": ["python", "-m", "server"]}}
        require_match(tested, copy.deepcopy(tested))
        changed = copy.deepcopy(tested)
        changed["RootFS"]["Layers"] = ["unverified-layer"]
        with self.assertRaises(ValueError):
            require_match(tested, changed)
        changed = copy.deepcopy(tested)
        changed["Config"]["User"] = "0:0"
        with self.assertRaises(ValueError):
            require_match(tested, changed)
