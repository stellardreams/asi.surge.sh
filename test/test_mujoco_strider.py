"""Unit tests for MuJoCo rigid-body adapter and STRIDER-M (#100) plugin (#127)."""

from __future__ import annotations

import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from invention_lab.contracts import load_json_strict, validate_archive, validate_fitness
from invention_lab.environments import load_environment
from invention_lab.mujoco_adapter import MuJoCoPhysicsEvaluator, build_strider_mjcf
from invention_lab.plugins import get_plugin, list_plugins

REPO_ROOT = Path(__file__).resolve().parents[1]


class TestMuJoCoAndStriderM(unittest.TestCase):
    def test_strider_plugin_registered(self) -> None:
        self.assertIn("strider-m-100", list_plugins())
        plugin = get_plugin("strider-m-100")
        self.assertEqual(plugin.invention_id, "strider-m-100")

    def test_mjcf_generation_for_4_and_6_wheels_across_gravities(self) -> None:
        plugin = get_plugin("strider-m-100")
        for pid, variant, expected_g in [
            ("arctic_permafrost", None, "9.80665"),
            ("lunar_martian", "lunar_0.16g", "1.62500"),
            ("lunar_martian", "martian_0.38g", "3.72100"),
        ]:
            env = load_environment(pid, variant=variant)
            for wheel_count in (4, 6):
                genome = plugin.baseline_genome(profile_id=pid, body_preset=env["body_preset"])
                genome["parameters"]["wheel_count"] = wheel_count
                xml_str = build_strider_mjcf(genome, env)
                root = ET.fromstring(xml_str)
                self.assertEqual(root.tag, "mujoco")
                opt = root.find("option")
                self.assertIsNotNone(opt)
                self.assertIn(expected_g, opt.attrib["gravity"])
                motors = root.findall("./actuator/motor")
                self.assertEqual(len(motors), wheel_count)

    def test_mujoco_evaluator_emits_valid_fitness_all_profiles(self) -> None:
        plugin = get_plugin("strider-m-100")
        evaluator = MuJoCoPhysicsEvaluator()
        for pid, variant in [
            ("arctic_permafrost", None),
            ("equatorial_arid", None),
            ("lunar_martian", "lunar_0.16g"),
            ("lunar_martian", "martian_0.38g"),
        ]:
            env = load_environment(pid, variant=variant)
            genome = plugin.baseline_genome(profile_id=pid, body_preset=env["body_preset"])
            fitness = evaluator.evaluate(genome, env, plugin)
            validate_fitness(fitness)
            self.assertEqual(fitness["invention_id"], "strider-m-100")
            self.assertIn("mujoco", fitness["evaluator_backend"])

    def test_strider_static_archive_is_schema_valid(self) -> None:
        archive_path = REPO_ROOT / "lab" / "data" / "strider_m_archive.json"
        self.assertTrue(archive_path.is_file(), f"Missing {archive_path}")
        archive = load_json_strict(archive_path)
        validate_archive(archive)
        self.assertEqual(archive["invention_id"], "strider-m-100")
        for key in ("arctic_permafrost", "equatorial_arid", "lunar_0.16g", "martian_0.38g"):
            self.assertIn(key, archive["profiles"])


if __name__ == "__main__":
    unittest.main()

