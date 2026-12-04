"""Boot supervisor tests without systemd, privileges, camera or GStreamer."""

import ast
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest

from autostart_sender import ConnectionState, SenderSupervisor, parse_ground_ips
from install_autostart import service_text


class AutostartTests(unittest.TestCase):
    def test_connected_ice_is_not_reset_by_legacy_peer_new_state(self):
        state = ConnectionState(10., 60.)
        state.line("Answer accepted.")
        self.assertFalse(state.connected)
        state.line("ICE state: <enum GST_WEBRTC_ICE_CONNECTION_STATE_CONNECTED>")
        state.line("Peer connection state: <enum GST_WEBRTC_PEER_CONNECTION_STATE_NEW>")
        self.assertTrue(state.connected)
        self.assertIsNone(state.retry_reason(10000.))

    def test_missing_receiver_times_out_even_if_signaling_is_running(self):
        state = ConnectionState(10., 60.)
        state.line("Registered as: pcA")
        state.line("WebRTC: lokales Angebot erstellt; sende SDP.")
        self.assertIsNone(state.retry_reason(69.))
        self.assertIsNotNone(state.retry_reason(70.))

    def test_disconnection_and_gstreamer_errors_trigger_retry(self):
        for line in ("ICE state: DISCONNECTED", "ICE state: FAILED", "ICE state: CLOSED",
                     "Peer connection state: FAILED", "GStreamer error: camera unplugged"):
            state = ConnectionState(0., 60.)
            state.line("ICE state: CONNECTED")
            state.line(line)
            self.assertIsNotNone(state.retry_reason(1.), line)

    def test_child_timeout_kills_process_group_and_releases_stdout(self):
        with tempfile.TemporaryDirectory() as directory:
            child = Path(directory) / "idle.py"
            child.write_text("import time\nprint('Registered as: pcA',flush=True)\ntime.sleep(30)\n")
            supervisor = SenderSupervisor(directory, command=[sys.executable, str(child)], connect_timeout=.15)
            started = time.monotonic()
            reason = supervisor.run_once()
            self.assertIn("Zeitlimit", reason)
            self.assertLess(time.monotonic() - started, 3.)
            self.assertIsNone(supervisor.child)

    def test_retry_later_receiver_then_disconnect_then_connect_again(self):
        with tempfile.TemporaryDirectory() as directory:
            child = Path(directory) / "fake_sender.py"
            child.write_text('''import os,time
from pathlib import Path
p=Path("attempts")
n=int(p.read_text())+1 if p.exists() else 1
p.write_text(str(n))
assert os.environ["RECEIVER_ID"]=="pcB-direct"
assert os.environ["GROUND_IP"]=="100.89.99.65"
if n==1: print("Registered as: pcA",flush=True)
if n==2:
 print("ICE state: CONNECTED",flush=True)
 print("Peer connection state: NEW",flush=True)
 print("ICE state: DISCONNECTED",flush=True)
if n>=3: print("ICE state: CONNECTED",flush=True)
time.sleep(30)
''')
            stop = threading.Event()
            supervisor = SenderSupervisor(directory, stop=stop, command=[sys.executable, str(child)],
                connect_timeout=.2, retry_seconds=.03, probe=lambda: True, camera_ready=lambda: True)
            thread = threading.Thread(target=supervisor.run)
            thread.start()
            try:
                deadline = time.monotonic() + 4
                while supervisor.attempts < 3 and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertEqual(supervisor.attempts, 3)
                time.sleep(.4)
                self.assertEqual(supervisor.attempts, 3, "Healthy sender must stay running.")
            finally:
                stop.set(); thread.join(3)
            self.assertFalse(thread.is_alive())
            self.assertIsNone(supervisor.child)

    def test_waiting_for_network_or_camera_never_opens_camera_process(self):
        for camera, network in ((False, True), (True, False)):
            stop = threading.Event()
            supervisor = SenderSupervisor(Path(__file__).parent, stop=stop, retry_seconds=.02,
                camera_ready=lambda: camera, probe=lambda: network,
                command=["nonexistent-command-must-never-run"])
            thread = threading.Thread(target=supervisor.run)
            thread.start(); time.sleep(.07); stop.set(); thread.join(1)
            self.assertEqual(supervisor.attempts, 0)
            self.assertFalse(thread.is_alive())

    def test_stop_terminates_native_descendant_even_when_shell_exits_first(self):
        with tempfile.TemporaryDirectory() as directory:
            descendant = "import signal,time;signal.signal(signal.SIGTERM,signal.SIG_IGN);time.sleep(30)"
            child = Path(directory) / "parent.py"
            child.write_text("import subprocess,sys,time\nfrom pathlib import Path\n"
                "p=subprocess.Popen([sys.executable,'-c'," + repr(descendant) + "])\n"
                "Path('descendant.pid').write_text(str(p.pid))\n"
                "print('ICE state: CONNECTED',flush=True)\ntime.sleep(30)\n")
            stop = threading.Event()
            supervisor = SenderSupervisor(directory, stop=stop, command=[sys.executable, str(child)])
            thread = threading.Thread(target=supervisor.run_once)
            thread.start()
            pid = None
            try:
                deadline = time.monotonic() + 3
                while not (Path(directory) / "descendant.pid").exists() and time.monotonic() < deadline:
                    time.sleep(.01)
                pid = int((Path(directory) / "descendant.pid").read_text())
                time.sleep(.1); stop.set(); thread.join(3)
                self.assertFalse(thread.is_alive())
                deadline = time.monotonic() + 2
                while time.monotonic() < deadline:
                    result = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], stdout=subprocess.PIPE,
                        universal_newlines=True)
                    if result.returncode or result.stdout.strip().startswith("Z"):
                        break
                    time.sleep(.02)
                else:
                    self.fail("Native descendant survived supervisor stop.")
            finally:
                stop.set(); thread.join(3)
                if pid:
                    try: os.kill(pid, signal.SIGKILL)
                    except ProcessLookupError: pass

    def test_unit_runs_as_user_waits_for_network_and_stops_complete_cgroup(self):
        unit = service_text("/home/mb/Desktop/jetson/sender", "mb")
        for value in ("User=mb", "SupplementaryGroups=video", "tailscaled.service", "Restart=always",
                      "KillMode=control-group", "WantedBy=multi-user.target", "StartLimitIntervalSec=0",
                      "Environment=RECEIVER_ID=pcB-direct", "autostart_sender.py"):
            self.assertIn(value, unit)
        self.assertNotIn("sudo", unit)
        self.assertNotIn("tailscale up", unit)
        self.assertIn("WorkingDirectory=/home/mb/Desktop/jetson/sender\n", unit)
        self.assertNotIn('WorkingDirectory="', unit)
        for invalid in ("root", "mb\nExecStart=evil"):
            with self.assertRaises(ValueError): service_text("/tmp/sender", invalid)

    def test_unit_escapes_paths_and_print_only_does_not_require_privileges(self):
        unit = service_text('/home/mb/path % $value "quoted"', "mb")
        self.assertIn("%%", unit)
        self.assertIn("$$value", unit)
        self.assertIn('\\"quoted\\"', unit)
        self.assertIn('WorkingDirectory=/home/mb/path %% $value "quoted"\n', unit)
        result = subprocess.run([sys.executable, str(Path(__file__).with_name("install_autostart.py")),
            "--print-unit", "--user", "mb"], stdout=subprocess.PIPE, universal_newlines=True)
        self.assertEqual(result.returncode, 0)
        self.assertIn("ExecStart=/usr/bin/python3", result.stdout)

    def test_second_supervisor_is_refused_and_first_stops_on_sigterm(self):
        import select
        with tempfile.TemporaryDirectory() as directory:
            for name in ("start_browser_stream.sh", "jetson_sender.py", "jetson_pipeline.py"):
                (Path(directory) / name).write_text("")
            command = [sys.executable, str(Path(__file__).with_name("autostart_sender.py")),
                       "--directory", directory, "--ground-ip", "127.0.0.1"]
            first = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            try:
                self.assertTrue(select.select([first.stdout], [], [], 5)[0])
                first.stdout.readline()
                second = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    universal_newlines=True, timeout=5)
                self.assertEqual(second.returncode, 2)
                self.assertIn("läuft bereits", second.stderr)
                first.terminate(); first.wait(timeout=5)
                self.assertEqual(first.returncode, 0)
            finally:
                if first.poll() is None:
                    first.kill(); first.wait()
                first.stdout.close(); first.stderr.close()

    def test_multiple_ground_ips_selects_active_station_and_switches_automatically(self):
        self.assertEqual(parse_ground_ips("100.1.2.3, 100.4.5.6, 100.1.2.3"), ["100.1.2.3", "100.4.5.6"])
        with self.assertRaises(ValueError):
            parse_ground_ips(" , ")
        with tempfile.TemporaryDirectory() as directory:
            child = Path(directory) / "multi_sender.py"
            child.write_text('''import os,time
from pathlib import Path
log = Path("seen_ips.txt")
existing = log.read_text().splitlines() if log.exists() else []
existing.append(os.environ["GROUND_IP"])
log.write_text("\\n".join(existing) + "\\n")
print("ICE state: CONNECTED", flush=True)
if len(existing) == 1:
    print("ICE state: DISCONNECTED", flush=True)
time.sleep(30)
''')
            active_host = ["100.10.0.2"]
            def fake_probe_host(host):
                return host == active_host[0]
            stop = threading.Event()
            supervisor = SenderSupervisor(
                directory,
                ground_ip="100.10.0.1,100.10.0.2",
                stop=stop,
                command=[sys.executable, str(child)],
                connect_timeout=.2,
                retry_seconds=.03,
                probe_host=fake_probe_host,
                camera_ready=lambda: True,
            )
            thread = threading.Thread(target=supervisor.run)
            thread.start()
            try:
                seen_file = Path(directory) / "seen_ips.txt"
                deadline = time.monotonic() + 3
                while not (seen_file.exists() and "100.10.0.2" in seen_file.read_text()) and time.monotonic() < deadline:
                    time.sleep(.02)
                # Now switch active ground station from 100.10.0.2 to 100.10.0.1
                active_host[0] = "100.10.0.1"
                deadline = time.monotonic() + 3
                while not (seen_file.exists() and len(seen_file.read_text().splitlines()) >= 2) and time.monotonic() < deadline:
                    time.sleep(.02)
                seen = seen_file.read_text().splitlines()
                self.assertEqual(seen[0], "100.10.0.2")
                self.assertEqual(seen[1], "100.10.0.1")
            finally:
                stop.set(); thread.join(3)
            self.assertFalse(thread.is_alive())

    def test_new_boot_files_are_python36_syntax_compatible(self):
        for name in ("autostart_sender.py", "install_autostart.py"):
            source = Path(__file__).with_name(name).read_text()
            if (3, 8) <= sys.version_info[:2] < (3, 13):
                ast.parse(source, feature_version=(3, 6))
            else:
                ast.parse(source)


if __name__ == "__main__":
    unittest.main()
