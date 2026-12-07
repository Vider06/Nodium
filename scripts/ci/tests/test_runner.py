from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.ci.frontend_checks import package_manager
from scripts.ci.php_checks import version_tuple


class FrontendPackageManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_explicit_manager(self) -> None:
        self.assertEqual(package_manager({"packageManager": "pnpm@10.0.0"}, self.root), "pnpm")

    def test_npm_lock(self) -> None:
        (self.root / "package-lock.json").touch()
        self.assertEqual(package_manager({}, self.root), "npm")

    def test_multiple_lockfiles_are_rejected(self) -> None:
        (self.root / "package-lock.json").touch()
        (self.root / "pnpm-lock.yaml").touch()
        with self.assertRaises(ValueError):
            package_manager({}, self.root)


class PhpSecurityBaselineTests(unittest.TestCase):
    def test_parses_php_version(self) -> None:
        self.assertEqual(version_tuple("8.5.13"), (8, 5, 13))

    def test_rejects_malformed_version(self) -> None:
        with self.assertRaises(ValueError):
            version_tuple("8.5")


if __name__ == "__main__":
    unittest.main()
