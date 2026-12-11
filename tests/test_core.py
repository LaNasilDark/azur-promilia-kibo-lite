import copy
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import load_snapshot, demo_snapshot, bearing_label


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "snapshot.json"
        self.now = time.time()
        self.raw = dict(schemaVersion=1, sessionId="session-a", sequence=3,
                        status="ready", generatedAtUnixMs=None,
                        context=dict(accountToken="account-1", mapId="101"),
                        player=dict(x=0, y=10, z=0), truncated=False,
                        targets=[dict(worldMapId="1", position=dict(x=30, y=14, z=40), consecutiveSamples=2)])

    def write(self, raw=None, age=0, bom=False):
        self.path.write_text(json.dumps(self.raw if raw is None else raw), encoding="utf-8-sig" if bom else "utf-8")
        os.utime(self.path, (self.now - age, self.now - age))
        return load_snapshot(self.path, now=self.now)

    def test_coordinates_and_freshness(self):
        result = self.write(bom=True)
        self.assertEqual(result["status"], "live")
        target = result["targets"][0]
        self.assertEqual(target["distance"], 50)
        self.assertEqual(target["height_delta"], 4)
        self.assertEqual(target["direction"], "����")

    def test_stale_keeps_only_explicitly_old_snapshot(self):
        result = self.write(age=6)
        self.assertEqual(result["status"], "stale")
        self.assertEqual(len(result["targets"]), 1)

    def test_generated_time_prevents_copied_old_data_looking_live(self):
        self.raw["generatedAtUnixMs"] = (self.now - 60) * 1000
        result = self.write()
        self.assertEqual(result["status"], "stale")
        self.assertAlmostEqual(result["updated_at"], self.now - 60)

    def test_old_loading_heartbeat_is_stale(self):
        self.raw["status"] = "map_transition"
        result = self.write(age=60)
        self.assertEqual(result["status"], "stale")
        self.assertEqual(result["targets"], [])

    def test_transition_and_stop_never_show_old_targets(self):
        for state in ("map_transition", "world_unavailable", "context_unavailable", "stopped", "error"):
            with self.subTest(state=state):
                self.raw["status"] = state
                self.assertEqual(self.write()["targets"], [])

    def test_broken_and_missing_do_not_return_cached_data(self):
        self.write()
        self.path.write_text('{"schemaVersion":', encoding="utf-8")
        result = load_snapshot(self.path, now=self.now)
        self.assertEqual(result["status"], "invalid")
        self.assertEqual(result["targets"], [])
        self.path.unlink()
        self.assertEqual(load_snapshot(self.path)["status"], "disconnected")

    def test_context_is_required(self):
        self.raw["context"]["mapId"] = None
        self.assertEqual(self.write()["status"], "invalid")

    def test_context_changes_are_isolated(self):
        first = self.write()
        self.raw["context"] = dict(accountToken="account-2", mapId="102")
        self.raw["targets"] = []
        second = self.write()
        self.assertNotEqual(first["context_key"], second["context_key"])
        self.assertEqual(second["targets"], [])

    def test_invalid_coordinates_and_unstable_target(self):
        for value in (float("nan"), float("inf"), True, "12", 1e12):
            with self.subTest(value=value):
                raw = copy.deepcopy(self.raw)
                raw["targets"][0]["position"]["x"] = value
                self.assertEqual(self.write(raw)["status"], "invalid")
        self.raw["targets"][0]["consecutiveSamples"] = 1
        self.assertEqual(self.write()["status"], "invalid")

    def test_duplicate_and_oversize_lists_rejected(self):
        self.raw["targets"] *= 2
        self.assertEqual(self.write()["status"], "invalid")
        self.raw["targets"] *= 40
        self.assertEqual(self.write()["status"], "invalid")

    def test_missing_player_has_no_invented_distances(self):
        self.raw["player"] = None
        result = self.write()
        self.assertEqual(result["status"], "live")
        self.assertIsNone(result["targets"][0]["distance"])

    def test_empty_valid_snapshot_and_truncation(self):
        self.raw["targets"] = []
        self.raw["truncated"] = True
        result = self.write()
        self.assertEqual(result["status"], "live")
        self.assertTrue(result["truncated"])

    def test_demo_never_claims_live(self):
        self.assertEqual(demo_snapshot()["status"], "demo")
        self.raw["demo"] = True
        self.assertEqual(self.write()["status"], "demo")

    def test_directory_resolution(self):
        self.write()
        self.assertEqual(load_snapshot(self.path.parent, self.now)["status"], "live")

    def test_direction_boundaries(self):
        self.assertEqual([bearing_label(x) for x in (0, 90, 180, 270, 359)], ["��", "��", "��", "��", "��"])

    def test_future_clock_and_invalid_schema(self):
        self.assertEqual(self.write(age=-60)["status"], "invalid")
        self.raw["schemaVersion"] = 2
        self.assertEqual(self.write()["status"], "invalid")


if __name__ == "__main__":
    unittest.main()
