from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.ci.run import CIError, detect_package_manager


class PackageManagerDetectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def touch(self, name: str) -> None:
        (self.root / name).touch()

    def test_declared_package_manager_takes_precedence(self) -> None:
        self.touch("package-lock.json")
        self.assertEqual(
            detect_package_manager({"packageManager": "pnpm@10.0.0"}, self.root),
            "pnpm",
        )

    def test_detects_npm_lockfile(self) -> None:
        self.touch("package-lock.json")
        self.assertEqual(detect_package_manager({}, self.root), "npm")

    def test_detects_pnpm_lockfile(self) -> None:
        self.touch("pnpm-lock.yaml")
        self.assertEqual(detect_package_manager({}, self.root), "pnpm")

    def test_rejects_missing_lockfile(self) -> None:
        with self.assertRaises(CIError):
            detect_package_manager({}, self.root)

    def test_rejects_ambiguous_lockfiles(self) -> None:
        self.touch("package-lock.json")
        self.touch("pnpm-lock.yaml")
        with self.assertRaises(CIError):
            detect_package_manager({}, self.root)

    def test_rejects_unknown_package_manager(self) -> None:
        with self.assertRaises(CIError):
            detect_package_manager({"packageManager": "deno@2.0.0"}, self.root)


if __name__ == "__main__":
    unittest.main()
