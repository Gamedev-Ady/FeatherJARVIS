# FeatherJARVIS

A lightweight, local-first voice and text assistant for **Fedora KDE Plasma**. FeatherJARVIS combines explicit push-to-talk voice input, a shared text interface, local desktop commands, KDE integrations, and cloud-assisted conversation.

> **Status:** Personal project. The repository does not currently include a dependency lockfile or automated installer. Treat the setup below as a source-based installation guide, and expect to supply the external speech models and KDE appearance assets yourself.

## Features

- **Local-first command routing:** recognised built-in commands are handled locally before general requests are sent to a cloud provider.
- **Push-to-talk:** the microphone is inactive while JARVIS is dormant. Use the configured KDE shortcut to activate and record.
- **Cloud conversation:** Groq is the primary provider and Gemini is the fallback when both API keys are configured.
- **Three protocols:** Study, Programming, and GameDev share one assistant core and change the cloud instruction set and KDE appearance.
- **KDE system tray:** indicates Dormant, Active, Listening, or Speaking; activating the tray item opens the shared text-input window.
- **Text input:** a dark, multiline input window for typed commands and longer messages.
- **Speech and written responses:** Piper TTS, KDE notifications, and a scrollable response viewer for longer answers and code.
- **KDE integration:** KClock timers and alarms, playerctl media controls, Spectacle-based screenshot analysis, and confirmation-based power actions.
- **Local memory and filesystem navigation:** optional saved facts and read-only navigation within the user's home directory.

## Supported environment

The project is developed for **Fedora KDE Plasma on Wayland**. The current source uses Fedora-specific system library paths and KDE 6 utilities; other distributions and desktop environments are not supported by this README.

The project has been used with Python 3.14. The tray module explicitly adds the system Python 3.14 site-packages directory for the system-provided D-Bus and GLib bindings, so use a matching system Python unless you update that implementation.

## Installation

### 1. Install system packages

On Fedora, install the desktop, audio, and integration dependencies:

```bash
sudo dnf install \
  git python3 python3-pip python3-devel python3-tkinter \
  python3-dbus python3-gobject \
  gcc gcc-c++ make cmake \
  pipewire-utils rnnoise \
  playerctl kclock spectacle wl-clipboard \
  kdialog libnotify NetworkManager gtk3 systemd
```

Package names can vary by Fedora release. If DNF cannot find a package, search the Fedora package database for the corresponding executable or library.

The source expects these system components:

| Component | Used for |
|---|---|
| PipeWire utilities (`parec`, `pw-play`) | Microphone capture and audio playback |
| RNNoise shared library (`librnnoise.so.0`) | Noise suppression |
| D-Bus, dbus-python, GLib and PyGObject | KDE tray and KClock integration |
| `busctl` | KClock and system power D-Bus calls |
| `playerctl` | Spotify playback controls |
| KClock | Timers and alarms |
| Spectacle and `wl-paste` | Manual screenshot capture and clipboard import |
| `kdialog` | Power-action confirmation dialogs |
| `notify-send` | Short response notifications |
| NetworkManager (`nmcli`) | Connectivity check before cloud requests |
| GTK launcher (`gtk-launch`) and systemd user scopes | Launching installed desktop applications |

The RNNoise library must be available at the path expected by `core/rnnoise_processor.py` (`/lib64/librnnoise.so.0`). If your system installs it elsewhere, adjust that constant in the source.

### 2. Clone the repository and create a virtual environment

```bash
git clone https://github.com/Gamedev-Ady/JARVIS.git
cd JARVIS

python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
```

### 3. Install Python packages

The repository currently has no `requirements.txt` or pinned dependency set. Install the packages imported by the source:

```bash
python -m pip install \
  numpy scipy onnxruntime webrtcvad \
  groq google-genai piper-tts
```

Install Vosk for the speech-recognition fallback:

```bash
python -m pip install vosk
```

The tray uses the Fedora system D-Bus and GLib Python bindings rather than installing those bindings into the virtual environment. Keep the matching system packages installed.

### 4. Provide the speech assets

Speech models and third-party model binaries are not committed to this repository. The application expects the following files:

| Asset | Expected path | Purpose |
|---|---|---|
| Piper voice model | `models/piper/en_GB-alan-medium.onnx` | Text-to-speech |
| Piper voice config | `models/piper/en_GB-alan-medium.onnx.json` | Piper model configuration |
| whisper.cpp executable | `third_party/whisper.cpp/build/bin/whisper-cli` | Primary speech-to-text |
| Whisper Tiny model | `third_party/whisper.cpp/models/ggml-tiny.bin` | Primary speech-to-text model |
| Vosk English-India model | `models/vosk-model-small-en-in-0.4` | Fallback speech-to-text |

Obtain the Piper `en_GB-alan-medium` voice and its matching JSON configuration from the [Piper voices project](https://github.com/rhasspy/piper). Place both files in `models/piper/`.

Build whisper.cpp from the repository root, then download the Tiny model. These commands create the exact executable and model paths expected by FeatherJARVIS:

```bash
mkdir -p third_party
git clone https://github.com/ggml-org/whisper.cpp.git third_party/whisper.cpp
cd third_party/whisper.cpp
cmake -B build
cmake --build build --config Release -j2
bash ./models/download-ggml-model.sh tiny
cd ../..
```

Afterward, the expected files are `third_party/whisper.cpp/build/bin/whisper-cli` and `third_party/whisper.cpp/models/ggml-tiny.bin`. The checkout is intentionally excluded from Git by `.gitignore`; each user builds it locally. See the upstream [whisper.cpp project](https://github.com/ggml-org/whisper.cpp) for build options and troubleshooting.

The Vosk model is only used if Whisper fails; obtain the matching English-India model from [Vosk models](https://alphacephei.com/vosk/models) and place it at `models/vosk-model-small-en-in-0.4`.

Speaker-authentication assets are not required for the default configuration because `AUTHENTICATION_ENABLED` is `False`. The FBANK matrix is loaded only if speaker feature extraction is invoked.

### 5. Configure cloud providers

Create the local configuration file from the example:

```bash
cp config/.env.example config/.env
```

Edit `config/.env` and add at least one provider key:

```dotenv
GROQ_API_KEY=your_groq_api_key
GEMINI_API_KEY=your_gemini_api_key

GROQ_MODEL=llama-3.3-70b-versatile
GEMINI_MODEL=gemini-2.5-flash
```

- Groq is tried first.
- Gemini is used as a fallback if its key is also configured.
- At least one key is needed for cloud conversation and screenshot analysis.
- Built-in local commands do not require a cloud API key.
- Vision uses the Groq API and the `GROQ_VISION_MODEL` setting; the source default is `qwen/qwen3.8-27b`.

Keep `config/.env` private. It is excluded by `.gitignore`; never commit API keys. If a key is exposed, revoke it with its provider and create a replacement.

### 6. Install the KDE appearance profiles

Protocol initialization applies the `JARVIS-GameDev` KDE color scheme at startup. Switching protocols expects these KDE color schemes to exist:

- `JARVIS-Study`
- `JARVIS-Programming`
- `JARVIS-GameDev`

These theme files are not included in this repository; the project does not create or install them automatically. Each scheme must be available to KDE under its exact name. To install a downloaded scheme file, place the corresponding files here:

```bash
mkdir -p ~/.local/share/color-schemes
# Copy JARVIS-Study.colors, JARVIS-Programming.colors,
# and JARVIS-GameDev.colors into this directory.
```

The filenames should be `JARVIS-Study.colors`, `JARVIS-Programming.colors`, and `JARVIS-GameDev.colors`, and each file must define a valid KDE color scheme. Alternatively, use **System Settings → Colors & Themes → Colors → Get New…** to find/install schemes, or create the three schemes yourself and save them with those names. Confirm that KDE can apply all three before starting FeatherJARVIS; `JARVIS-GameDev` is applied during startup. The source changes the color scheme and accent color; it does not generate the scheme files.

Protocol wallpapers are optional. If supplied, place them in `~/Pictures/JARVIS/Wallpapers/` using one of these names: `study`, `programming`, or `gamedev` with a PNG, JPG, JPEG, or WEBP extension. Create that folder yourself if needed; no empty wallpaper folder or wallpaper images are included in the repository.

### 7. Launch FeatherJARVIS

From the repository directory, with the virtual environment active:

```bash
python core/jarvis.py
```

The process stays running in the background of the terminal session. Keep it running while using the global shortcuts. Press Ctrl+C in the launching terminal to stop it.

The repository does not currently provide a systemd user service or desktop autostart entry. Configure those separately if you want JARVIS to start automatically at login.

## First use

1. Start FeatherJARVIS with `python core/jarvis.py`.
2. Confirm that the KDE tray item appears.
3. Press **Ctrl+Space** to activate JARVIS and begin push-to-talk recording.
4. Press **Ctrl+Space** again to submit the recording.
5. Alternatively, activate the tray item to open the text-input window. Submit typed text with the Submit button or **Ctrl+Enter**.
6. JARVIS returns to dormancy after 60 seconds without interaction.

The microphone is not continuously active while JARVIS is dormant.

## Keyboard shortcuts

The shortcuts are configured in KDE System Settings and are not installed automatically by the repository.

| Shortcut | Action |
|---|---|
| **Ctrl+Space** | Activate JARVIS / start or stop push-to-talk recording |
| **Ctrl+Alt+Shift+Space** | Interrupt JARVIS speech and enter its interruption flow |

The text-input window also accepts **Ctrl+Enter** to submit the current message.

To configure or change the global shortcuts, open **System Settings → Keyboard → Shortcuts** and assign the relevant shortcut to the corresponding local launcher script:

- Activation: `core/activate.py`
- Speech interruption: `core/interrupt.py`

Use the absolute path to the repository's Python interpreter and script when creating KDE custom shortcuts. For example, the activation command is:

```bash
/home/USER/JARVIS/.venv/bin/python /home/USER/JARVIS/core/activate.py
```

Replace `/home/USER` with your actual home-directory path. The interruption shortcut uses the same form with `core/interrupt.py`.

## Built-in commands

Built-in commands are handled locally before a request is sent to a cloud model. The examples below are supported command patterns; phrase recognition is based on the local dispatcher and is not an unrestricted natural-language parser.

### Applications

Ask JARVIS to open, launch, start, or run an installed desktop application:

```text
Open Firefox
Launch Godot
Open my browser
Open the file manager
Start Konsole
Open System Settings
```

Application discovery reads installed desktop-entry files. Common aliases include:

| Say | Application |
|---|---|
| `browser`, `my browser`, `fire fox` | Firefox |
| `calculator` | KCalc |
| `godot` | Godot Engine |
| `code`, `code editor` | Visual Studio Code |
| `music player` | Elisa |
| `file manager`, `files` | Dolphin |
| `terminal` | Konsole |
| `settings`, `system settings` | System Settings |
| `pdf reader` | Okular |
| `archive manager` | Ark |
| `screenshot tool` | Spectacle |
| `paint` | KolourPaint |
| `system monitor` | System Monitor |

Other installed applications can be found by their desktop-entry name, generic name, or keywords. Spotify uses the project's configured performance launcher and therefore requires that launcher to be installed and executable.

### Date, time and system information

| Example | Result |
|---|---|
| `What time is it?` | Local date and time |
| `What is today's date?` | Current date |
| `What is my battery status?` | Battery percentage and status, when a battery is detected |
| `What is my CPU usage?` | Approximate CPU usage |
| `How much RAM am I using?` | Used and total memory |
| `How much disk space do I have?` | Home filesystem usage and free space |
| `Show running processes` | Process count and five highest resident-memory processes |
| `How long has my system been running?` | System uptime |
| `What is my system status?` | Memory usage and uptime |

Battery information is unavailable on systems without a detected battery.

### Spotify

Spotify controls use `playerctl` and require a running, controllable Spotify player:

```text
Pause Spotify
Resume music
Next song
Previous track
What's playing?

Enable shuffle
Disable shuffle
Toggle shuffle
Shuffle status

Repeat this song
Repeat playlist
Turn repeat off
Repeat status
```

These commands control playback and repeat/shuffle state. They do not search for tracks, manage playlists, or require Spotify Premium.

### Timers

Timers are created and managed through KDE KClock:

```text
Set a timer for 5 minutes
Set a timer for 30 seconds
Show my timers
Cancel timer
```

Durations accept seconds, minutes, or hours, from 1 second to 7 days. If more than one timer exists, JARVIS asks you to choose which one to remove in KClock rather than guessing.

### Alarms and reminders

Alarms are created and managed through KDE KClock:

```text
Set an alarm for 7 AM
Set an alarm for 6:30 PM
Remind me to study at 6 PM
Set an alarm for 8 AM on weekdays
Set an alarm for 9 AM on weekends
Show my alarms
Cancel my study alarm
```

A named alarm can be cancelled by its name. If the requested name does not identify exactly one alarm, JARVIS asks you to identify it rather than removing an arbitrary alarm.

### Local memory

```text
Remember that my project uses Godot
What do you remember?
Show memories
Forget my project uses Godot
Remove from memory [specific fact]
```

Memories are stored locally at `~/.local/share/jarvis/memory.json`. The memory directory is created with restrictive permissions. Passwords, API keys, private keys, and recovery codes are rejected. Deletion requires a specific matching memory; ambiguous requests do not clear everything.

### Filesystem navigation

Filesystem commands operate within the user's home directory and are read-only:

```text
Where am I?
List files
Show hidden files
Navigate to Downloads
Go up
Go back
Find jarvis.py
Search for configuration
Open result 1
Reveal it
```

Search results can be revealed in Dolphin. Hidden entries require explicit requests. Access to protected locations such as `.ssh`, `.gnupg`, `.aws`, `.azure`, `.kube`, and `.pki` is blocked. Search is bounded and displays a limited number of results.

### Protocols

```text
Activate Study Protocol
Activate Programming Protocol
Activate GameDev Protocol
```

Only one protocol is active at a time. GameDev is selected at startup.

| Protocol | Intended use |
|---|---|
| **Study** | Concept explanations and learning support |
| **Programming** | Software development, debugging, and code assistance |
| **GameDev** | Godot research, documentation explanations, and debugging guidance |

Protocols reuse the same JARVIS core; they do not launch separate assistant processes. Study and Programming show the shared text-input window. GameDev hides it. Each protocol applies its corresponding KDE color scheme. Optional matching wallpapers can also be applied.

### Vision

```text
Activate Vision
What's on my screen?
```

Vision opens Spectacle and a JARVIS window. Capture or edit the screenshot in Spectacle, copy it, return to the Vision window, and press **Ctrl+V**. Review the preview and question, then explicitly approve the upload. The image is sent to Groq for analysis only after confirmation. Cancelling clears the local image buffer without uploading it.

Vision requires Spectacle, `wl-paste`, a Groq API key, and a compatible vision model.

### Power actions

```text
Suspend computer
Shut down
Restart computer
Log out
```

Every power action opens a KDE confirmation dialog. Selecting **No** or closing/cancelling the dialog leaves the session unchanged. If the confirmation dialog cannot be displayed, the action is not performed.

### Restarting JARVIS

```text
Restart JARVIS
Refresh JARVIS
```

These request a JARVIS process restart; they are not computer restart commands.

## Cloud conversation and local routing

The request router follows this order:

1. Try the built-in local command handlers.
2. If no local command matches, check network connectivity.
3. Send the request to Groq, then Gemini if configured and Groq fails.
4. Validate any cloud-requested application launch against locally discovered applications. Cloud responses cannot execute arbitrary shell commands.

Local commands such as timers, alarms, system information, Spotify controls, filesystem navigation, and protocol switching do not need a cloud model. General questions and protocol-assisted explanations do.

## Data and privacy notes

- API credentials belong in the ignored `config/.env` file.
- Saved memories are stored locally in `~/.local/share/jarvis/memory.json`.
- The filesystem helper is read-only and restricted to the home directory, with additional protected directories.
- Vision does not capture the screen in the background. A screenshot is uploaded only after the user pastes it and approves the upload.
- The microphone remains inactive while JARVIS is dormant; recording is initiated by the configured push-to-talk shortcut.
- Power operations require an explicit confirmation dialog.
- The application does not provide a cloud-controlled arbitrary shell.

## Troubleshooting

**JARVIS fails to start because a KDE color scheme is missing**

Install or create all three required schemes, especially `JARVIS-GameDev`, which is applied during startup.

**No speech output**

Check that the Piper ONNX model and its JSON file are present at the expected paths, and that `pw-play` works.

**Voice input fails**

Check that `parec` is available, PipeWire is running, and the Whisper executable/model exist. Vosk is used as a fallback if installed with its expected model directory.

**RNNoise cannot load**

Confirm that `librnnoise.so.0` is installed at `/lib64/librnnoise.so.0`, or update the library path in `core/rnnoise_processor.py`.

**KClock commands fail**

Ensure KClock is installed and its D-Bus service is available in the current KDE session.

**Spotify commands fail**

Ensure Spotify is running and `playerctl -p spotify` can see its player.

**Vision cannot paste a screenshot**

Ensure the screenshot is copied as PNG and that `wl-paste` is installed. The current workflow accepts PNG clipboard data.

**Cloud requests fail**

Check the keys in `config/.env`, the configured model identifiers, provider availability, and network connectivity.

## Project structure

```text
JARVIS/
├── config/
│   └── .env.example
└── core/
    ├── activate.py
    ├── appearance.py
    ├── applications.py
    ├── cloud.py
    ├── commands.py
    ├── configuration.py
    ├── filesystem.py
    ├── interrupt.py
    ├── jarvis.py
    ├── kclock.py
    ├── memory.py
    ├── power.py
    ├── protocols.py
    ├── response_display.py
    ├── rnnoise_processor.py
    ├── router.py
    ├── text_input.py
    ├── tray.py
    ├── tts.py
    └── vision.py
```

## Contributing and limitations

This is a personal project built around a specific Fedora KDE setup. Before proposing changes, inspect the existing implementation and preserve its local-first routing, protocol architecture, and explicit user-confirmation boundaries.

There is currently no automated installer, pinned Python dependency file, bundled model set, or packaged KDE theme set. Contributions that make a fresh installation reproducible—without adding unnecessary background services or resource overhead—would be particularly useful.

## License

FeatherJARVIS is licensed under the [MIT License](LICENSE). You may use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the software, subject to the licence conditions.
