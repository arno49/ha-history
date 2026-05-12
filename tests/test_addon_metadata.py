from __future__ import annotations

from pathlib import Path
import unittest
import yaml


class AddonMetadataTests(unittest.TestCase):
    def test_apparmor_profile_exists(self) -> None:
        profile = Path("apparmor.txt")
        self.assertTrue(profile.exists())
        content = profile.read_text(encoding="utf-8")
        self.assertIn("profile ha_history_export", content)
        self.assertIn("/opt/venv/bin/python cx -> ha_history_export_python", content)

    def test_config_references_custom_apparmor(self) -> None:
        config = yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8"))
        self.assertEqual(config["apparmor"], "ha_history_export")
        self.assertEqual(config["version"], "1.0.0")
        self.assertEqual(config["stage"], "stable")

    def test_changelog_exists(self) -> None:
        self.assertTrue(Path("CHANGELOG.md").exists())


if __name__ == "__main__":
    unittest.main()
