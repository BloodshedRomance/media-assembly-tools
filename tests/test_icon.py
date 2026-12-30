import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None


@unittest.skipUnless(QApplication, "PySide6 required")
class IconTests(unittest.TestCase):
    def test_every_size_loads(self):
        from assemble_gui import app_icon
        self.app = QApplication.instance() or QApplication([])
        sizes = sorted(size.width() for size in app_icon().availableSizes())
        self.assertEqual(sizes, [16, 22, 32, 48, 64, 128, 256])


if __name__ == "__main__":
    unittest.main()
