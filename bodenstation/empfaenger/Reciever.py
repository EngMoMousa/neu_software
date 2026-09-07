import asyncio
import errno
import json
import os
import threading
import sys
from pathlib import Path
from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtCore import Signal,QThread, QObject
from PySide6.QtGui import QImage, QPixmap
from ui_form import Ui_Widget

import websockets

try:
    import gi
except ModuleNotFoundError as exc:
    raise SystemExit(
        "PyGObject/GStreamer Python-Bindings fehlen: Modul 'gi' wurde nicht gefunden.\n"
        "Diese Abhaengigkeit kommt nicht aus pip. Installiere GStreamer/PyGObject systemweit "
        "oder starte die Bodenstation unter Linux."
    ) from exc

import numpy
import cv2
gi.require_version("Gst", "1.0")
gi.require_version("GstSdp", "1.0")
gi.require_version("GstWebRTC", "1.0")
from gi.repository import Gst, GstSdp, GstWebRTC, GLib

#Yolo
try:
    from ultralytics import YOLO
except ModuleNotFoundError:
    YOLO = None


BASE_DIR = Path(__file__).resolve().parent

DEFAULT_CONFIG = {
    "signaling_url": "ws://127.0.0.1:8080",
    "receiver_id": "pcB",
    "sender_id": "pcA",
    "stun_server": "stun://stun.l.google.com:19302",
    "yolo_model": "runs/detect/train/weights/best.pt",
}


def load_connection_config():
    config = DEFAULT_CONFIG.copy()
    config_path = BASE_DIR / "connection_config.json"

    if config_path.exists():
        try:
            with config_path.open("r", encoding="utf-8") as config_file:
                file_config = json.load(config_file)
            config.update({k: v for k, v in file_config.items() if v is not None})
        except Exception as exc:
            print(f"connection_config.json konnte nicht gelesen werden: {exc}")

    config["signaling_url"] = os.environ.get("SIGNALING_URL", config["signaling_url"])
    config["receiver_id"] = os.environ.get("RECEIVER_ID", config["receiver_id"])
    config["sender_id"] = os.environ.get("SENDER_ID", config["sender_id"])
    config["stun_server"] = os.environ.get("STUN_SERVER", config["stun_server"])
    config["yolo_model"] = os.environ.get("YOLO_MODEL", config["yolo_model"])
    return config


CONFIG = load_connection_config()


STUN = CONFIG["stun_server"]

verbindungsStatus = ["Getrennt", "Verbunden", "Verbinden ...", "Fehler"]

verb_col = {
        verbindungsStatus[0] : "gray",
        verbindungsStatus[1] : "green",
        verbindungsStatus[2] : "orange",
        verbindungsStatus[3] : "red",

}



PIPELINE_DESC_Demo = f"""
webrtcbin name=sendrecv stun-server=stun://stun.l.google.com:19302
"""
current_status = verbindungsStatus[0]




class Reciever(QObject):
    #Events for Qt Widgets
    connectionChanged = Signal(str)
    frameReady = Signal(object)
    button_disable = Signal(bool)
    logs_added = Signal(str)


    def __init__(self):
        super().__init__()
        print("Anwendung gestartet.", flush=True)

        Gst.init(None)
        #1st Loop --- GLIB LOOP --- #
        self.glib_loop = GLib.MainLoop()
        threading.Thread(target=self.glib_loop.run, daemon=True).start()

        #-----Variables------#
        self.thread = None
        self.loop = None
        self.task = None
        self.isButton_disabled = False
        self.stop_flag_is_set = threading.Event()


        #-------Yolo-----#
        self.trained_model_path = CONFIG["yolo_model"]
        self.yolo = self.load_yolo_model(self.trained_model_path)

        #Configs for Signaling Server and IDs of current Device
        self.WS_URL = CONFIG["signaling_url"]
        self.MY_ID = CONFIG["receiver_id"]
        self.PEER_ID = CONFIG["sender_id"]
        self.ws_variable = None
        #pipeline and WebRtc

        #print(Gst.ElementFactory.find("webrtcbin"))
        self.pipeline = Gst.Pipeline.new()
        self.webrtc = Gst.ElementFactory.make("webrtcbin", "sendrecv")
        if self.pipeline is None or self.webrtc is None:
            raise RuntimeError("GStreamer WebRTC-Plugin fehlt. Bitte gst-plugins-bad/webrtcbin installieren.")
        self.webrtc.set_property("stun-server", STUN)
        self.pipeline.add(self.webrtc)
        #self.pipeline = Gst.parse_launch(PIPELINE_DESC_Demo)
        #self.webrtc = self.pipeline.get_by_name("sendrecv")
        #self.webrtc = self.pipeline
        print("Pipeline erfolgreich erstellt.:", self.pipeline)
        print(self.webrtc)


        self.webrtc.connect("on-ice-candidate", self.on_ice_candidate)
        self.webrtc.connect("pad-added", self.on_incoming_stram)


        #Debug
        self.webrtc.connect("notify::ice-connection-state", self.on_ice_status_change)
        # self.webrtc.connect("notify::ice-connection-state", lambda e, p:
        # print("ICE state:", e.get_property("ice-connection-state"))
        #                     )

        #peer connection status
        # self.webrtc.connect("notify::connection-state", lambda e, p:
        # print("Peer connection state:", e.get_property("connection-state")))

        self.webrtc.connect("notify::connection-state", self.on_peer_connection_change)

    def load_yolo_model(self, model_path):
        if YOLO is None:
            print("Ultralytics/YOLO ist nicht installiert. Video wird ohne Objekterkennung angezeigt.")
            return None

        if not model_path or str(model_path).lower() in {"none", "off", "disabled"}:
            print("YOLO deaktiviert.")
            return None

        model_file = Path(model_path)
        if not model_file.is_absolute():
            model_file = BASE_DIR / model_file

        if not model_file.exists():
            print(f"YOLO-Modell nicht gefunden: {model_file}. Video wird ohne Objekterkennung angezeigt.")
            return None

        try:
            print(f"YOLO-Modell wird geladen: {model_file}")
            return YOLO(str(model_file))
        except Exception as exc:
            print(f"YOLO-Modell konnte nicht geladen werden: {exc}. Video wird ohne Objekterkennung angezeigt.")
            return None

    def on_ice_status_change(self, e, p):
        state = e.get_property("ice-connection-state")
        print("ICE-Status geaendert:", state)
        self.logs_added.emit(f"ICE-Status geaendert: {state}")

    def on_peer_connection_change(self, e, p):
        state = e.get_property("connection-state")
        print("Peer connection state:", state)
        self.logs_added.emit(f"connection-state : {state}")

    #QThread
    def start(self):
        # ----Asyncio Loop ----- #
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)

        self.task = self.loop.create_task(self.main())

        #DEBUG
        self.task.add_done_callback(
            lambda t: print("Main task ended:", t.exception())
        )
        try:
            self.loop.run_forever()
        finally:
            print("Async loop stopping")
            pending = asyncio.all_tasks(self.loop)
            for task in pending:
                task.cancel()
            self.loop.run_until_complete(
                asyncio.gather(
                    *pending, return_exceptions=True
                )
            )
            self.loop.close()
            print("Async loop closed")

    #-----Offer----#
    def handle_offer(self, sdp_text):
        #Empty SDP container
        res, sdpmsg = GstSdp.SDPMessage.new()
        #parse raw sdp text and convert it and fill the sdpmsg with it
        #now sdpmsg contains media lines, codecs, ice infos just like how
        #it is generated in local
        GstSdp.sdp_message_parse_buffer(bytes(sdp_text.encode()), sdpmsg)

        #wrapping it inside webrtcsessiondesc
        # now webrtc can read it
        offer = GstWebRTC.WebRTCSessionDescription.new(
            GstWebRTC.WebRTCSDPType.OFFER,
            sdpmsg
        )

        #this is the remote offer
        #this create the formats and codecs and all of that in pcB webrtc
        print("Remote-Beschreibung wird gesetzt...")
        self.logs_added.emit("Remote-Beschreibung wird gesetzt...")

        self.webrtc.emit("set-remote-description", offer, None)

        print("Remote-Beschreibung erfolgreich gesetzt.")
        self.logs_added.emit("Remote-Beschreibung erfolgreich gesetzt.")

        #create Answer
        promise = Gst.Promise.new_with_change_func(self.on_answer_created, self.webrtc)
        self.webrtc.emit("create-answer", None, promise)
    def on_answer_created(self, promise, element):
        promise.wait()
        reply = promise.get_reply()

        if not reply:
            print("Fehler: Es wurde keine Antwort auf das SDP-Angebot erzeugt.")
            self.logs_added.emit(f"Fehler: Es wurde keine Antwort auf das SDP-Angebot erzeugt.")

            return

        reply = promise.get_reply()

        print("=== PROMISE REPLY RAW ===")
        print(reply)

        if reply:
            print("Structure name:", reply.get_name())

            for i in range(reply.n_fields()):
                field_name = reply.nth_field_name(i)
                value = reply.get_value(field_name)
                print(f"Field {i}: {field_name} -> {value}")




        answer = reply.get_value("answer")
        if not answer:
            print("ERROR: create-answer produced no answer. Reply:",
                  reply.to_string() if hasattr(reply, "to_string") else reply)
            return

        print("Locale-Beschreibung wird gesetzt...")
        self.logs_added.emit("Locale-Beschreibung wird gesetzt...")


        #assign it to local desc
        element.emit("set-local-description", answer, None)
        print("Locale-Beschreibung erfolgreich gesetzt...")
        self.logs_added.emit("Locale-Beschreibung erfolgreich gesetzt...")

        sdp_text = answer.sdp.as_text()
        # asyncio.create_task(self.send_signaling({
        #     "to": "pcA",
        #     "type": "answer",
        #     "sdp": sdp_text
        # }))

        self.loop.call_soon_threadsafe(
            lambda: self.loop.create_task(self.send_signaling({
                "to": self.PEER_ID,
                "type": "answer",
                "sdp": sdp_text
            }))
        )
    #----ICE CANDIDATE----#
    def on_ice_candidate(self, element, mlineindex, candidate):
        # asyncio.create_task(self.send_signaling({
        #     "to": "pcA",
        #     "type": "ice",
        #     "candidate": candidate,
        #     "sdpMLineIndex": mlineindex
        # }))
        print("ICE-Kandidat erzeugt.")
        self.logs_added.emit("ICE-Kandidat erzeugt.")


        self.loop.call_soon_threadsafe(
            lambda: self.loop.create_task(self.send_signaling({
                "to": self.PEER_ID,
                "type": "ice",
                "candidate": candidate,
                "sdpMLineIndex": mlineindex
            }))
        )
    def handle_ice(self, data):
        self.webrtc.emit("add-ice-candidate", data["sdpMLineIndex"], data["candidate"])



    async  def send_signaling(self, msg):
        if self.ws_variable is not None:
            await self.ws_variable.send(json.dumps(msg))
        else:
            print("No ws variable found")
            exit()

    #-----Stream----#
    def on_incoming_stram(self, webrtc, pad):
        caps = pad.get_current_caps()
        print("Neuer eingehender Medienstream erkannt:",
              caps.to_string() if caps else "None")

        # prevent building twice
        if getattr(self, "_built", False):
            return
        self._built = True

        # -------- Elements --------
        queue = Gst.ElementFactory.make("queue", None)
        rtp_caps = Gst.ElementFactory.make("capsfilter", None)
        depay = Gst.ElementFactory.make("rtph264depay", None)
        parse = Gst.ElementFactory.make("h264parse", None)
        dec = Gst.ElementFactory.make("avdec_h264", None)
        conv = Gst.ElementFactory.make("videoconvert", None)
        capsfilter = Gst.ElementFactory.make("capsfilter", None)
        appsink = Gst.ElementFactory.make("appsink", None)

        appsink.set_property("drop", True)
        appsink.set_property("max-buffers", 1)
        appsink.set_property("sync", False)

        # safety check
        for el in (queue, rtp_caps, depay, parse, dec, conv, capsfilter, appsink):
            if el is None:
                print("❌ ERROR: Failed to create element")
                return

        # -------- RTP caps  --------
        rtp_caps.set_property(
            "caps",
            Gst.Caps.from_string(
                "application/x-rtp,media=video,encoding-name=H264,payload=96"
            )
        )

        # -------- Convert to BGR for OpenCV --------
        capsfilter.set_property(
            "caps",
            Gst.Caps.from_string("video/x-raw,format=BGR")
        )

        # -------- appsink setup --------
        appsink.set_property("emit-signals", True)
        appsink.set_property("sync", False)
        appsink.set_property("max-buffers", 1)
        appsink.set_property("drop", True)
        appsink.connect("new-sample", self.on_new_sample)

        # -------- Wird zu Pipeline addiert --------
        for el in (queue, rtp_caps, depay, parse, dec, conv, capsfilter, appsink):
            self.pipeline.add(el)
            el.sync_state_with_parent()

        # -------- Verbindung incoming pad --------
        if pad.link(queue.get_static_pad("sink")) != Gst.PadLinkReturn.OK:
            print("❌ ERROR: pad -> queue failed")
            return

        # -------- Verbindung full chain --------
        if not queue.link(rtp_caps):
            print("❌ ERROR: queue -> rtp_caps")
            return

        if not rtp_caps.link(depay):
            print("❌ ERROR: rtp_caps -> depay")
            return

        if not depay.link(parse):
            print("❌ ERROR: depay -> parse")
            return

        if not parse.link(dec):
            print("❌ ERROR: parse -> decoder")
            return

        if not dec.link(conv):
            print("❌ ERROR: decoder -> convert")
            return

        if not conv.link(capsfilter):
            print("❌ ERROR: convert -> capsfilter")
            return

        if not capsfilter.link(appsink):
            print("❌ ERROR: capsfilter -> appsink")
            return

        print("✅ Receiver pipeline linked: RTP → H264 → BGR → appsink")


    def on_new_sample(self, sink):
        print("Neues Videoframe empfangen.")
        simple = sink.emit("pull-sample")

        if not simple:
            return Gst.FlowReturn.OK

        buf = simple.get_buffer()
        caps = simple.get_caps()

        #GEt frames dimensions
        structure = caps.get_structure(0)
        width = structure.get_value("width")
        height = structure.get_value("height")

        print("Caps:", caps.to_string())
        print("Buffer size:", buf.get_size())
        print("Expected size:", width * height * 3)

        success, map_info = buf.map(Gst.MapFlags.READ)
        if not success:
            return Gst.FlowReturn.OK

        #convert raw frames to numpy array for opencv
        #frame = numpy.frombuffer(map_info.data, dtype=numpy.uint8)
        #BGR
        #frame = frame.reshape((height, width, 3)).copy()
        frame = numpy.ndarray(
            (height, width, 3),
            buffer=map_info.data,
            dtype=numpy.uint8
        ).copy()
        buf.unmap(map_info)

        #for QT image
        #height, width, channel = frame.shape
        #bytes_per_line = 3 * width
        #q_image = QImage(
        #        frame.data,
        #        width,
        #        height,
        #        bytes_per_line,
        #        QImage.Format_BGR888
        #)

        #pixmap = QPixmap.fromImage(q_image)

        #---Yolo Detections ---#
        if self.yolo is not None:
            try:
                results = self.yolo(frame, conf=0.25)
                annotated_frame = results[0].plot()
            except Exception as exc:
                print(f"YOLO-Fehler: {exc}. Video wird ohne Objekterkennung fortgesetzt.")
                self.logs_added.emit(f"YOLO-Fehler: {exc}")
                self.yolo = None
                annotated_frame = frame.copy()
        else:
            annotated_frame = frame.copy()

        #self.frameReady.emit(frame)

        # ---now we edit with open cv here --- #
        cv2.putText(annotated_frame, "Live",
                    (50, 60),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    1.0,
                    (0, 255, 0),
                    2)
        #cv2.imshow("Frame", frame)
        #cv2.waitKey(1)
        #TODO
        #RUN YOLO, or DETECT OBJECTS ....
        self.frameReady.emit(annotated_frame)
        return Gst.FlowReturn.OK
    def on_incoming_stram_old(self, webrtc, pad):
        print("Incoming stream pad caps:", pad.get_current_caps().to_string())

        decodebin = Gst.ElementFactory.make("decodebin")
        self.pipeline.add(decodebin)
        decodebin.sync_state_with_parent()

        pad.link(decodebin.get_static_pad("sink"))
        decodebin.connect("pad-added", self.on_decodebin_pad_added)
    def on_decodebin_pad_added(self,decodebin, pad):
        sink = Gst.ElementFactory.make("autovideosink")
        sink.set_property("sync", False)
        self.pipeline.add(sink)
        sink.sync_state_with_parent()
        pad.link(sink.get_static_pad("sink"))



    #-------Controllers-------#
    def Shutdown(self):
        print("Verbindung wird beendet..")
        self.logs_added.emit("Verbindung wird beendet..")

        self.stop_flag_is_set.set()

        # if self.webrtc:
        #     try:
        #         self.webrtc.set_state(Gst.State.NULL)
        #     except:
        #         print("webrtc : setting state to NULL failed")
        #         pass
        if self.pipeline:
            try:
                self.pipeline.set_state(Gst.State.NULL)
            except:
                print("Pipeline : setting state to NULL failed")
                pass
        try:
            if self.ws_variable:
                future = asyncio.run_coroutine_threadsafe(
                    self.ws_variable.close(), self.loop
                )
                future.result(timeout=3)
                print("WebSocket-Verbindung erfolgreich geschlossen.")
                self.logs_added.emit("WebSocket-Verbindung erfolgreich geschlossen.")

        except Exception as e:
            print("WS close failed : ", e)

        if self.task:
            print("Task canceled")
            self.task.cancel()

        if self.loop and self.loop.is_running():
            self.loop.call_soon_threadsafe(self.loop.stop)



        try:
            self.glib_loop.quit()
        except:
            pass






        #self.current_status = verbindungsStatus[0]
        self.connectionChanged.emit(verbindungsStatus[0])
        print("Anwendungskomponente ordnungsgemäß beendet.")
        self.logs_added.emit("Anwendungskomponente ordnungsgemäß beendet.")

    async def connect_peers(self):
        async with websockets.connect(self.WS_URL) as ws:
            # this pc connected to signaling server

            #Debug
            print(f"Mit Signalisierungsserver verbunden (ID:{self.MY_ID})")
            self.logs_added.emit(f"Mit Signalisierungsserver verbunden (ID:{self.MY_ID})")

            self.ws_variable = ws

            # Sending info that we are connected
            self.connectionChanged.emit(verbindungsStatus[2])

            # Register
            register_msg = {"type": "register", "id": self.MY_ID}
            print("Registrierung beim Signalisierungsserver wird durchgeführt...")
            self.logs_added.emit("Registrierung beim Signalisierungsserver wird durchgeführt...")

            await ws.send(json.dumps(register_msg))
            print("Registrierung erfolgreich gesendet.")
            self.logs_added.emit("Registrierung erfolgreich gesendet.")

            caps = Gst.Caps.from_string(
                "application/x-rtp,media=video,encoding-name=H264,payload=96"
            )

            self.webrtc.emit(
                "add-transceiver",
                GstWebRTC.WebRTCRTPTransceiverDirection.RECVONLY,
                caps
            )

            await asyncio.sleep(1)
            # Magic kicks off (Offer, ICE, Streaming)
            ret = self.pipeline.set_state(Gst.State.PLAYING)

            print("Pipeline state change result:", ret)
            self.logs_added.emit(f"Pipeline state change result: {ret}")


            await asyncio.sleep(1)
            self.button_disable.emit(False)
            self.connectionChanged.emit(verbindungsStatus[1])


            async for msg in ws:
                if self.stop_flag_is_set.is_set():
                    break

                data = json.loads(msg)

                if data["type"] == "offer":
                    print("SDP-Angebot empfangen.")
                    self.logs_added.emit("SDP-Angebot empfangen.")
                    self.handle_offer(data["sdp"])

                elif data["type"] == "ice":
                    print("Ice Candidate empfangen!")
                    self.logs_added.emit("Ice Candidate empfangen!")
                    self.handle_ice(data)

                else:
                    print("Unknown Data Type received : ", data)

    async def main(self):
        connection_try = 0
        waiting_time = 5

        while not self.stop_flag_is_set.is_set():
            try:
                await self.connect_peers()

            except (ConnectionRefusedError, OSError) as e:
                #Signaling server offline
                if e.errno == errno.ECONNREFUSED:
                    print("[Fehler 111] Verbindung zum Signalisierungsserver  konnte nicht hergestellt werden.")
                    self.logs_added.emit(f"[Fehler 111] Verbindung zum Signalisierungsserver  konnte nicht hergestellt werden.")
                    await asyncio.sleep(1)
                    self.button_disable.emit(False)
                    break

                #Timeout
                if waiting_time > 10:
                    print("Connection refused :", e, " Please check your internet connection and try again")
                    self.logs_added.emit(f"Connection refused : {e} Please check your internet connection and try again")
                    await asyncio.sleep(1)
                    self.button_disable.emit(False)
                    break

                print(f"Verbindung fehlgeschlagen: {e}")
                self.logs_added.emit(f"Verbindung fehlgeschlagen: {e}")
                print(f"Neuer Verbindungsversuch in {waiting_time} Sekunden...")
                self.logs_added.emit(f"Neuer Verbindungsversuch in {waiting_time} Sekunden...")

                await asyncio.sleep(waiting_time)
                waiting_time = waiting_time *2
            except Exception as e:
                print(type(e))
                print("Error : ", e)
                self.logs_added.emit(f"Type : {type(e)}, Error : {e}")







from PySide6.QtUiTools import QUiLoader
from PySide6.QtCore import QFile,Qt
from PySide6.QtWidgets import QLabel, QPushButton,QGraphicsScene ,QGraphicsView, QCheckBox, QListWidget, QListWidgetItem




class Widget(QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)


        #Variables
        self.current_status = verbindungsStatus[0]


        loader = QUiLoader()
        file = QFile(str(BASE_DIR / "form.ui"))
        file.open(QFile.ReadOnly)
        self.ui = loader.load(file,self)
        file.close()

        #Window
       # self.setFixedSize(1500,1000)
        #self.setFixedSize(1303,595)
        self.setFixedSize(1303,800)
        #Widgets

        label:QWidget = self.ui.findChild(QWidget, "verbindungs_status")
        label.setText(verbindungsStatus[0])
        self.connect_button:QPushButton = self.ui.findChild(QPushButton, "connect")
        self.record_button:QPushButton = self.ui.findChild(QPushButton, "record_button")
        self.stop_record_button:QPushButton = self.ui.findChild(QPushButton, "stop_record_button")
        self.video_view:QGraphicsView = self.ui.findChild(QGraphicsView, "video")
        self.video_view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.video_view.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.video_view.setAlignment(Qt.AlignCenter)

        self.logs_checkbox:QCheckBox = self.ui.findChild(QCheckBox, "logs_checkbox")
        self.logs_checkbox.stateChanged.connect(self.toggle_text_widget)
        self.logs_text:QListWidget = self.ui.findChild(QListWidget, "Logs_list")

        #Default
        self.logs_checkbox.setChecked(False)
        self.logs_text.hide()

        # Recording
        self.out = None
        self.fourcc = cv2.VideoWriter_fourcc(*'XVID')
        # Button
        self.isStarted = False
        # FrameWrite
        self.isRecording = False

        self.wasStarted = False



        #self.video_view.setFixedSize(400, 400)
        self.scene = QGraphicsScene()
        self.video_view.setScene(self.scene)
        self.pixmap_item = self.scene.addPixmap(QPixmap())

        #Event
        self.connect_button.clicked.connect(self.on_connect_button)
        self.record_button.clicked.connect(self.on_record_button)
        self.stop_record_button.clicked.connect(self.on_stop_record_button)

        self.video_view.setFrameShape(QGraphicsView.NoFrame)
        self.video_view.setLineWidth(0)
        self.video_view.setMidLineWidth(0)
        self.video_view.setContentsMargins(0, 0, 0, 0)

        #self.thread.started.connect(self.reciever.start)
        #self.thread.start()

    def on_logs_add(self, text):
        self.logs_text.addItem(QListWidgetItem(text))

        #start the programm - Connect 
    def on_connect_button(self):


        if self.current_status == verbindungsStatus[0]:
            # Reciever starts here
            self.reciever = Reciever()
            self.reciever.logs_added.connect(self.on_logs_add)

            # create new thread every time we reconnect/connect
            self.reciever.thread = QThread()
            self.reciever.moveToThread(self.reciever.thread)
            # Event on Connection change
            self.reciever.connectionChanged.connect(
                self.update_status
            )
            # frames event
            self.reciever.frameReady.connect(self.update_frames)

            self.reciever.thread.started.connect(self.reciever.start)
            self.reciever.thread.start()

            self.reciever.button_disable.connect(self.update_button_status)

            #disable button to avoid misclick
            self.reciever.button_disable.emit(True)

        elif self.current_status == verbindungsStatus[1]:
            # disable button to avoid misclick
            self.reciever.button_disable.emit(True)

            self.reciever.Shutdown()

            if self.reciever.thread.isRunning():
                self.reciever.thread.quit()
                self.reciever.thread.wait()

            self.reciever.deleteLater()
            self.reciever.button_disable.emit(False)
    def on_record_button(self):
        self.isStarted = True
        print("rere")
    def on_stop_record_button(self):
        self.isStarted = False

    def toggle_text_widget(self, state):
            if state:
                self.logs_text.show()
            else:
                self.logs_text.hide()

    def update_status(self, text):
        self.ui.verbindungs_status.setText(text)
        self.ui.verbindungs_status.setStyleSheet(f"color:{verb_col.get(text, 'gray')}")


        if text == verbindungsStatus[1]:
                self.connect_button.setText("Trennen")
                self.connect_button.setStyleSheet(f"background-color:{verb_col[verbindungsStatus[3]]}")
                self.current_status = verbindungsStatus[1]

        if text == verbindungsStatus[0]:
                self.connect_button.setText("Verbinden")
                self.connect_button.setStyleSheet(f"background-color:{verb_col[verbindungsStatus[1]]}")
                self.current_status = verbindungsStatus[0]
    def update_button_status(self, is_disable):
        self.connect_button.setDisabled(is_disable)




    def update_frames_alt(self, frame):



        #test

        height, width, channel = frame.shape

        frame = cv2.resize(frame, (640, 360), interpolation=cv2.INTER_AREA)

        if self.isStarted and not self.wasStarted:
            self.out = cv2.VideoWriter("Output.avi", self.fourcc, 20.0, (640, 360))
            self.isRecording = True
            print("Aufnahme gestartet")

        elif not self.isStarted  and  self.wasStarted :
            print("Aufnahme gestoppt")
            self.isRecording = False
            self.out.release()
            self.out = None

        if self.isRecording and self.out is not None:
            self.out.write(frame)

        self.wasStarted = self.isStarted



        bytes_per_line = 3 * 640

        q_image = QImage(
                frame.data,
                640,
                360,
                bytes_per_line,
                QImage.Format_BGR888
            ).copy()

        pixmap = QPixmap.fromImage(q_image)

        self.pixmap_item.setPixmap(pixmap)

        # height, width, channel = frame.shape
        # #print("Frame size:", width, "x", height)

        # bytes_per_line = 3 * width

        # q_image = QImage(
        #         frame.data,
        #         width,
        #         height,
        #         bytes_per_line,
        #         QImage.Format_BGR888
        #     ).copy()

        # pixmap = QPixmap.fromImage(q_image)

        # #SCALE,the output video to be as big as the viewport

        # #QT Scale it instead
        # # scaled_pixmap = pixmap.scaled(
        # #         self.video_view.width(),
        # #         self.video_view.height(),
        # #         Qt.KeepAspectRatio,
        # #         Qt.SmoothTransformation
        # # )

        # self.pixmap_item.setPixmap(pixmap)
        # if not hasattr(self, "_fitted"):
        #     self.video_view.fitInView(self.pixmap_item, Qt.KeepAspectRatio)
        #     self._fitted = True

        # print("view size:", self.video_view.width(), self.video_view.height())
        # print("viewport size:", self.video_view.viewport().width(), self.video_view.viewport().height())
        # print("frame shape:", frame.shape)

    def update_frames(self, frame):

        # ---------- resize ----------
        frame = cv2.resize(
            frame,
            (640, 360),
            interpolation=cv2.INTER_LINEAR
        )

        # ---------- FIX CORRUPTION ----------
        frame = numpy.ascontiguousarray(frame)

        # ---------- recording ----------
        if self.isStarted and not self.wasStarted:
            self.out = cv2.VideoWriter(
                "Output.avi",
                self.fourcc,
                20.0,
                (640, 360)
            )

            self.isRecording = True
            print("Aufnahme gestartet")

        elif not self.isStarted and self.wasStarted:
            print("Aufnahme gestoppt")

            self.isRecording = False

            if self.out is not None:
                self.out.release()
                self.out = None

        if self.isRecording and self.out is not None:
            self.out.write(frame)

        self.wasStarted = self.isStarted

        # ---------- OpenCV BGR -> Qt RGB ----------
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

        h, w, ch = rgb_frame.shape
        bytes_per_line = ch * w

        q_image = QImage(
            rgb_frame.data,
            w,
            h,
            bytes_per_line,
            QImage.Format_RGB888
        ).copy()

        pixmap = QPixmap.fromImage(q_image)

        self.pixmap_item.setPixmap(pixmap)





if __name__ == "__main__":
        app = QApplication(sys.argv)
        widget = Widget()
        widget.show()
        #recv = Reciever()

        def on_about_to_quit():
            print("About To Quit ...")
            if widget.out is not None:
                widget.out.release()
            #widget.reciever.Shutdown()
        app.aboutToQuit.connect(on_about_to_quit)
        sys.exit(app.exec())
