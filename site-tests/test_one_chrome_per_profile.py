"""cdp_tab.may_launch: never a second Chrome on the automation profile. No browser, no network.
recover_hung: a hung one is cleared, and nothing else is ever signalled."""
import importlib.util, os, signal, subprocess, sys, tempfile, time, types, unittest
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

    def test_hung_browser_goes_to_recovery(self):
        got = cdp.may_launch(answers=lambda: False, in_use=lambda: True, sleep=lambda s: None, recover=lambda: "recovered")
        self.assertEqual(got, "recovered")

    def test_browser_still_starting_is_waited_for(self):
        replies = iter([False, False, True])
        self.assertFalse(self.call(lambda: next(replies), lambda: True))

    def test_profile_found_by_link_and_by_real_path(self):
        self.assertTrue(cdp.profile_in_use(f"Google Chrome --user-data-dir={cdp.PROFILE} x"))
        self.assertTrue(cdp.profile_in_use(f"Google Chrome --user-data-dir={os.path.realpath(cdp.PROFILE)} x"))
        self.assertFalse(cdp.profile_in_use("Google Chrome --user-data-dir=/tmp/other"))

    def test_a_command_that_only_mentions_the_profile_is_not_chrome(self):
        arg = f"--user-data-dir={cdp.PROFILE}"
        self.assertFalse(cdp.profile_in_use(f"/bin/zsh -c ps | grep -q -- '{arg} '"))
        self.assertFalse(cdp.profile_in_use(f"python3 x.py {arg} y"))
        self.assertFalse(cdp.profile_in_use(f"{cdp.CHROME} {arg}-other about:blank"))
        self.assertTrue(cdp.profile_in_use(f"{cdp.CHROME} --remote-debugging-port=9340 {arg}"))


OLD = "Wed Dec 23 05:11:05 2026"


class Recovery(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        for name in ("RECOVERY_LOG", "RECOVERY_LOCK"):
            p = mock.patch.object(cdp, name, os.path.join(d.name, name))
            p.start()
            self.addCleanup(p.stop)

    def recover(self, answers=lambda: False, stops=True, started=OLD):
        self.stopped = 0
        held = [True]

        def stop():
            self.stopped += 1
            held[0] = not stops
        return cdp.recover_hung(answers=answers, in_use=lambda: held[0], find=lambda: [(1, started, "x")], stop=stop,
                                sleep=lambda s: None)

    def test_hung_is_stopped_and_the_profile_is_free(self):
        self.assertTrue(self.recover())
        self.assertEqual(self.stopped, 1)

    def test_slow_browser_that_answers_late_is_left_alone(self):
        replies = iter([False] * 11 + [True])
        self.assertFalse(self.recover(answers=lambda: next(replies)))
        self.assertEqual(self.stopped, 0)

    def test_new_browser_is_left_alone(self):
        with self.assertRaises(SystemExit):
            self.recover(started=time.strftime("%a %b %d %H:%M:%S %Y"))
        self.assertEqual(self.stopped, 0)

    def test_unkillable_browser_says_restart(self):
        with self.assertRaises(SystemExit) as e:
            self.recover(stops=False)
        self.assertIn("Restart the Mac", str(e.exception))

    def test_daily_cap(self):
        for _ in range(cdp.MAX_RECOVERIES_A_DAY):
            self.recover()
        with self.assertRaises(SystemExit):
            self.recover()
        self.assertEqual(self.stopped, 0)

    def test_only_the_main_automation_chrome_is_found(self):
        me = f"--user-data-dir={cdp.PROFILE}"
        rows = [f"  10 {OLD} {cdp.CHROME} --remote-debugging-port=9340 {me} about:blank",
                f"  11 {OLD} {cdp.CHROME}",
                f"  12 {OLD} {cdp.CHROME} --user-data-dir=/tmp/other",
                f"  13 {OLD} /Applications/Google Chrome.app/Contents/Frameworks/x/Helper --type=gpu-process {me}",
                f"  14 {OLD} /bin/zsh -c kill {me}"]
        self.assertEqual([p[0] for p in cdp.browsers("\n".join(rows))], [10])

    def test_reused_pid_is_not_signalled(self):
        lists = iter([[(10, OLD, "a")]] + [[(10, "Thu Dec 24 09:00:00 2026", "b")]] * 9)
        kill = mock.Mock()
        self.assertTrue(cdp.stop_browsers(find=lambda: next(lists), kill=kill, sleep=lambda s: None))
        kill.assert_not_called()

    def _real_process(self, code):
        p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE)
        self.addCleanup(p.stdout.close)
        self.addCleanup(lambda: p.poll() is None and p.kill())
        p.stdout.readline()
        self.assertTrue(cdp.stop_browsers(find=lambda: [] if p.poll() is not None else [(p.pid, OLD, "x")],
                                          sleep=lambda s: time.sleep(0.05), grace=20))
        return p.returncode

    def test_real_process_that_ignores_a_quit_is_force_quit(self):
        code = "import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print(1, flush=True); time.sleep(60)"
        self.assertEqual(self._real_process(code), -signal.SIGKILL)

    def test_real_process_that_quits_is_never_force_quit(self):
        self.assertEqual(self._real_process("import time; print(1, flush=True); time.sleep(60)"), -signal.SIGTERM)


if __name__ == "__main__":
    unittest.main()
