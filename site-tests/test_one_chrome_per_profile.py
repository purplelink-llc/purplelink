"""cdp_tab.may_launch: never a second Chrome on the automation profile. No browser, no network."""
import importlib.util, os, sys, types, unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("cdp_tab_under_test", os.path.join(ROOT, "scripts", "cdp_tab.py"))
cdp = importlib.util.module_from_spec(spec)
with mock.patch.dict(sys.modules, {"websocket": types.ModuleType("websocket")}):
    spec.loader.exec_module(cdp)


class MayLaunch(unittest.TestCase):
    def call(self, answers, in_use):
        return cdp.may_launch(answers=answers, in_use=in_use, sleep=lambda s: None)

    def test_running_browser_is_reused(self):
        self.assertFalse(self.call(lambda: True, lambda: True))

    def test_free_profile_may_launch(self):
        self.assertTrue(self.call(lambda: False, lambda: False))

    def test_hung_browser_refuses_a_second_one(self):
        with self.assertRaises(SystemExit) as e:
            self.call(lambda: False, lambda: True)
        self.assertIn("hung", str(e.exception))

    def test_browser_still_starting_is_waited_for(self):
        replies = iter([False, False, True])
        self.assertFalse(self.call(lambda: next(replies), lambda: True))

    def test_profile_found_by_link_and_by_real_path(self):
        self.assertTrue(cdp.profile_in_use(f"Google Chrome --user-data-dir={cdp.PROFILE} x"))
        self.assertTrue(cdp.profile_in_use(f"Google Chrome --user-data-dir={os.path.realpath(cdp.PROFILE)} x"))
        self.assertFalse(cdp.profile_in_use("Google Chrome --user-data-dir=/tmp/other"))


if __name__ == "__main__":
    unittest.main()
