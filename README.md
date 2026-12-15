# BUDDY 2.0

**Your little companion** • Software 1.4.0

A four-wheel entertainment prototype with a fixed ocean-blue puppy face. Call from a marked position in front, tell an ocean story or pass a secret to a friend using three hand signs. Start with the wheels disconnected. This repository includes Python, ROS 2 launch files, firmware, test doubles and data-free study tools. No study records, credentials, weights or approval forms are included.

## Five minutes without a robot

Use Python 3.10–3.12 with Tk. Extract the project before opening it. On Windows run **RUN_ON_WINDOWS.cmd** or use the following commands from this directory. On Linux use python3. The local panel never opens a motor port.

```sh
python -m buddy demo
python -m buddy direction-demo
python -m buddy relay-demo
python -m buddy panel
```

Choose Ocean story, More like this and Pick for me. A local vote updates the recommended theme. For Secret Story Relay, one player privately selects a thumb, V and fist. Select Hide my signs, hand over the screen, then Hear the story. The receiver listens for a lantern, rabbit and pebble in order and enters the signs. For a repair example enter thumb, fist, fist. Use Try again. T means thumbs up, R releases a gesture and Space stops play. When using a camera, remove the hand from view between signs. A palm pauses play.

## Raspberry Pi 4

Use a 4 GB or larger Pi 4, Ubuntu 24.04 arm64 with a logged-in graphical desktop, working sound, internet for installation, and a user account with sudo access. Use a short directory such as ~/buddy. The script installs ROS 2 Jazzy, builds buddy_robot with colcon, creates a Python environment and downloads the Vosk and MediaPipe models. Review the scripts before installing. A minimal profile skips the sensor dependencies and model downloads and supports keypad testing. Use full when ready for sensors.

```bash
uname -m
bash scripts/install_pi.sh minimal
bash scripts/check_pi.sh
bash scripts/start_pi.sh
# Close the window with Alt+F4 before changing profiles.
bash scripts/install_pi.sh full
bash scripts/check_pi.sh
bash scripts/start_pi.sh
```

The default launch is stationary with mic, camera, facial cues and hosted generation off. The ROS test runs a separate headless local core and checks state, story, game and stop. Run it with other tests closed and keep the motor pack disconnected. Check the printed diagnostic directory on a failure. If the display is absent, start from a desktop session or use the headless test. To use a window, set BUDDY_FULLSCREEN=0.

Use a single UVC USB camera and separate powered speaker. In the full install, run espeak-ng "Hello Buddy" and v4l2-ctl --list-devices. Set BUDDY_CAMERA to the camera number. Use camera for games and Mirror my facial cues are separate choices. A missing or ambiguous face returns to neutral. No personal identity model is trained.

### Stereo direction

Space two matched INMP441 ports 120 mm apart, from the robot's left to its right. Both face front. With power removed, use 3.3 V (Pi pin 1), ground (6), common SCK (12, BCM18), WS (35, BCM19) and SD (38, BCM20). Tie L/R to GND at left and 3.3 V at right. Check local decoupling and the shared data-line 100 kΩ pull-down against the [manufacturer diagram](https://invensense.tdk.com/wp-content/uploads/2015/02/INMP441.pdf). Do not connect a 5 V data signal to the Pi.

Check for the googlevoicehat-soundcard overlay and its matching kernel driver on your image. If supported, back up /boot/firmware/config.txt and add dtparam=i2s=on and dtoverlay=googlevoicehat-soundcard as separate lines under the active [all] section. Reboot. An [I²S example](https://learn.adafruit.com/adafruit-i2s-mems-microphone-breakout/raspberry-pi-wiring-test) for another OS does not guarantee this Ubuntu kernel includes the driver. A single clocked USB stereo interface with two genuine microphone inputs is another option. Two separate USB mics are unsuitable.

```bash
arecord -l
# Replace hw:1,0 with the listed card and device
arecord -D hw:1,0 -c 2 -r 48000 -f S32_LE -t raw -V stereo -d 5 /dev/null
source ~/.local/share/buddy/venv/bin/activate
python -m sounddevice
export BUDDY_STEREO_DEVICE=3  # replace 3 with the PortAudio index
python -m buddy.stereo
BUDDY_MIC=1 bash scripts/start_pi.sh
```

Make sounds at the left and right ports separately during the 10-second meter test. Confirm channel order, distinct responses, a centre call and both sides at 1 m. A pair cannot resolve front versus rear. A mono input supports voice only. Say "Buddy, tell me an ocean story" or "stop". A spoken stop is a convenience feature. Always provide a physical motor-power cut.

### Motor controls

Only a trained operator should commission the prototype. Verify every pin, polarity, logic level, wire, fuse, contact and motor rating against the parts on hand. Keep the motor pack disconnected until all logic and hard-cut checks pass. Use the classic [ESP32-WROOM-32 DevKitC](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32/esp32-devkitc/user_guide.html). The PSRAM version may reserve GPIO16/17. Use USB for ESP power and serial. Use a correctly rated USB-C supply for the Pi, separate screen power as needed and a common signal ground. Never power motors from the Pi. Use insulated terminals, standoffs, strain relief and a stable wheel stand.

| ESP32 GPIO | Function |
|---|---|
| 25, 26, 27 | Both carriers AIN1, AIN2, PWMA. One left motor on each A output |
| 16, 17, 14 | Both carriers BIN1, BIN2, PWMB. One right motor on each B output |
| 33 | Both STBY inputs, external pull-down to ground |
| 18, 19 | 3.3 V US-100 TRIG and ECHO in pulse mode, jumper removed |
| 32 | Normally closed stop sense to ground, separate from the power contact |
| 21, 22 | Normally open re-arm and hold-to-run switches to ground |

Use two [TB6612FNG carriers](https://www.pololu.com/product/713), logic VCC 3.3 V. Each channel drives one motor. Supply VM through a correctly rated motor-pack fuse and a separate latching, DC-rated normally closed motor power cut. A four-cell NiMH pack is conditional on measured loaded voltage, motor stall data and carrier ratings. Do not size from peak current alone. The screen and chassis remain fixed together. Keep battery weight low and cables inside the wheel paths.

1. Load the classic ESP32 sketch using Arduino IDE 2 and Espressif core 3.2.1, or run bash scripts/flash_esp32.sh to compile with Arduino CLI. Supply the verified USB port as the only argument to upload. Close serial tools. The user needs serial access, commonly via the dialout group followed by a fresh login.
2. Keep VM disconnected. Confirm physical cut continuity, standby low at boot, independent sense contact, valid range and a fresh press to arm. Verify loss of echo, near obstacle, switch release and disconnection. The direction request expires after 220 ms on the host. The controller checks recent ranging, a fresh ticket and heartbeat. Every pulse needs a held button and ends after at most 200 ms of controller time, subject to loop timing. Verify that electrical disable and wheel rest actually occur.
3. Use the following commissioning launch only after mechanical stand and logic checks. Replace the port. Confirm the clear target and operator display, hold GPIO22's switch and tap re-arm. First observe unpowered outputs, then disconnect power before any wiring change. Only then test raised wheels, one short command at a time. Stop immediately if anything is unexpected.

```bash
BUDDY_SERIAL=/dev/ttyUSB0 BUDDY_COMMISSIONED=stand-checked BUDDY_MOTION=1 BUDDY_MIC=1 bash scripts/start_pi.sh
```

4. Confirm left and right bank polarity, cutoff, release, restart and no re-arm during relay. Only proceed to a level marked floor after sign-off on the stand. Clear the whole swept area, assign a second person to the stop and keep bystanders outside. A single front range sensor cannot cover the sides or rear. Measure the actual angle, disable time, rest time and clearance. No unsupervised driving.

### Local learning and optional services

The models are pretrained. Feedback is stored per device in ~/.local/share/buddy/preferences.sqlite3. Numeric cue calibration is optional. Run tests on new people or sessions once the thresholds are fixed. Keep identifiable information outside this repository. Use only approved, consenting sessions. The examples file is synthetic.

```bash
python -m buddy train --csv examples/calibration_synthetic.csv --output /tmp/demo_profile.json
python -m buddy.study plan ~/buddy-study
python -m buddy.study A ~/buddy-study/A.csv
python -m buddy.study B ~/buddy-study/B.csv
python -m buddy.study C ~/buddy-study/C.csv
```

Fill the manifests before scoring. A records both estimates for one wake, "miss" on both when wake=0 and "uncertain" for a rejection. Use the speaker_direction age_ms for local processing delay. B scores one numeric window per row. Pass --calibration and --profile together for fitted settings. C uses matched pattern classes across two different secrets per pair. First is correct, miss or withdrawn. Retry is correct, miss or none after a miss and blank otherwise. BUDDY_RELAY_HINT=targeted-first or full-first alternates hints in a fresh two-round session. BUDDY_RELAY_LOG=1 enables coded attempts. Run the pilot offline with motors disconnected.

Run data are local under ~/.local/share/buddy/runs. Delete them according to your approved plan. Keep the API key outside files and shell history. Only BUDDY_ONLINE=1 with a configured OPENAI_API_KEY enables hosted generation in the ROS launcher. It sends a fixed theme or three object words with instructions, validates and screens replies, and falls back to local text. Hosted calls can cost money. The language model has no motor interface.

### Reproduce checks

```bash
python -m unittest discover -s tests -v
python starter/replay.py all
python scripts/check_screen.py
bash scripts/native_tests.sh
```

The screen test needs a desktop. The native test needs a C++17 compiler. It runs the actual sketch with simulated pins and time, then links a Python controller to a host-compiled bridge. Its 48-row comparison is simulation only. The range-only rule is never installed on the robot. The ROS topics /buddy/input, /buddy/state and /buddy/events use local JSON in std_msgs/String. Use the same host clock and keep ROS discovery local. The package metadata uses a placeholder contact. No deployment, participant result or hardware certification is implied.
