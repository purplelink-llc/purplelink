import importlib.util
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "crop_fit", Path(__file__).resolve().parents[1] / "video" / "rf-daily" / "crop_fit.py")
crop_fit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(crop_fit)


class FitCrop(unittest.TestCase):
    def test_full_capture_unchanged(self):
        self.assertEqual(crop_fit.fit_crop((110, 160, 860, 1067), 1024, 1730), (110, 160, 860, 1067))

    def test_short_capture_tall_layout_fits_and_keeps_aspect(self):
        x, y, w, h = crop_fit.fit_crop((110, 160, 860, 1067), 1024, 1022)
        self.assertTrue(x >= 0 and y >= 0 and x + w <= 1024 and y + h <= 1022)
        self.assertAlmostEqual(w / h, 860 / 1067, delta=0.005)
        self.assertEqual((w % 2, h % 2), (0, 0))

    def test_short_capture_strip_layout_slides_y_only(self):
        self.assertEqual(crop_fit.fit_crop((110, 200, 860, 987), 1024, 1022), (110, 35, 860, 987))


if __name__ == "__main__":
    unittest.main()
