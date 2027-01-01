"""The Chrome Web Store user count: printed on the page until 2026-12-10, only in its data block since."""
import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("traffic_dashboard", ROOT / "scripts/traffic-dashboard/traffic_dashboard.py")
td = importlib.util.module_from_spec(spec)
spec.loader.exec_module(td)


def page(ext_id, users):
    row = [ext_id, "icon", "Scholar Utility Belt", 4.5, 16, "promo", "text", "site", 1, None, None,
           ["productivity/education", None, 6], 1, 1, users, 1]
    return ("<script>AF_initDataCallback({key: 'ds:1', hash: '1', data:[], sideChannel: {}});</script>"
            "<script>AF_initDataCallback({key: 'ds:0', hash: '2', data:" + json.dumps([row]) + ", sideChannel: {}});</script>")


class CwsUsers(unittest.TestCase):
    def test_old_page(self):
        self.assertEqual(td.cws_users("<div>1,000 users</div>"), "1,000")

    def test_data_block(self):
        self.assertEqual(td.cws_users(page(td.CWS_EXTENSION_ID, 1000)), "1,000")

    def test_another_extension_or_a_changed_row_is_not_a_reading(self):
        self.assertIsNone(td.cws_users(page("someotherextension", 1000)))
        self.assertIsNone(td.cws_users(page(td.CWS_EXTENSION_ID, None)))
        self.assertIsNone(td.cws_users("<html></html>"))


if __name__ == "__main__":
    unittest.main()
