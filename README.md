# Anime Knock Detector 🎌

Detects physical knocks/impacts on your MacBook Pro (Apple Silicon) using the **built-in IMU accelerometer** and plays anime sound effects.

## How it works

- Reads the real Bosch BMI286 accelerometer via Apple's IOKit (`AppleSPUHIDDevice`)
- Uses a **STA/LTA** (Short-Term Average / Long-Term Average) detector to distinguish genuine knocks from ambient vibration
- Plays one of 6 synthesized anime sounds on each detected impact
- Falls back to microphone detection if the accelerometer is unavailable

## Requirements

- macOS with Apple Silicon (M1/M2/M3/M4)
- Python 3.10+
- **Input Monitoring** permission granted to Terminal / your shell

## Install

```bash
pip install -r requirements.txt
```

## Run

```bash
python3 anime_knock.py
```

Then knock or tap the laptop chassis — enjoy the sounds!

## Sounds

| Sound | Description |
|-------|-------------|
| NANI?! 😱 | Rising pitch sweep |
| BAKA! 💢 | Noise burst + ping |
| KAWAII~ ✨ | Ascending chord arpegio |
| POWER UP ⚡ | Frequency sweep x1.5 octave |
| BEAM! 🔴 | Decaying high-frequency blast |
| UWU~ 🐾 | Vibrato melody |

All sounds are synthesized in real-time with numpy — no audio files needed.

## Tuning

Edit these constants in `anime_knock.py`:

| Constant | Default | Effect |
|----------|---------|--------|
| `STA_LTA_RATIO` | `6.0` | Higher = less sensitive |
| `MIN_STA` | `0.005 g` | Minimum knock strength |
| `ACCEL_COOLDOWN` | `0.6 s` | Minimum time between triggers |

## Notes

- Uses `os.geteuid = lambda: 0` monkey-patch to bypass `macimu`'s root check — **Input Monitoring permission alone is sufficient**, no `sudo` needed
- IMU runs at ~200 Hz (`decimation=4` from ~800 Hz)
- STA window: 25 ms (5 samples), LTA window: 3 s (600 samples)
- LTA is frozen during cooldown to prevent knock samples from contaminating the background estimate
