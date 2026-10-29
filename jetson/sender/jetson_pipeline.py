"""Pipeline construction without importing platform-specific GStreamer bindings."""


def build_pipeline(args):
    source_mode = "usb-mjpeg" if args.source == "usb" else args.source

    if source_mode == "csi":
        source = (
            "nvarguscamerasrc ! "
            f"video/x-raw(memory:NVMM),width={args.width},height={args.height},"
            f"framerate={args.fps}/1 ! "
        )
    elif source_mode == "usb-mjpeg":
        source = (
            f"v4l2src device={args.device} do-timestamp=true ! "
            f"image/jpeg,width={args.width},height={args.height},"
            f"framerate={args.fps}/1 ! "
            "jpegdec ! "
        )
    else:
        source = (
            f"v4l2src device={args.device} do-timestamp=true ! "
            f"video/x-raw,format={args.raw_format},width={args.width},height={args.height},"
            f"framerate={args.fps}/1 ! "
            "videoconvert ! videoscale ! "
            f"video/x-raw,width={args.width},height={args.height},"
            f"framerate={args.fps}/1,format=I420 ! "
        )

    if args.encoder == "nvv4l2h264enc":
        if source_mode == "csi":
            convert_and_encode = (
                "nvvidconv ! video/x-raw(memory:NVMM),format=NV12 ! "
                f"nvv4l2h264enc bitrate={args.bitrate_kbps * 1000} "
                f"insert-sps-pps=true iframeinterval={args.fps} idrinterval={args.fps} ! "
            )
        else:
            convert_and_encode = (
                "videoconvert ! nvvidconv ! video/x-raw(memory:NVMM),format=NV12 ! "
                f"nvv4l2h264enc bitrate={args.bitrate_kbps * 1000} "
                f"insert-sps-pps=true iframeinterval={args.fps} idrinterval={args.fps} ! "
            )
    else:
        if source_mode == "csi":
            convert_and_encode = "nvvidconv ! video/x-raw,format=I420 ! "
        elif source_mode == "usb-mjpeg":
            convert_and_encode = "videoconvert ! video/x-raw,format=I420 ! "
        else:
            convert_and_encode = ""

        convert_and_encode += (
            f"x264enc tune=zerolatency speed-preset=ultrafast bitrate={args.bitrate_kbps} "
            f"key-int-max={args.fps} ! "
            "video/x-h264,profile=constrained-baseline ! "
        )

    return (
        source
        + convert_and_encode
        + "h264parse config-interval=-1 ! "
        + "rtph264pay pt=96 config-interval=-1 mtu=1200 ! "
        + "application/x-rtp,media=video,encoding-name=H264,payload=96 ! "
        + f"webrtcbin name=sendrecv stun-server={args.stun_server}"
    )
