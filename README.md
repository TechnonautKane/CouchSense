# DualSense Couch Control for Windows

Use a PS5 DualSense as a desktop mouse, dictate with Whisper, or type with the controller's on-screen keyboard.

The app runs locally on Windows with Python and a connected DualSense controller. It supports mouse movement and clicks, a controller-driven multi-tap keyboard, English speech transcription, and remappable controller actions.

## Start

Install **64-bit Python 3.10 or newer** from [python.org](https://www.python.org/downloads/windows/), including the Python launcher and Tkinter. Connect to the internet for initial dependency installation and the first Whisper model download.

Connect the DualSense over USB or pair it in **Windows Settings → Bluetooth & devices**. For Bluetooth pairing, hold **PS + Create** until the controller flashes.

Double-click **Start DualSense.cmd**. The launcher uses the project's Python environment and installs missing packages on first launch. Keep the settings window open or minimized while you use the controller. Closing it quits the app.

On first run the app creates a local `config.json`. It stores your remappings, microphone choice, and optional vocabulary. The file is excluded from Git so those preferences stay on your computer.

## Dictate and paste

1. Select a text field in the app you want to type into. Keep the on-screen keyboard closed.
2. Hold **D-pad ↑** and speak. Release the button when you finish.
3. Read the preview and press **D-pad ↓** or click **Paste** to send it to the focused app. Click **Redo** or hold **D-pad ↑** again to record a replacement. **D-pad →** reopens the preview after you close it.

Whisper runs on this PC, using English-only **Distil-Whisper large v3.5**. It starts with beam search and can try two more decodes on uncertain or repetitive speech. Use **Dictation → Names and terms** to give it vocabulary hints. The model downloads on first use if it isn't cached.

The app keeps audio in memory and records for up to 90 seconds per attempt. Under **Dictation**, choose **DualSense controller** or **Windows default** and click **Save microphone**. For the DualSense, the app uses its Windows microphone endpoint when one is available over USB or through DSZ. It can also read the Bluetooth microphone directly using the capture protocol adapted from [DualSense Zen](https://github.com/MaximumFreak/dsz). The Dictation tab shows the input and processor used. If the controller mic is muted, unmute it on the controller.

On a Windows PC with a compatible NVIDIA GPU, install these optional libraries to enable GPU inference. The app otherwise uses the CPU.

```powershell
.\.venv\Scripts\python.exe -m pip install "nvidia-cublas-cu12<13" "nvidia-cudnn-cu12<10" "nvidia-cuda-runtime-cu12<13"
```

## Change controller buttons

Select an action in the **Desktop**, **Phone keypad**, or **Full keyboard** tab, click **Change button**, and press the controller input to assign. **Clear** unassigns the action and **Use default** restores its original binding. If that input is already assigned in the same mode, clear the other action first. Changes take effect immediately and are saved to `config.json`.

| Action | Default |
| --- | --- |
| Move pointer | Left stick, or right stick for precision |
| Scroll | Hold R1 and move the left stick |
| Left / right / middle click | R2 / ○ / △ |
| Delete text (Backspace), on the desktop or with the keyboard open | L2 |
| Drag | Hold □ |
| Open the multi-tap keypad or close the overlay | L1 |
| Switch between multi-tap, predictive, and full keyboard | Create |
| Navigate and select a key on the full keyboard | D-pad and △ |

Use **Pointer speed** in the settings window to adjust each stick and toggle the right stick. Select **Apply pointer settings** to save the new speeds.

## Direct phone keypad

Press the controller input printed on each key.

| | | |
| --- | --- | --- |
| **1** □ · punctuation | **2** × · ABC | **3** ○ · DEF |
| **4** D-pad ← · GHI | **5** D-pad ↑ · JKL | **6** D-pad → · MNO |
| **7** D-pad ↓ · PQRS | **8** R1 · TUV | **9** R2 · WXYZ |

Multi-tap opens first. Tap the same key to cycle its letters. For example, press **6, 6, 6, 5, 5** to preview **ok**. A pause, a different key, or **R3** finishes the current letter. **L2** deletes, **△** adds a space, and **Options** sends Enter.

Press **Create** for predictive mode. Press each letter's button once to see English words from the offline dictionary. **R3** cycles suggestions and **△** accepts the selected word and adds a space. Press **Create** again for the full keyboard, where Shift, Ctrl, Alt, and Win are individual taps.

The settings window lists the active bindings, and the overlay shows its typing shortcuts. Desktop mouse and voice controls pause while the overlay is open. Press L1 to close it and resume desktop controls.

SDL's standard gamepad mapping is used when available. For controllers without one, the app falls back to the original button and axis indices in `input`. Use the remapping window or `debug_controller.py` if that controller reports different indices.

## Attribution

Bluetooth microphone report framing and capture behavior are adapted from [DualSense Zen (DSZ)](https://github.com/MaximumFreak/dsz), an MIT-licensed project by the DSZ contributors. The copyright notice and MIT license are included in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Speech recognition uses [Faster-Whisper](https://github.com/SYSTRAN/faster-whisper) and the English [Distil-Whisper large v3.5 model](https://huggingface.co/distil-whisper/distil-large-v3.5). Predictive keypad suggestions use [wordfreq](https://github.com/rspeer/wordfreq).

## License

This project is available under the [MIT License](LICENSE). Third-party notices are in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Troubleshooting

- If the controller is not detected, reconnect it and check the status in the app. On Bluetooth, other controller software may interfere with access to the microphone.
- If dictation produces no audio, check the selected microphone in the Dictation tab and the controller's mute button. The direct Bluetooth microphone path is experimental and may behave differently across controllers and Bluetooth adapters.
- The first transcription loads the model and can take longer. GPU inference needs a compatible NVIDIA driver and the optional CUDA libraries above.
- The full keyboard currently taps modifier keys individually, so combinations such as Ctrl+C cannot be composed using its modifier keys.

For a terminal launch or an alternate settings file:

```powershell
.\.venv\Scripts\python.exe main.py --config .\config.json
```
