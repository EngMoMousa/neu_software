import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request
import zipfile

from live_frame_bridge import LatestFrames, start_bridge, validate_browser_report
from live_logging import LiveDiagnostics, diagnostic_hint
from test_live_analysis import payload


def browser_report(**changes):
    report = dict(schema_version=1, stream_id="camera-stream-A", enabled=True, phase="waiting",
        visibility="visible", video_paused=False, webrtc_state="connected", sent=10, errors=0,
        decoded_frames=30, webrtc_frames_decoded=30, last_error=None)
    report.update(changes)
    return report


class StructuredLogTests(unittest.TestCase):
    def test_rotation_export_and_memory_limit_preserve_readable_structured_events(self):
        with tempfile.TemporaryDirectory() as directory:
            log = LiveDiagnostics(Path(directory) / "session.jsonl")
            self.addCleanup(log.close)
            log.handler.maxBytes = 700
            for index in range(1010):
                log.record("TEST", "Ein pruefbares Ereignis", frame_index=index)
            self.assertEqual(len(log.since(0)), 1000)
            target = Path(directory) / "diagnostic.zip"
            log.export(target, {"accepted": 1010})
            with zipfile.ZipFile(target) as archive:
                self.assertEqual(json.loads(archive.read("status.json"))["accepted"], 1010)
                recent = [json.loads(line) for line in archive.read("recent_events.jsonl").splitlines()]
                self.assertEqual(recent[-1]["sequence"], 1010)
                self.assertEqual(len([name for name in archive.namelist() if name.startswith("session/")]), 3)
                self.assertIn("+", recent[-1]["time"])

    def test_repeated_warning_is_rate_limited_while_caller_counters_can_continue(self):
        log = LiveDiagnostics()
        for _ in range(10):
            log.record("SLOW", "Langsam", throttle="slow")
        self.assertEqual(len(log.since(0)), 1)

    def test_browser_report_whitelist_discards_images_and_rejects_invalid_values(self):
        report = validate_browser_report(dict(browser_report(), jpeg="private-image", token="secret"))
        self.assertNotIn("jpeg", report)
        self.assertNotIn("token", report)
        for change in ({"phase": []}, {"errors": float("nan")}, {"enabled": 1}, {"schema_version": True},
                       {"frame_callback_api": []}, {"browser_user_agent": "x"*241}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_browser_report(dict(browser_report(), **change))

    def test_packet_and_codec_metrics_round_trip_without_fabricating_missing_values(self):
        report = validate_browser_report(browser_report(webrtc_bytes_received=1200,
            webrtc_packets_received=3, webrtc_codec="video/H264"))
        self.assertEqual(report["webrtc_packets_received"], 3)
        self.assertIsNone(report["webrtc_frames_received"])
        self.assertEqual(report["webrtc_codec"], "video/H264")

    def test_stall_hint_distinguishes_disabled_browser_error_and_missing_heartbeat(self):
        store = LatestFrames()
        store.browser_report(browser_report())
        self.assertIn("Bildstream stockt", diagnostic_hint(store.status()))
        store.browser_report(dict(browser_report(), last_error="HTTP-Zeitlimit"))
        self.assertIn("HTTP-Zeitlimit", diagnostic_hint(store.status()))
        with patch("live_frame_bridge.time.monotonic", return_value=time.monotonic()+4):
            self.assertIn("Browserdiagnose fehlt", diagnostic_hint(store.status()))
        store.enable(False)
        self.assertIn("Analysefenster angehalten", diagnostic_hint(store.status()))

    def test_diagnostics_from_another_stream_cannot_replace_active_camera_report(self):
        store = LatestFrames()
        store.accept(payload())
        store.browser_report(browser_report(visibility="hidden"))
        store.browser_report(dict(browser_report(), stream_id="other-stream-B"))
        self.assertTrue(store.status()["browser"]["matches_active_stream"])
        self.assertEqual(store.status()["browser"]["visibility"], "hidden")
        self.assertEqual(store.status()["ignored_browser_reports"], 1)
        self.assertTrue(any(event["code"] == "BROWSER_REPORT_IGNORED" for event in store.diagnostics.since(0)))

    def test_embedded_hidden_browser_is_identified_even_if_last_snapshot_was_sending(self):
        store = LatestFrames()
        store.browser_report(browser_report(visibility="hidden", phase="sending",
            browser_user_agent="Mozilla/5.0 Code/1.142.0 Chrome/150.0 Electron/43.7.7"))
        hint = diagnostic_hint(store.status())
        self.assertIn("VS-Code", hint)
        self.assertIn("Browserfenster", hint)
        self.assertNotIn("Safari", hint)
        self.assertNotIn("wartet auf die HTTP-Antwort", hint)


class DiagnosticHttpTests(unittest.TestCase):
    def setUp(self):
        self.store = LatestFrames()
        self.server = start_bridge(self.store, 0)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, data, origin="http://127.0.0.1:8081", path="/diagnostics"):
        request = urllib.request.Request(f"http://127.0.0.1:{self.server.server_port}"+path,
            json.dumps(data).encode(), headers={"Origin": origin, "Content-Type": "application/json"})
        return urllib.request.urlopen(request, timeout=2)

    def test_real_http_diagnostics_still_arrive_while_no_frames_are_sent_and_analysis_is_stopped(self):
        self.store.enable(False)
        with self.request(browser_report()) as response:
            self.assertEqual(response.status, 202)
        self.assertEqual(self.store.status()["accepted"], 0)
        self.assertEqual(self.store.status()["browser"]["decoded_frames"], 30)

    def test_invalid_origin_payload_and_frame_are_logged_with_http_reason(self):
        for data, origin, path in ((browser_report(), "null", "/diagnostics"),
                                   (dict(browser_report(), phase=[]), "http://127.0.0.1:8081", "/diagnostics"),
                                   ([], "http://127.0.0.1:8081", "/frame")):
            with self.assertRaises(urllib.error.HTTPError):
                self.request(data, origin, path)
        self.assertEqual(self.store.status()["rejected"], 3)
        errors = [event for event in self.store.diagnostics.since(0) if event["code"] == "HTTP_REJECT"]
        self.assertEqual(len(errors), 3)
        self.assertEqual(errors[0]["details"]["http_status"], 403)
