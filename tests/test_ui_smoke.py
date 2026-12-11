"""Hidden-window integration checks using the real snapshot reader.

Run with ``python -m unittest discover -s tests``. No game process is accessed.
Tk checks skip when the host has no usable display or Tk installation.
"""

import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    import tkinter as tk
    from ui import KiboViewer
except ImportError:
    tk = None
    KiboViewer = None


@unittest.skipIf(tk is None, "Tkinter is not installed")
class ViewerIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if sys.platform not in ("win32", "darwin") and not os.environ.get("DISPLAY"):
            raise unittest.SkipTest("No DISPLAY is configured for Tk")
        try:
            probe = tk.Tk()
            probe.withdraw()
            probe.destroy()
        except tk.TclError as error:
            raise unittest.SkipTest(f"Tk display is unavailable: {error}") from error

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="kibo-ui-test-")
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "snapshot.json"
        self.raw = dict(
            schemaVersion=1, sessionId="test-session", sequence=3, status="ready",
            generatedAtUnixMs=time.time() * 1000,
            context=dict(accountToken="test-account", mapId="101"),
            player=dict(x=0, y=10, z=0), truncated=False,
            targets=[dict(worldMapId="123", position=dict(x=30, y=14, z=40),
                          consecutiveSamples=2)],
        )
        self.root = tk.Tk()
        self.root.withdraw()
        self.viewer = KiboViewer(self.root, str(self.path))
        self.addCleanup(self.viewer.close)

    def write(self, age=0):
        stamp = time.time() - age
        self.raw["generatedAtUnixMs"] = stamp * 1000
        self.path.write_text(json.dumps(self.raw), encoding="utf-8")
        os.utime(self.path, (stamp, stamp))

    def refresh(self):
        self.viewer.refresh()
        self.root.update_idletasks()

    def radar_text(self):
        return "\n".join(
            self.viewer.canvas.itemcget(item, "text")
            for item in self.viewer.canvas.find_all()
            if self.viewer.canvas.type(item) == "text"
        )

    def row_values(self):
        rows = self.viewer.tree.get_children()
        return [self.viewer.tree.item(row, "values") for row in rows]

    def assert_not_live_label(self):
        self.assertNotIn("ʵʱ����", self.viewer.status_label.cget("text"))

    def test_current_snapshot_and_truncation(self):
        self.raw["truncated"] = True
        self.write()
        self.refresh()
        self.assertFalse(self.viewer.demo.get())
        self.assertEqual(self.viewer.snapshot["status"], "live")
        self.assertIn("ʵʱ����", self.viewer.status_label.cget("text"))
        self.assertEqual(self.row_values()[0][:4], ("123", "50.0", "���� 37��", "+4.0"))
        self.assertIn("�ض�", self.viewer.footer_label.cget("text"))
        self.assertIn("�ض�", self.viewer.count_label.cget("text"))

    def test_demo_toggle_returns_to_real_source(self):
        self.write()
        self.refresh()
        self.viewer.demo.set(True)
        self.viewer._mode_changed()
        self.assertEqual(self.viewer.snapshot["status"], "demo")
        self.assertIn("ģ��", self.viewer.message_label.cget("text"))
        self.assertIn("��ʾ", self.radar_text())
        self.assert_not_live_label()
        self.viewer.demo.set(False)
        self.viewer._mode_changed()
        self.assertEqual(self.viewer.snapshot["status"], "live")
        self.assertEqual(len(self.row_values()), 1)
        self.assertEqual(self.row_values()[0][0], "123")

    def test_pause_freezes_data_and_refresh_checks_age(self):
        self.write()
        self.refresh()
        self.viewer.paused.set(True)
        self.viewer._pause_changed()
        self.raw["targets"][0]["worldMapId"] = "456"
        self.write(age=30)
        self.viewer.refresh()
        self.assertEqual(self.row_values()[0][0], "123")
        self.assertIn("��ͣ", self.viewer.status_label.cget("text"))
        self.assertIn("��ʵʱ", self.radar_text())
        self.assert_not_live_label()
        self.viewer.refresh(manual=True)
        self.assertFalse(self.viewer.paused.get())
        self.assertEqual(self.viewer.snapshot["status"], "stale")
        self.assertEqual(self.row_values()[0][0], "456")
        self.assert_not_live_label()

    def test_missing_player_never_invents_distance_or_radar_position(self):
        self.raw["player"] = None
        self.write()
        self.refresh()
        self.assertEqual(self.row_values()[0][1:4], ("��", "��", "��"))
        self.assertIn("�ȴ��������", self.radar_text())
        target_dots = [item for item in self.viewer.canvas.find_all()
                       if any(tag.startswith("target-") for tag in self.viewer.canvas.gettags(item))]
        self.assertEqual(target_dots, [])
        self.raw["targets"] = []
        self.write()
        self.refresh()
        self.assertIn("�ȴ��������", self.radar_text())

    def test_stale_is_explicit_and_retains_only_marked_cache(self):
        self.write(age=30)
        self.refresh()
        self.assertEqual(self.viewer.snapshot["status"], "stale")
        self.assertIn("����", self.viewer.status_label.cget("text"))
        self.assertIn("����", self.viewer.message_label.cget("text"))
        self.assertIn("����", self.viewer.count_label.cget("text"))
        self.assertIn("����", self.radar_text())
        self.assertEqual(len(self.row_values()), 1)
        self.assert_not_live_label()

    def test_transition_then_invalid_null_and_disconnect_clear_old_targets(self):
        self.write()
        self.refresh()
        self.assertEqual(len(self.row_values()), 1)
        self.raw["status"] = "map_transition"
        self.write()
        self.refresh()
        self.assertEqual(self.viewer.snapshot["status"], "loading")
        self.assertEqual(self.row_values(), [])
        self.assert_not_live_label()
        self.path.write_text("null", encoding="utf-8")
        self.refresh()
        self.assertEqual(self.viewer.snapshot["status"], "invalid")
        self.assertEqual(self.row_values(), [])
        self.assert_not_live_label()
        self.path.unlink()
        self.refresh()
        self.assertEqual(self.viewer.snapshot["status"], "disconnected")
        self.assertEqual(self.row_values(), [])
        self.assert_not_live_label()

    def test_demo_file_is_labelled_even_when_checkbox_is_off(self):
        self.raw["demo"] = True
        self.write()
        self.refresh()
        self.assertFalse(self.viewer.demo.get())
        self.assertEqual(self.viewer.snapshot["status"], "demo")
        self.assertIn("��ʾ", self.viewer.status_label.cget("text"))
        self.assert_not_live_label()

    @unittest.skipUnless(sys.platform == "win32", "Windows-only invisible geometry check")
    def test_default_and_minimum_layout_keep_controls_and_long_path_visible(self):
        callback_errors = []
        self.root.report_callback_exception = lambda *error: callback_errors.append(error)
        self.root.attributes("-alpha", 0.0)
        self.root.attributes("-disabled", True)
        self.viewer.demo.set(True)
        self.viewer._mode_changed()
        self.root.deiconify()
        self.root.update()
        if self.viewer.timer is not None:
            self.root.after_cancel(self.viewer.timer)
            self.viewer.timer = None
        for geometry in ("1180x740", "940x620"):
            with self.subTest(geometry=geometry):
                self.root.geometry(geometry)
                self.root.update()
                self.viewer.footer_label.configure(
                    text="����Դ��F:\\OneDrive_Files\\OneDrive - CUHK-Shenzhen\\onedrive_container"
                    "\\codex_files\\2026-12-12\\qing-wen\\outputs\\KiboLite\\state\\kibo.lite"
                    "\\snapshot.json  ��  ����ѽضϣ�����ʾ�ͻ��˵�ǰ��֪Ŀ�ꡣ"
                )
                self.root.update()
                origin_x, origin_y = self.root.winfo_rootx(), self.root.winfo_rooty()
                pending = list(self.root.winfo_children())
                while pending:
                    widget = pending.pop()
                    pending.extend(widget.winfo_children())
                    if not widget.winfo_ismapped():
                        continue
                    x = widget.winfo_rootx() - origin_x
                    y = widget.winfo_rooty() - origin_y
                    self.assertGreaterEqual(x, 0)
                    self.assertGreaterEqual(y, 0)
                    self.assertLessEqual(x + widget.winfo_width(), self.root.winfo_width())
                    self.assertLessEqual(y + widget.winfo_height(), self.root.winfo_height())
                for label in (self.viewer.message_label, self.viewer.meta_label,
                              self.viewer.detail_label, self.viewer.footer_label):
                    wrap = int(label.cget("wraplength") or 0)
                    self.assertGreater(wrap, 0)
                    self.assertLessEqual(wrap, label.winfo_width())
                self.assertGreater(self.viewer.tree.winfo_height(), 120)
                self.assertGreater(self.viewer.canvas.winfo_height(), 90)
        self.assertEqual(callback_errors, [])


if __name__ == "__main__":
    unittest.main()
