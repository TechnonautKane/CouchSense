from __future__ import annotations

import io
import os
import queue
import sysconfig
import time
import wave
from pathlib import Path
from threading import Thread

from .dualsense_mic import BluetoothMicrophone, SAMPLE_RATE, bluetooth_path


MICROPHONE_CHOICES = {"windows": "Windows default", "dualsense": "DualSense controller"}


def microphone_choices() -> dict[str, str]:
    """Use stable WASAPI names rather than device indices, which can change on reconnect."""
    choices = MICROPHONE_CHOICES.copy()
    try:
        import sounddevice as sd
        apis = sd.query_hostapis()
        for info in sd.query_devices():
            if info["max_input_channels"] and apis[info["hostapi"]]["name"] == "Windows WASAPI":
                choices["device:" + info["name"]] = info["name"]
    except Exception:
        pass
    return choices


def microphone_label(value: str) -> str:
    if value == "windows":
        try:
            import sounddevice as sd
            return "Windows default: " + sd.query_devices(sd.default.device[0], "input")["name"]
        except Exception:
            return "Windows default (unavailable)"
    return MICROPHONE_CHOICES.get(value, value.removeprefix("device:"))


class Dictation:
    MODEL_NAME = "distil-large-v3.5"
    MAX_SECONDS = 90

    def __init__(self, hotwords: str = "", microphone: str = "windows", device: str = "auto") -> None:
        self.stream = None
        self.model = None
        self.backend: str | None = None
        self.model_path: Path | None = None
        self.hotwords = hotwords
        self.microphone = microphone
        self.teamspeak_mute = None
        self.dualsense_external = False
        self.device = device
        self.microphone_name = ""
        self.working = False
        self.started_at = 0.0
        self.results: queue.SimpleQueue[tuple[str, str]] = queue.SimpleQueue()
        self.chunks: list[bytes] = []
        self.bytes_remaining = 0
        self.sample_rate = 0
        self.channels = 1

    @property
    def recording(self) -> bool:
        return self.stream is not None

    @property
    def bluetooth_stream(self) -> BluetoothMicrophone | None:
        return self.stream if isinstance(self.stream, BluetoothMicrophone) else None

    def start(self) -> None:
        if self.teamspeak_mute:
            self.teamspeak_mute.begin()
        try:
            self._start_capture()
        except Exception:
            if self.teamspeak_mute:
                self.teamspeak_mute.end()
            raise

    def _start_capture(self) -> None:
        import sounddevice as sd

        self.chunks.clear()
        self.channels = 1
        device = self._windows_input(sd)
        if device is None:
            if self.dualsense_external:
                raise OSError("The Bluetooth microphone bridge has not appeared in Windows yet. Check bridge status.")
            path = bluetooth_path()
            if path is None:
                raise OSError("Connect the DualSense by Bluetooth or USB, or choose the Windows default microphone.")
            self.sample_rate = SAMPLE_RATE
            self.microphone_name = "DualSense (Bluetooth)"
            self.bytes_remaining = self.sample_rate * 2 * self.MAX_SECONDS
            stream = BluetoothMicrophone(path, self._append_audio)
            stream.start()
            self.stream = stream
            self.started_at = time.monotonic()
            return

        info = sd.query_devices(device, "input")
        self.sample_rate = int(info["default_samplerate"])
        self.microphone_name = info["name"]
        try:
            sd.check_input_settings(device=device, samplerate=self.sample_rate, channels=1, dtype="int16")
        except sd.PortAudioError:
            self.channels = min(2, info["max_input_channels"])
        self.bytes_remaining = self.sample_rate * self.channels * 2 * self.MAX_SECONDS
        stream = sd.RawInputStream(
            device=device, samplerate=self.sample_rate, channels=self.channels,
            dtype="int16", latency="low", callback=self._receive_audio,
        )
        try:
            stream.start()
        except Exception:
            stream.close()
            raise
        self.stream = stream
        self.started_at = time.monotonic()

    def _windows_input(self, sd) -> int | None:
        if self.microphone == "windows":
            return int(sd.default.device[0])
        apis = sd.query_hostapis()
        if self.microphone.startswith("device:"):
            name = self.microphone.removeprefix("device:")
            for index, info in enumerate(sd.query_devices()):
                if (info["max_input_channels"] and info["name"] == name
                        and apis[info["hostapi"]]["name"] == "Windows WASAPI"):
                    return index
            raise OSError(f"Selected microphone is unavailable: {name}. Choose another microphone.")
        devices = [
            (index, apis[info["hostapi"]]["name"])
            for index, info in enumerate(sd.query_devices())
            if info["max_input_channels"]
            and any(word in info["name"].lower() for word in ("wireless controller", "dualsense"))
        ]
        if not devices:
            return None
        return min(devices, key=lambda dev: "WASAPI" not in dev[1])[0]

    def _receive_audio(self, data, frames, time_info, status) -> None:
        self._append_audio(bytes(data))

    def _append_audio(self, data: bytes) -> None:
        if self.bytes_remaining > 0:
            chunk = data[:self.bytes_remaining]
            self.chunks.append(chunk)
            self.bytes_remaining -= len(chunk)

    def stop(self, *, discard: bool = False) -> bool:
        stream, self.stream = self.stream, None
        if stream is None:
            return False
        try:
            stream.close()
            audio = b"" if discard else b"".join(self.chunks)
        finally:
            self.chunks.clear()
            if self.teamspeak_mute:
                self.teamspeak_mute.end()
        if (
            isinstance(stream, BluetoothMicrophone) and not discard and not stream.frames
            and time.monotonic() - self.started_at > 0.6
        ):
            raise OSError("No audio arrived from the DualSense. Check its mute button and Bluetooth connection.")
        if len(audio) < self.sample_rate * self.channels // 2:  # About 250 ms of 16-bit audio.
            return False
        self.working = True
        Thread(
            target=self._transcribe, args=(audio, self.sample_rate, self.hotwords, self.channels), daemon=True,
        ).start()
        return True

    def _load_model(self, *, try_gpu: bool = True) -> None:
        from faster_whisper import WhisperModel
        from faster_whisper.utils import download_model
        from huggingface_hub.errors import LocalEntryNotFoundError

        if self.model_path is None:
            try:
                cached = Path(download_model(self.MODEL_NAME, local_files_only=True))
            except LocalEntryNotFoundError:
                cached = None
            if cached is None or not all(
                (cached / name).is_file() for name in ("config.json", "model.bin", "tokenizer.json")
            ):
                cached = Path(download_model(self.MODEL_NAME))
            self.model_path = cached

        if try_gpu and self.device != "cpu":
            from ctranslate2 import get_cuda_device_count

            if os.name == "nt":
                # NVIDIA's pip wheels install their DLLs next to the Python packages.
                base = Path(sysconfig.get_path("purelib")) / "nvidia"
                paths = [str(path) for path in base.glob("*/bin") if path.is_dir()]
                if paths:
                    os.environ["PATH"] = os.pathsep.join([*paths, os.environ.get("PATH", "")])
            try:
                if get_cuda_device_count() > 0:
                    self.model = WhisperModel(str(self.model_path), device="cuda", compute_type="int8_float16")
                    self.backend = "NVIDIA GPU"
                    return
            except RuntimeError:
                if self.device == "gpu":
                    raise
            if self.device == "gpu":
                raise RuntimeError("NVIDIA GPU unavailable for Whisper. Choose CPU or Auto.")
        self.model = WhisperModel(str(self.model_path), device="cpu", compute_type="int8", cpu_threads=6)
        self.backend = "CPU"

    def _transcribe(self, audio: bytes, sample_rate: int, hotwords: str = "", channels: int = 1) -> None:
        try:
            if self.model is None:
                self._load_model()
            buffer = io.BytesIO()
            with wave.open(buffer, "wb") as wav:
                wav.setparams((channels, 2, sample_rate, 0, "NONE", "not compressed"))
                wav.writeframes(audio)
            from faster_whisper.audio import decode_audio

            buffer.seek(0)
            samples = decode_audio(buffer)
            retry_on_cpu = False
            try:
                text = self._decode(samples, hotwords)
            except RuntimeError:
                if self.backend != "NVIDIA GPU" or self.device == "gpu":
                    raise
                retry_on_cpu = True
            if retry_on_cpu:
                self.model = None
                self._load_model(try_gpu=False)
                text = self._decode(samples, hotwords)
            self.results.put(("text", text))
        except Exception as exc:
            self.results.put(("error", str(exc)))

    def _decode(self, samples, hotwords: str) -> str:
        # Faster-Whisper reuses the encoded audio when it retries an uncertain segment.
        segments, _ = self.model.transcribe(
            samples, language="en", beam_size=5, best_of=3, temperature=(0.0, 0.2, 0.4),
            log_prob_threshold=-0.8, vad_filter=True, condition_on_previous_text=False,
            hotwords=hotwords or None,
        )
        return " ".join(segment.text.strip() for segment in segments).strip()

    def poll(self) -> tuple[str, str] | None:
        try:
            result = self.results.get_nowait()
        except queue.Empty:
            return None
        self.working = False
        return result
