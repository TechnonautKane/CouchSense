"""DualSense Bluetooth microphone framing adapted from MIT-licensed DSZ.

See THIRD_PARTY_NOTICES.md for source and license.
"""

from threading import Event, Thread
from time import monotonic
from zlib import crc32


SAMPLE_RATE = 48_000
INPUT_REPORT_SIZE = 78
OUTPUT_REPORT_SIZE = 142
OPUS_FRAME_SIZE = 71
FRAME_SAMPLES = 480
HATS = (
    ("up",), ("up", "right"), ("right",), ("down", "right"),
    ("down",), ("down", "left"), ("left",), ("up", "left"),
)
BUTTON_BITS = (
    (("square", 0x10), ("cross", 0x20), ("circle", 0x40), ("triangle", 0x80)),
    (("l1", 0x01), ("r1", 0x02), ("create", 0x10), ("options", 0x20), ("l3", 0x40), ("r3", 0x80)),
    (("ps", 0x01), ("touchpad", 0x02)),
)


def audio_control(sequence: int, recording: bool) -> bytes:
    report = bytearray(OUTPUT_REPORT_SIZE)
    report[:5] = bytes((0x32, (sequence & 0x0F) << 4, 0x91, 0x01, 0x02 | int(recording)))
    report[-4:] = crc32(b"\xA2" + report[:-4]).to_bytes(4, "little")
    return bytes(report)


def _checked_payload(report: bytes) -> bytes | None:
    if len(report) < INPUT_REPORT_SIZE or report[0] != 0x31:
        return None
    payload = report[:INPUT_REPORT_SIZE - 4]
    checksum = int.from_bytes(report[INPUT_REPORT_SIZE - 4:INPUT_REPORT_SIZE], "little")
    if crc32(b"\xA1" + payload) != checksum:
        return None
    return payload


def microphone_packet(report: bytes) -> tuple[int, bytes] | None:
    payload = _checked_payload(report)
    if payload is None or payload[1] & 0x0F != 2:
        return None
    return payload[2], payload[3:3 + OPUS_FRAME_SIZE]


def controller_state(report: bytes, previous: set[str]) -> tuple[dict[str, float], set[str]] | None:
    if report[:1] == b"\x01" and len(report) >= 10:
        sticks, triggers, keys = report[1:5], report[8:10], report[5:8]
    else:
        state = _checked_payload(report)
        if state is None or state[1] & 0x0F not in (0, 1):
            return None
        sticks, triggers, keys = state[2:6], state[6:8], state[9:12]
    axes = {name: (value - 128) / (128 if value < 128 else 127)
            for name, value in zip(("left_x", "left_y", "right_x", "right_y"), sticks)}
    directions = keys[0] & 0x0F
    held = {f"pad:{name}" for name in HATS[directions]} if directions < len(HATS) else set()
    for state, bits in zip(keys, BUTTON_BITS):
        held.update(f"pad:{name}" for name, mask in bits if state & mask)
    for name, value in zip(("pad:l2_button", "pad:r2_button"), triggers):
        if value > (85 if name in previous else 132):
            held.add(name)
    return axes, held


def bluetooth_path() -> bytes | None:
    import hid

    return next((
        item["path"] for item in hid.enumerate(0x054C)
        if item["product_id"] in (0x0CE6, 0x0DF2) and item.get("bus_type") == 2
        and item["usage_page"] == 1 and item["usage"] == 5
    ), None)


class BluetoothMicrophone:
    def __init__(self, path: bytes, receive):
        self.path = path
        self.receive = receive
        self.sequence = 0
        self.stop_event = Event()
        self.worker: Thread | None = None
        self.error: Exception | None = None
        self.frames = 0
        self.state: tuple[float, dict[str, float], set[str]] | None = None

    def _control(self, device, recording: bool) -> None:
        for _ in range(2):
            report = audio_control(self.sequence, recording)
            if device.write(report) < len(report):
                raise OSError("The DualSense did not accept the microphone control report.")
            self.sequence = (self.sequence + 1) & 0x0F

    def start(self) -> None:
        import av
        import hid

        decoder = av.CodecContext.create("opus", "r")
        resample = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
        device = hid.device()
        device.open_path(self.path)
        try:
            self._control(device, True)
            self.worker = Thread(target=self._capture, args=(device, decoder, resample), daemon=True)
            self.worker.start()
        except Exception:
            try:
                self._control(device, False)
            finally:
                device.close()
            raise

    def _capture(self, device, decoder, resample) -> None:
        import av

        previous = None
        buttons: set[str] = set()
        refresh = monotonic() + 1
        try:
            while not self.stop_event.is_set():
                if monotonic() >= refresh:
                    self._control(device, True)
                    refresh = monotonic() + 1
                report = bytes(device.read(INPUT_REPORT_SIZE, timeout_ms=35))
                if not report or self.stop_event.is_set():
                    continue
                if report[0] == 0x01 or (len(report) >= 2 and report[0] == 0x31 and report[1] & 0x0F in (0, 1)):
                    state = controller_state(report, buttons)
                    if state is not None:
                        axes, buttons = state
                        self.state = (monotonic(), axes, buttons)
                    continue
                packet = microphone_packet(report)
                if packet is None:
                    continue
                counter, opus = packet
                if previous is not None:
                    gap = (counter - previous) & 0xFF
                    if gap == 0 or gap > 128:
                        continue
                    if gap > 1:
                        self.receive(bytes(min(gap - 1, 3) * FRAME_SAMPLES * 2))
                previous = counter
                for frame in decoder.decode(av.Packet(opus)):
                    for output in resample.resample(frame):
                        self.receive(output.to_ndarray().tobytes())
                        self.frames += output.samples
        except Exception as exc:
            self.error = exc
        finally:
            try:
                self._control(device, False)
            except OSError as exc:
                if self.error is None:
                    self.error = exc
            finally:
                device.close()

    def close(self) -> None:
        self.stop_event.set()
        if self.worker is not None:
            self.worker.join()
        if self.error is not None:
            raise self.error
