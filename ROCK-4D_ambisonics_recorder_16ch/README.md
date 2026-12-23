# Autonomous 16-Channel Ambisonics Field Recorder (Radxa ROCK 4D + Ensor-16_Channels)

An autonomous, low-power, 16-channel spherical microphone array field recorder built on the **Radxa ROCK 4D** single-board computer (Rockchip RK3576) and the **Ensor-16_Channels** audio acquisition board.

Designed for unattended bioacoustics, soundscape ecology, and spatial audio research, the system captures raw 16-channel A-Format audio, performs real-time/post-capture DSP encoding into 3rd-Order Ambisonics (B-Format) and Binaural stereo renders, stores data onto a removable exFAT USB 3.0 drive, and manages daily sleep/wake cycles via a hardware Real-Time Clock (RTC).

---

## Key Features

* **16-Channel High-Resolution Audio Capture:** Records synchronized 16-channel audio at **48 kHz / 32-bit** over TDM (`sai2-tdm16-master`).
* **Quad TLV320ADC6140 Front-End:** Configures four Texas Instruments TLV320ADC6140 quad-channel audio ADCs (`0x4C`–`0x4F`) via I2C (`smbus2`) with individual per-channel PGA gain control (0 to 42 dB).
* **On-Board Spatial Audio DSP:**
  * **A-Format (`_A.wav`):** Raw 16-channel spherical array capture.
  * **B-Format (`_B.wav`):** Spherical harmonics encoding with configurable high-pass filter (`highpass_hz`), array radius (`sphere_radius`), and radial filter gain limiting (`max_gain_db`).
  * **Binaural (`_Bi.wav`):** Headphone-ready binaural spatial render for quick field monitoring.
* **Autonomous RTC Power Management:**
  * Uses the onboard hardware RTC (`/dev/rtc0`) with CR2032 backup battery and `rtcwake` (`mem` suspend state) to minimize battery consumption between scheduled sessions.
  * Hardware reset/shutdown control via GPIO Pin 7 (`libgpiod`) puts the audio front-end into ultra-low-power state during sleep.
  * Automatically wakes up at `POWER_ON_TIME`, synchronizes system time from `/dev/rtc0`, completes the recording and DSP pipeline, safely unmounts the USB drive, and schedules the next day's wake-up alarm.
* **Field-Ready Storage Architecture:** All configuration (`rock-4d_ambisonics.conf`) and recorded WAV files live on an external exFAT USB 3.0 flash drive, allowing easy configuration edits and data retrieval from Windows, macOS, or Linux without accessing the SBC's microSD card.

---

## Hardware Architecture

| Component | Specification |
| :--- | :--- |
| **SBC** | Radxa ROCK 4D (Rockchip RK3576) |
| **Audio Interface** | Ensor-16_Channels (4 × TI TLV320ADC6140 via I2C Bus 8 & SAI2 TDM-16) |
| **GPIO Control** | Pin 7 (`GPIO1_A4_d` via `libgpiod`) for audio board hardware reset/power-down |
| **RTC** | Onboard hardware RTC (`/dev/rtc0`) with 3.0V CR2032 backup battery |
| **Storage** | microSD (OS & scripts) + USB 3.0 Flash Drive formatted in exFAT (`Ensor384`) |
| **Power Supply** | 5V USB-C power adapter or high-capacity USB-C power bank (20,000 mAh+) |

---

## Repository Structure

```text
rock-4d_ambisonics_recorder_16ch/
├── README.md                                        # Project overview and quick reference
├── rock-4d_ambisonics_recorder_16ch_setup_guide.md  # Complete 20-step installation & setup guide
├── rock-4d_ambisonics.conf                          # User configuration file (copied to USB root)
└── Ensor/                                           # Application directory (copied to /home/rock/Ensor)
    ├── rock-4d_ambisonics_recorder_16ch.py          # Main capture, DSP, and RTC alarm script
    └── dts_master/
        └── tdm_16ch_rock-4d_master.dts              # Custom 16-channel TDM Device Tree overlay
```

---

## Quick Start

1. **Full Installation:** Follow the step-by-step instructions in the [Setup Guide](rock-4d_ambisonics_recorder_16ch_setup_guide.md) to flash the OS, configure `/etc/fstab`, install dependencies (`libgpiod`, `smbus2`), load the TDM Device Tree overlay, and enable the `systemd` service.
2. **Configure Your Session:** Edit `rock-4d_ambisonics.conf` directly on the USB flash drive (`/media/rock/Ensor384/rock-4d_ambisonics.conf`):
   ```ini
   [RECORDING]
   # Enable or disable recording on boot (yes / no)
   recorder = no

   # Total session duration in seconds (0 = record continuously until stopped)
   duration = 10

   # Split recording into chunks of N seconds (0 = single file)
   segment_seconds = 0

   # ALSA capture device identified by card name
   alsa_device = hw:CARD=sai2tdm16master,DEV=0

   sample_rate = 48000

   [ACOUSTICS]
   i2c_bus = 8
   max_gain_db = 18.0
   highpass_hz = 45.0
   sphere_radius = 0.075

   # Individual PGA gain for the 16 channels (4 x TLV320ADC6140). Valid range: 0 to 42 dB
   channel_1 = 36
   channel_2 = 36
   channel_3 = 36
   channel_4 = 36
   channel_5 = 36
   channel_6 = 36
   channel_7 = 36
   channel_8 = 36
   channel_9 = 36
   channel_10 = 36
   channel_11 = 36
   channel_12 = 36
   channel_13 = 36
   channel_14 = 36
   channel_15 = 36
   channel_16 = 36

   [OUTPUT]
   generate_b_format = true
   generate_binaural = true

   [ALARM]
   # Daily automatic wake-up time (HH:MM format)
   POWER_ON_TIME = 16:00
   ```
   *(Set `recorder = yes` and adjust `duration`, `segment_seconds`, and `POWER_ON_TIME` for autonomous field deployment).*
3. **Arm the Autonomous Schedule:** Start the daily sleep/wake cycle via SSH or terminal:
   ```bash
   python3 /home/rock/Ensor/rock-4d_ambisonics_recorder_16ch.py --alarm
   ```

---

## Output Directory Hierarchy

Recordings are automatically organized on the USB drive by date and daily session counter:

```text
/media/rock/Ensor384/
└── YYYY/
    └── MM/
        └── DD/
            └── <session_number>/
                ├── A_Format/
                │   └── YYYYMMDD_HHMMSS_A.wav   # 16-channel raw capsule audio
                ├── B_Format/
                │   └── YYYYMMDD_HHMMSS_B.wav   # Encoded Ambisonics B-Format
                └── Binaural/
                    └── YYYYMMDD_HHMMSS_Bi.wav  # Binaural stereo render
```
## Usage

### Field Recorder (`rock-4d_ambisonics_recorder.py`)
* **Manual Test Recording (ignores `recorder = no` and does not shut down):**
  ```bash
  python3 rock-4d_ambisonics_recorder.py 10
  ```
* **Arm RTC Alarm & Power Off (before field deployment):**
  ```bash
  python3 rock-4d_ambisonics_recorder.py --alarm
  ```
* **Check Service Logs:**
  ```bash
  journalctl -u rock-4d_ambisonics_recorder.service -n 30 --no-pager
  ```
---

## Monitoring & Troubleshooting

* **Check live service logs:**
  ```bash
  journalctl -u rock-4d_ambisonics_recorder.service -f
  ```
* **Verify 16-channel ALSA capture device:**
  ```bash
  arecord -l
  ```
* **Verify hardware RTC time:**
  ```bash
  sudo hwclock -r -f /dev/rtc0
  ```
* **Check RTC wakealarm status:**
  ```bash
  cat /proc/driver/rtc | grep alrm
  ```
  Displays the scheduled alarm time in **UTC** (or empty if no alarm is currently armed).

---

## References
* Fliege, J., & Maier, U. (1999). *The distribution of points on the sphere and corresponding cubature formulae*. IMA Journal of Numerical Analysis, 19(2), 317–334.
* Rafaely, B. (2015). *Fundamentals of Spherical Array Processing*. Springer.
* Texas Instruments. *TLV320ADC6140 Quad-Channel 768-kHz Burr-Brown Audio ADC Datasheet (SBAS924)*.

---

## Acknowledgments

Developed and documented with the assistance of **Google Gemini**.

---

## License

This project is licensed under the **Apache-2.0 license**

