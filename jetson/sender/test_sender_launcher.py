"""A downloaded Git checkout must use its own sender, not an older Mac copy."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class SenderLauncherTests(unittest.TestCase):
    def test_checkout_launcher_uses_adjacent_sources_without_downloading(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "project"
            project.mkdir()
            source = Path(__file__).with_name("start_browser_stream.sh")
            shutil.copy2(source, project / source.name)
            for name in ("jetson_sender.py", "jetson_pipeline.py"):
                (project / name).write_text("# local checkout fixture\n")
            binaries = root / "bin"
            binaries.mkdir()
            fixtures = {
                "python3": '#!/bin/sh\nif [ "$#" -eq 0 ] || [ "$1" = "-" ]; then cat >/dev/null; exit 0; fi\nprintf "%s\\n" "$*" >> "$LAUNCHER_TEST_LOG"\n',
                "curl": '#!/bin/sh\necho "Unexpected remote source download" >&2\nexit 99\n',
                "gst-inspect-1.0": '#!/bin/sh\nexit 0\n',
                "gst-launch-1.0": '#!/bin/sh\necho "GStreamer fixture"\n',
            }
            for name, content in fixtures.items():
                path = binaries / name
                path.write_text(content)
                path.chmod(0o755)
            log = root / "invocations.log"
            result = subprocess.run(["/bin/bash", str(project / source.name)],
                env=dict(os.environ, PATH=str(binaries)+os.pathsep+os.environ["PATH"], LAUNCHER_TEST_LOG=str(log)),
                text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("lokaler Projektstand", result.stdout)
            invocations = log.read_text().splitlines()
            self.assertEqual(len(invocations), 2)
            self.assertTrue(all(str(project / "jetson_sender.py") in row for row in invocations))
            self.assertIn("--check-pipeline", invocations[0])
            self.assertNotIn("--check-pipeline", invocations[1])
            self.assertTrue((project / "jetson_sender.py").exists())


if __name__ == "__main__":
    unittest.main()
