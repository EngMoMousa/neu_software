"""Run every sandbox test module in a fresh process with explicit Qt cleanup."""

import argparse
import gc
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest


RESULT_MARKER = "SANDBOX_TEST_RESULT "


def run_module(name):
    suite = unittest.defaultTestLoader.loadTestsFromName(name)
    try:
        result = unittest.TextTestRunner(verbosity=1).run(suite)
        print(RESULT_MARKER+json.dumps(dict(tests=result.testsRun,failures=len(result.failures),
            errors=len(result.errors),skipped=len(result.skipped))),flush=True)
    finally:
        # Fixture-owned native widgets do not survive into other modules.
        # Cleanup failures remain fatal and are checked by the parent process.
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None:
            for widget in list(app.topLevelWidgets()):
                widget.close()
                widget.deleteLater()
            app.processEvents()
            gc.collect()
            app.processEvents()
            app.shutdown()
    return 0 if result.wasSuccessful() else 1


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--module",help=argparse.SUPPRESS)
    options=parser.parse_args()
    if options.module:
        return run_module(options.module)
    directory=Path(__file__).resolve().parent
    totals=dict(tests=0,failures=0,errors=0,skipped=0)
    failed=[]
    modules=sorted(directory.glob("test_*.py"))
    for path in modules:
        print("Pruefe "+path.stem,flush=True)
        completed=subprocess.run([sys.executable,"-X","faulthandler",str(Path(__file__).resolve()),"--module",path.stem],
            cwd=directory,env=dict(os.environ,QT_QPA_PLATFORM="offscreen"),capture_output=True,text=True)
        results=[]
        for line in completed.stdout.splitlines():
            if line.startswith(RESULT_MARKER):
                results.append(json.loads(line[len(RESULT_MARKER):]))
        if len(results)==1:
            for key in totals:totals[key]+=results[0][key]
        if completed.returncode or len(results)!=1 or results[0]["failures"] or results[0]["errors"]:
            failed.append(path.stem)
            print(completed.stdout+completed.stderr,flush=True)
    print(json.dumps(dict(**totals,modules=len(modules),failed_modules=failed),indent=2),flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
