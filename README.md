# CouchSense

Use a PS5 DualSense as a desktop mouse, dictate with Whisper, or type with the controller's on-screen keyboard.

The app runs locally on Windows with Python and a connected DualSense controller. It supports mouse movement and clicks, a controller-driven multi-tap keyboard, English speech transcription, and remappable controller actions.

## Start

Install **64-bit Python 3.10 or newer** from [python.org](https://www.python.org/downloads/windows/), including the Python launcher and Tkinter. Connect to the internet for initial dependency installation and the first Whisper model download.

Connect the DualSense over USB or pair it in **Windows Settings → Bluetooth & devices**. For Bluetooth pairing, hold **PS + Create** until the controller flashes.

Double-click **Start DualSense.cmd** to open the full CouchSense menu. The launcher uses the project's Python environment and installs missing packages on first launch. Click **Open microphone overlay** to switch to the floating microphone. Closing the full menu quits the app.

For mouse-operated dictation, double-click **Start CouchSense Voice.cmd** to start the same app with its microphone overlay open. The floating dot stays on top. Click it to record and click it again to stop. The small round menu button beside it opens the full DualSense menu; the expanded transcript has a Menu button too. Closing the overlay returns to the menu. Edit the transcript directly, or use **Add speech** to record more and append it. **Redo** replaces the text after a successful recording, while **Copy** copies the edited text. Drag the dot to move it. Right-click it to reopen the transcript or open the menu. The expanded panel shows the selected or last-used microphone and offers a microphone selector. Right-click the dot and open **Microphone** to see or change it without expanding the panel. The same selection is shared with controller dictation.

To play a game without CouchSense responding to controller buttons, uncheck **Enable CouchSense controller controls** in the full menu, or right-click the microphone and uncheck it there. The choice is remembered. The microphone overlay and its text tools remain available by mouse. All CouchSense controller actions, including push-to-talk and paste, are paused until you turn the option back on; the game's own controller controls are unaffected by CouchSense.

The transcript panel offers optional proofreading and German translation using a locally installed Qwen model through Ollama. Start Ollama and install a Qwen model to use these buttons. The Luxembourgish button asks Qwen for informal and formal German versions, then translates each into Luxembourgish with a local int8 conversion of Meta's NLLB-200 distilled 600M model. Choose between the two versions in the panel. **NLLB's weights are licensed CC BY-NC 4.0 for non-commercial use** and are separate from this project's MIT license. **Show original** restores the Whisper transcript. Review translations before using them.

Luxembourgish translation prefers NLLB's informal singular alternatives when English explicitly says “you” or “your.” If it cannot identify an informal alternative, the app displays a reminder to check the form of address. Imperatives and ambiguous cases still need review.

On first run the app creates a local `config.json`. It stores your remappings, microphone choice, and optional vocabulary. The file is excluded from Git so those preferences stay on your computer.

## Dictate and paste

1. Select a text field in the app you want to type into. Keep the on-screen keyboard closed.
2. Hold **D-pad ↑** and speak. Release the button when you finish.
3. Read the preview and press **D-pad ↓** or click **Paste** to send it to the focused app. Click **Redo** or hold **D-pad ↑** again to record a replacement. **D-pad →** reopens the preview after you close it.

Whisper runs on this PC, using English-only **Distil-Whisper large v3.5**. It starts with beam search and can try two more decodes on uncertain or repetitive speech. Use **Dictation → Names and terms** to give it vocabulary hints. The model downloads on first use if it isn't cached.

The app keeps audio in memory and records for up to 90 seconds per attempt. Under **Dictation**, choose **DualSense controller** or **Windows default** and click **Save microphone**. For the DualSense, the app uses its Windows microphone endpoint when one is available over USB or through DSZ. It can also read the Bluetooth microphone directly using the capture protocol adapted from [DualSense Zen](https://github.com/MaximumFreak/dsz). The Dictation tab shows the input and processor used. If the controller mic is muted, unmute it on the controller.

The **Voice models** tab selects the Whisper processor (Auto, CPU, or GPU), Qwen processor, Qwen 4B or 1.7B, and the German translator (Qwen or OPUS-MT). GPU means NVIDIA CUDA for Whisper; Auto tries GPU then CPU. Explicit Whisper GPU reports errors instead of silently switching. Ollama's GPU option requests GPU offload; check `ollama ps` for actual placement. OPUS-MT always uses CPU. Install the smaller Qwen with `ollama pull qwen3:1.7b`; OPUS-MT downloads on first use. Changes apply to the next recording or text action.

### Bluetooth microphone in TeamSpeak

The **TeamSpeak mic** tab can run DualSense Zen as a managed helper to expose the controller microphone as a Windows recording device. It uses a separate private profile. Install the USBip driver with the button, accept its administrator prompt, connect the controller over Bluetooth, then click **Start microphone bridge**. Select the Wireless Controller microphone in TeamSpeak. Stop the bridge before closing CouchSense or when it is no longer needed. The helper and pinned driver installer must be in `%LOCALAPPDATA%\CouchSense\DualSenseZen`; download DSZ v0.4.28 and USBip 0.9.8.1 from their official releases if missing. CouchSense checks their SHA-256 before launching them.

The separate **TeamSpeak mute** tab connects to TeamSpeak 6's local Remote Apps API. Approve CouchSense in TeamSpeak, bind CouchSense's key to **Push to Mute** using the timed setup button, and test the binding before enabling automatic mute. CouchSense presses that key while recording and releases it when recording ends, including canceled recordings. It stops recording if the connection is lost. The approval token is saved locally in `%LOCALAPPDATA%\CouchSense\teamspeak-remote-key.txt`; TeamSpeak can revoke the app in its Remote Apps settings. The API does not confirm whether the hotkey was bound, so verify TeamSpeak's mute indicator before relying on it. If TeamSpeak Remote Apps is unavailable, automatic mute blocks recording until you reconnect or turn the option off.

DualSense Zen's bridge also creates a virtual DualSense controller. CouchSense does not hide the physical controller, so games may see two controllers; stop the bridge if controls are duplicated. For CouchSense dictation, select DualSense after the bridge's Windows microphone appears. The bridge is experimental and does not change Windows' default microphone.

For controller dictation, choose **original**, **proofread** English, or **german** output in Voice models. D-pad left cycles the output for the next recording; it can be remapped in Desktop settings. Hold D-pad up to record, wait for the processed preview, and press D-pad down to paste into the focused chat box. Select Say or Party in WoW and send separately. Review the output: processing can change names or meaning. These controls may overlap with game bindings; remap as needed. NLLB translates rather than proofreading and remains in use for the Luxembourgish widget workflow.

### Compact World of Warcraft overlay

While World of Warcraft is the foreground window, tap and release **Create** to open the compact voice panel and start recording. Tap it again to stop; the panel stays open. Open WoW's chat box, then hold **Create** for about a second to paste the finished message with `/p` or `/s`. Review the text and send it yourself. D-pad left selects proofread English or German, and D-pad right selects Party or Say unless remapped. The panel can be dragged with the mouse. Translation or proofreading failures keep the original but disable paste until you record again.

To change any of those buttons, open the CouchSense menu and select the **Game voice** tab. Select an action, click **Change button**, then press the input you want to use. You can remap these even with desktop controller controls switched off. Bindings are saved separately from the desktop and on-screen keyboard controls.

Use the **WoW overlay** tab to preview the two-line panel and choose whether to display CPU, GPU, RAM, and VRAM usage. The first line shows status and system-wide resource readings; the second displays the transcript and scrolls long messages. GPU readings use NVIDIA's `nvidia-smi` and show `--` if unavailable. The separate **Open desktop microphone widget** button still opens the desktop widget.

The game voice overlay works while CouchSense's desktop controller controls are disabled. WoW still receives the controller buttons: CouchSense cannot suppress them, so choose game bindings accordingly. Uncheck **Enable Create voice overlay in World of Warcraft** in the CouchSense menu to disable this feature. The overlay requires a windowed or borderless game display; exclusive fullscreen may hide it. The game must be focused when using its controls.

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

The optional English-to-German model is [OPUS-MT by the Helsinki Language Technology Research Group](https://huggingface.co/Helsinki-NLP/opus-mt-en-de), [INT8 CTranslate2 conversion by rohanksaxena](https://huggingface.co/rohanksaxena/opus-mt-en-de), licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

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
