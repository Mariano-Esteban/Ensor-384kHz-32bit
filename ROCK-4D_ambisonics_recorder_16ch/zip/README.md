# Radxa Rock-4D Autonomous 3rd-Order Ambisonic Field Recorder

An autonomous, battery-friendly **16-channel 3rd-order Ambisonics field recorder and acoustic analysis suite** designed for wildlife and nature soundscape monitoring. Built around the **Radxa Rock-4D** SBC, quad TI `TLV320ADC6140` 4-channel ADCs over SAI2-TDM16 + I2C, and a 3D-printed closed nylon sphere (R = 75 mm) arranged according to **Fliege spherical cubature nodes** (N = 16).

---

## Key Features

* **Hardware GPIO Reset & Direct I2C ADC Control:** Performs a hardware reset sequence via `gpiod` (`/dev/gpiochip0` pin 4) and configures sampling rate (`MST_CFG1`), PDM clock routing, and individual analog PGA gains (0 to 42 dB across `CH1`–`CH4`) directly via I2C on all four `TLV320ADC6140` chips (`0x4C`–`0x4F`).
* **16-Channel Synchronous Capture (`ambisonics_recorder.py`):** Records raw A-Format audio at **48 kHz / 32-bit** (`S32_LE`) via ALSA `arecord` with support for continuous recording or fixed-duration segmentation.
* **Rigid-Sphere 3rd-Order Ambisonics Encoding (ACN / SN3D):**
  * Projects raw microphone signals onto real spherical harmonics up to order L = 3 (16 channels).
  * Applies **Tikhonov-regularized radial equalization filters** to compensate for acoustic diffraction/scattering around the 75 mm closed rigid sphere while preventing low-frequency MEMS self-noise boost.
  * Includes a 4th-order Butterworth high-pass filter to reject wind rumble before modal equalization.
* **Binaural Headphone Rendering:** Decodes 3rd-order B-Format to stereo Binaural WAV using a 24-node virtual Fibonacci loudspeaker array with max-rE weighting, Woodworth ITD, and spherical head acoustic shadow filtering.
* **Fully Autonomous Daily Scheduling (`rtcwake`):** Automatically arms the hardware Real-Time Clock (RTC) for the next day's recording window, safely flushes and unmounts the `exFAT` USB 3.0 drive, and powers down the board to conserve battery.
* **Acoustic & Spatial Analysis Suite (`analyze_ambisonics.py`):** Streaming block-by-block tool for 16-channel level/balance audits, full-band PNG spectrograms, 1st-order active intensity DOA tracking, and 3rd-order spherical beamforming energy maps (`--beammap`).

---

## Hardware Architecture

* **Compute:** Radxa Rock-4D (Rockchip RK3576)
* **Audio Bus:** 16-channel SAI2-TDM master (`hw:CARD=sai2tdm16master,DEV=0`)
* **ADC Array:** 4 × Texas Instruments `TLV320ADC6140` at I2C addresses `0x4C`, `0x4D`, `0x4E`, `0x4F` (4 PDM channels per chip = 16 channels), hardware reset on `/dev/gpiochip0` line 4
* **Microphone Array:** 16 omnidirectional PDM MEMS microphones flush-mounted on a closed 3D-printed nylon sphere (R = 75 mm)
* **Storage:** USB 3.0 flash drive formatted as `exFAT`, mounted at `/media/rock/Ensor384`


## Fliege-Maier 16-Node Spherical Quadrature Geometry (R = 75 mm)

Exact Cartesian coordinates (in millimeters) and spherical quadrature weights (\(\sum w_i = 4\pi\)) mapped to each hardware ADC chip and TDM slot:

| Mic # | I2C Chip | TDM Slot | X (mm) | Y (mm) | Z (mm) | Quadrature Weight (\(w_i\)) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1** | `0x4C` | `0` | `0.000000` | `0.000000` | `75.000000` | `0.755674118356721` |
| **2** | `0x4C` | `1` | `56.548412` | `0.000000` | `49.267404` | `0.755673975187776` |
| **3** | `0x4C` | `2` | `29.268160` | `60.452406` | `-33.374863` | `0.755674013381465` |
| **4** | `0x4C` | `3` | `37.115220` | `-9.589119` | `-64.463239` | `0.874570763750276` |
| **5** | `0x4D` | `4` | `26.662761` | `60.481809` | `35.440767` | `0.874570753060101` |
| **6** | `0x4D` | `5` | `-33.479788` | `65.961080` | `-12.379002` | `0.755673876104811` |
| **7** | `0x4D` | `6` | `12.659330` | `-65.961077` | `-33.374807` | `0.755673961615957` |
| **8** | `0x4D` | `7` | `71.277752` | `19.779834` | `-12.379024` | `0.755673979483462` |
| **9** | `0x4E` | `8` | `-44.390141` | `-60.452417` | `0.143699` | `0.755674124026700` |
| **10** | `0x4E` | `9` | `-39.546939` | `44.505653` | `45.610158` | `0.755673985216451` |
| **11** | `0x4E` | `10` | `-56.155781` | `-19.779832` | `45.610158` | `0.755673818818350` |
| **12** | `0x4E` | `11` | `-72.984863` | `9.589125` | `-14.361699` | `0.874570818789155` |
| **13** | `0x4F` | `12` | `-19.528591` | `29.540602` | `-66.113440` | `0.755673916307309` |
| **14** | `0x4F` | `13` | `60.367436` | `-44.505641` | `0.143683` | `0.755674020114415` |
| **15** | `0x4F` | `14` | `9.206879` | `-60.481803` | `43.384154` | `0.874570596431787` |
| **16** | `0x4F` | `15` | `-37.019853` | `-29.540621` | `-58.153952` | `0.755673893711746` |

---
## Output Directory Structure

Each session creates a sequential index folder (`1`, `2`, `3`, ...) under the reversed date hierarchy (`YYYY/MM/DD`) on the USB drive:

```text
/media/rock/Ensor384/
├── rock-4d_ambisonics.conf
└── 2026/
    └── 11/
        └── 25/
            ├── 1/
            │   ├── A_Format/
            │   │   └── 20261125_120654_A.wav      # 16-ch raw MEMS audio (48 kHz, 32-bit)
            │   ├── B_Format/
            │   │   └── 20261125_120654_B.wav      # 16-ch 3rd-order Ambisonics (ACN/SN3D)
            │   └── Binaural/
            │       └── 20261125_120654_Bi.wav     # 2-ch stereo Binaural headphone render
            └── 2/
                └── ...
```

---

## Installation & System Setup

### 1. Install Dependencies & Hardware Permissions
```bash
sudo apt-get update
sudo apt-get install -y alsa-utils i2c-tools gpiod python3-libgpiod python3-smbus2 \
                        python3-numpy python3-scipy python3-soundfile python3-matplotlib
sudo usermod -aG i2c,gpio,audio rock
```

### 2. Configure Passwordless RTC & Unmount Permissions
Allow the `rock` user to schedule `rtcwake` and unmount the USB drive before shutdown:
```bash
echo "rock ALL=(ALL) NOPASSWD: /usr/sbin/rtcwake, /usr/bin/umount, /usr/sbin/shutdown" | sudo tee /etc/sudoers.d/ambisonics-rtc
sudo chmod 0440 /etc/sudoers.d/ambisonics-rtc
```

### 3. Persistent USB Automount (`/etc/fstab`)
Ensure the `exFAT` USB drive mounts automatically on headless boot before `systemd` starts the recorder:
```bash
sudo mkdir -p /media/rock/Ensor384
# Replace XXXX-XXXX with the UUID from 'sudo blkid'
echo 'UUID=XXXX-XXXX  /media/rock/Ensor384  exfat  defaults,nofail,x-systemd.device-timeout=15s,uid=1000,gid=1000,umask=0022  0  0' | sudo tee -a /etc/fstab
```

### 4. Enable `systemd` Service
Install the service unit at `/etc/systemd/system/rock-4d_ambisonics_recorder.service`:
```ini
[Unit]
Description=Autonomous 16-Channel Ambisonics Field Recorder (Radxa Rock-4D)
After=local-fs.target sound.target udisks2.service
Wants=sound.target
RequiresMountsFor=/media/rock/Ensor384

[Service]
Type=oneshot
User=rock
Group=audio
WorkingDirectory=/home/rock/Ensor

# Sincroniza la hora del sistema desde el RTC hardware como root antes de iniciar
ExecStartPre=+/usr/sbin/hwclock -s -f /dev/rtc0
ExecStartPre=/bin/sleep 3

ExecStart=/usr/bin/python3 -u /home/rock/Ensor/rock-4d_ambisonics_recorder.py
KillSignal=SIGINT
TimeoutStopSec=30
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target

```

Enable the service:
```bash
sudo systemctl daemon-reload
sudo systemctl enable rock-4d_ambisonics_recorder.service
```

---

## Configuration (`rock-4d_ambisonics.conf`)

Place `rock-4d_ambisonics.conf` in the root of `/media/rock/Ensor384/`:

```ini
[RECORDING]
# Enable or disable autonomous recording on boot (yes / no)
recorder = no

# Total session duration in seconds (0 = record continuously until stopped)
duration = 600

# Split recording into chunks of N seconds (0 = single file)
segment_seconds = 0

# ALSA capture device identified by card name
alsa_device = hw:CARD=sai2tdm16master,DEV=0
sample_rate = 48000

[ACOUSTICS]
i2c_bus = 1
max_gain_db = 10.0
highpass_hz = 60.0
sphere_radius = 0.075

# Individual PGA gain for the 16 channels (TLV320ADC6140). Valid range: 0 to 42 dB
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
# Daily automatic wake-up time (HH:MM 24-hour format)
POWER_ON_TIME = 19:30
```

---

## Usage

### Field Recorder (`ambisonics_recorder.py`)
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
  journalctl -u rock-4d_ambisonics-recorder.service -n 30 --no-pager
  ```


## Usage

### 1. Scheduled Autonomous Recording
1. Set `recorder = yes` and configure `POWER_ON_TIME` in `rock-4d_ambisonics.conf`.
2. Arm the initial wake-up alarm and enter low-power sleep mode:
   ```bash
   python3 -u rock-4d_ambisonics_recorder.py --alarm
   ```
3. At the scheduled time, the board will wake up, record the full session, run DSP post-processing, transfer files to USB, and return to sleep until the next day.

### 2. Manual CLI Test Recording
Runs a test recording of $N$ seconds regardless of `recorder = no` and keeps the system powered on afterward:
```bash
python3 -u rock-4d_ambisonics_recorder.py 15
```

### 3. Inspecting Service Logs
```bash
journalctl -u rock-4d_ambisonics_recorder.service -n 50 --no-pager
```

### 4. Offline Recursive Batch Conversion (`convert_ambisonics.py`)
Recursively scans a directory tree for `*_A.wav` files, mirrors the session folder structure, and skips already converted or unreadable files:

```bash
# Convert all sessions under 2026 to B-Format and Binaural
python3 convert_ambisonics.py /media/rock/Ensor384/2026 /home/rock/Ensor/2026_b_format

# Render Binaural only with a 60 Hz high-pass filter
python3 convert_ambisonics.py /path/to/source /path/to/dest --no-bformat --hpf 60.0

# Force recalculation of previously converted files
python3 convert_ambisonics.py /path/to/source /path/to/dest --force
```

### 5. Acoustic & Spatial Analyzer (`analyze_ambisonics.py`)
* **16-Channel Health Audit & Spectrogram (e.g., Mic 6):**
  ```bash
  python3 analyze_ambisonics.py /path/to/20261125_120654_A.wav --spectrogram --channel 6
  ```
* **3rd-Order B-Format DOA Time Series & Spherical Beamforming Power Map:**
  ```bash
  python3 analyze_ambisonics.py /path/to/20261125_120654_B.wav --doa --beammap
  ```
---

## Power Consumption & Estimated Battery Runtime

Power measurements for the complete system (**Radxa Rock-4D + 4 × TLV320ADC6140 + 16 MEMS/PDM microphones + USB storage**), assuming an **85% real DC-DC conversion efficiency** on commercial battery packs.

### 1. Power Draw by Operating State

| System State | Load Description | Average Power | Peak Power |
| :--- | :--- | :---: | :---: |
| **Sleep (`rtcwake -m mem`)** | Board suspended, RTC active, ADCs & USB powered off | **0.15 – 0.30 W** | 0.40 W |
| **Idle** | Linux OS running, recorder stopped | **2.20 – 2.80 W** | 3.50 W |
| **Recording (`A-Format` 16 ch)** | 4 × ADCs + 16 mics active, `arecord` writing 48 kHz/32-bit | **4.20 – 5.20 W** | 6.00 W |
| **DSP Post-Processing (`B-Format` / `Binaural`)** | ADCs powered down, CPU running FIR & FFT convolution | **6.50 – 8.50 W** | 9.50 W |

### 2. Estimated Runtime by Battery Capacity
*(Calculated using an average recording draw of **4.8 W** plus overhead for final DSP post-processing).*

| Battery Type | Nominal Capacity | Rated Energy | Usable Energy (~85%) | Continuous Recording (`A-Format` + DSP) | Daily 8h Autonomous Cycles (with `sleep`) |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **10,000 mAh Powerbank** | 10,000 mAh (3.7 V) | 37 Wh | ~31.5 Wh | **5.5 – 6.5 hours** | Does not complete one 8h session |
| **20,000 mAh Powerbank** | 20,000 mAh (3.7 V) | 74 Wh | ~63.0 Wh | **11.5 – 13.0 hours** | **1 day** (~65–75% battery used) |
| **27,000 mAh Powerbank** | 27,000 mAh (3.7 V) | 99.9 Wh | ~85.0 Wh | **16.0 – 17.5 hours** | **1.5 – 2 days** (airline carry-on limit) |
| **12V 20Ah LiFePO4 Battery** | 20,000 mAh (12.8 V) | 256 Wh | ~225.0 Wh | **43.0 – 46.0 hours** | **4 – 5 full autonomous days** |
| **12V 50Ah LiFePO4 Battery** | 50,000 mAh (12.8 V) | 640 Wh | ~560.0 Wh | **108 – 115 hours** | **10 – 12 full autonomous days** |

### 3. Field Battery Deployment Recommendations

* **Beware of Powerbank Auto-Shutoff:** In `sleep` mode (`rtcwake`), the Rock-4D draws less than `60 mA` at 5 V. Many commercial powerbanks interpret this as an idle load and **cut output power after 30–60 seconds**, preventing the RTC alarm from waking the board. Verify that your powerbank supports **Trickle Charge / Always-On mode**, or use a DC-DC buck converter wired to a **12V LiFePO4 battery** (which never cuts power).
* **Use USB-C Power Delivery (PD):** Always power the Rock-4D from a **USB-C PD output port** using a short, heavy-gauge USB-C cable to prevent USB bus brownouts during high-CPU DSP bursts.
* **Maximizing Battery Life:** Disabling `generate_b_format` and `generate_binaural` in `rock-4d_ambisonics.conf` (deferring DSP to `convert_ambisonics.py` back at the lab) saves **30–45 minutes** of peak CPU load per 8-hour session, reducing overall energy consumption by ~10%.


## References
* Fliege, J., & Maier, U. (1999). *The distribution of points on the sphere and corresponding cubature formulae*. IMA Journal of Numerical Analysis, 19(2), 317–334.
* Rafaely, B. (2015). *Fundamentals of Spherical Array Processing*. Springer.
* Texas Instruments. *TLV320ADC6140 Quad-Channel 768-kHz Burr-Brown Audio ADC Datasheet (SBAS924)*.

## Acknowledgments

Developed and documented with the assistance of **Google Gemini**.

---

## License

This project is licensed under the **Apache-2.0 license**
