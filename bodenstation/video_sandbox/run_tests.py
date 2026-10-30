"""Run all sandbox tests and destroy Qt fixtures before Python finalization."""

from pathlib import Path
import sys
import unittest


def main():
    directory = Path(__file__).resolve().parent
    suite = unittest.defaultTestLoader.discover(str(directory), pattern="test_*.py")
    try:
        result = unittest.TextTestRunner(verbosity=1).run(suite)
    finally:
        # Several test classes retain the shared application and closed widgets.
        # PySide item wrappers must be destroyed while Python is still active,
        # rather than in unspecified interpreter-finalization order on macOS.
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None:
            app.shutdown()
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
