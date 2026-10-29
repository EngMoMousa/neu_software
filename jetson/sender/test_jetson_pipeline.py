"""Check source and codec constraints without requiring Jetson/GStreamer on CI."""

import unittest
from types import SimpleNamespace

from jetson_pipeline import build_pipeline


class JetsonPipelineTests(unittest.TestCase):
    def build(self, **overrides):
        values = dict(source="usb-raw", device="/dev/video0", raw_format="YUY2", width=640,
                      height=480, fps=30, bitrate_kbps=1200, encoder="x264enc",
                      stun_server="stun://stun.l.google.com:19302")
        return build_pipeline(SimpleNamespace(**dict(values, **overrides)))

    def test_raw_camera_format_is_constrained_before_conversion(self):
        pipeline = self.build()
        self.assertIn("v4l2src device=/dev/video0 do-timestamp=true ! video/x-raw,format=YUY2,width=640,height=480,framerate=30/1 ! videoconvert", pipeline)
        self.assertNotIn("jpegdec", pipeline)
        self.assertIn("format=I420 ! x264enc", pipeline)

    def test_cpu_encoder_is_restricted_to_browser_compatible_h264_profile(self):
        pipeline = self.build()
        self.assertIn("bitrate=1200", pipeline)
        self.assertIn("profile=constrained-baseline ! h264parse", pipeline)
        self.assertIn("rtph264pay pt=96", pipeline)
        self.assertIn("webrtcbin name=sendrecv", pipeline)

    def test_mjpeg_alias_retains_decode_before_encode(self):
        self.assertEqual(self.build(source="usb"), self.build(source="usb-mjpeg"))
        self.assertIn("jpegdec ! videoconvert", self.build(source="usb"))

    def test_csi_and_hardware_paths_keep_nvmm_conversion(self):
        for source in ("csi", "usb-raw", "usb-mjpeg"):
            with self.subTest(source=source):
                pipeline = self.build(source=source, encoder="nvv4l2h264enc")
                self.assertIn("video/x-raw(memory:NVMM),format=NV12", pipeline)
                self.assertIn("bitrate=1200000", pipeline)
                self.assertNotIn("x264enc", pipeline)


if __name__ == "__main__":
    unittest.main()
