[README.md](https://github.com/user-attachments/files/36376905/README.md)
# 8-Channel MEMS Ambisonics Field Recorder

An autonomous, headless 8-channel Ambisonics audio recorder designed for Raspberry Pi (e.g., Raspberry Pi 5 in I2S master mode) using four TI `TLV320ADC6140` quad-channel ADCs over I2C.

It captures raw 8-channel A-Format audio, performs real-time background conversion to 2nd-order B-Format (ACN/SN3D with rigid-sphere radial equalization) and Binaural stereo, and manages scheduled power cycles via the hardware Real-Time Clock (RTC).

---
![Ensor-16_Channels](https://github.com/Mariano-Esteban/Ensor-384kHz-32bit/blob/main/Ensor_16_Channels/images/Ensor-16_channels.jpg)

---
![Ensor-16_Channels](https://github.com/Mariano-Esteban/Ensor-384kHz-32bit/blob/main/Ensor_16_Channels/images/11.jpg)

---
![Ensor-16_Channels](https://github.com/Mariano-Esteban/Ensor-384kHz-32bit/blob/main/Ensor_16_Channels/images/RPI5_Ensor-16_Channels_Sphera-8_MIC.jpg)

---

## Features

* **Hardware I2C Control**: Automatically configures sample rates (`48 kHz` to `384 kHz`) and individual PGA microphone gains (`0 dB` to `42 dB`) across four `TLV320ADC6140` ADCs (`0x4C`–`0x4F`).
* **Continuous Segmented Recording**: Uses ALSA `arecord` (`S32_LE`) with automatic file splitting (`--max-file-time`) to prevent data loss during long unattended field sessions.
* **Background DSP Pipeline**: A dedicated worker thread processes closed A-Format segments in the background while recording continues:
  * **8-Channel Encoding Matrix**: Encodes spherical microphone array coordinates into 2nd-order Ambisonics (ACN/SN3D, omitting the vertical $Y_2^0$ harmonic).
  * **Rigid-Sphere Radial Filters**: Applies regularized spherical Bessel/Hankel radial compensation filters with high-frequency roll-off and a 4th-order Butterworth high-pass filter.
  * **Binaural Rendering**: Generates a 2-channel headphone preview using a virtual cube speaker layout and synthetic HRIRs (ITD + head-shadow low-pass filtering).
* **Autonomous RTC Power Management**: Reads a daily wake-up schedule from `ambisonics.conf`, sets `/sys/class/rtc/rtc0/wakealarm`, syncs the USB filesystem, and safely shuts down the system after recording.

---

## Hardware & Software Requirements

### Hardware
* Raspberry Pi 5 (configured with I2S audio overlay, e.g., `hw:i2sEnsor16ch,1` or `hw:2,1`) with a CR2032 RTC battery.
* 8-capsule spherical MEMS microphone array connected to 4× `TLV320ADC6140` ADCs on I2C bus 1 (`0x4C`–`0x4F`).
* Hardware RTC with `wakealarm` support (`/sys/class/rtc/rtc0/wakealarm`).
* External USB flash drive (64 GB or larger, exFAT formatted) mounted at `/media/ensor/Ensor384`.

### Dependencies
* **System tools**: `alsa-utils` (`arecord`), `i2c-tools`, `exfat-fuse`
* **Python 3 packages**:
  ```bash
  sudo apt install -y python3-numpy python3-scipy python3-soundfile python3-smbus2 python3-matplotlib
  ```
---

## Quick Automated Setup (`setup.sh`)

To automate the Raspberry Pi 5 system setup (dependencies, I2C, USB auto-mount in `/etc/fstab`, I2S overlay installation, `systemd` service, and RTC bootloader EEPROM settings), use the included `setup.sh` script:

1. Save the script inside the `Ensor` folder as `setup.sh`.
2. On a freshly installed Raspberry Pi 5 (with the USB flash drive connected at `/dev/sda1`), run:
   ```bash
   sudo bash /media/ensor/Ensor384/Ensor/setup.sh
   ```
   *(If the USB flash drive appears under a different device name, such as `/dev/sdb1`, pass it as an argument: `sudo bash setup.sh /dev/sdb1`).*
3. Once finished, reboot the system to apply kernel overlays and EEPROM settings:
   ```bash
   sudo reboot
   ```

---

## Hardware & Array Mapping

Each pair of MEMS microphones is connected to one of the four `TLV320ADC6140` ADCs on I2C bus 1 (`0x4C`–`0x4F`). Gain settings from `ambisonics.conf` (`channel_1` to `channel_8`) map directly to the PGA registers listed below.

| Mic / Channel | Config Key | I2C Address | ADC Channel | PGA Register (Page 0) | Ring | Azimuth | Coordinates `(X, Y, Z)` [mm] |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Mic 01** (Ch 1) | `channel_1` | `0x4C` | CH1 | `0x3D` (`CH1_CFG1`) | Bottom | `0°` | `( 21.213,   0.000, -15.000)` |
| **Mic 02** (Ch 2) | `channel_2` | `0x4C` | CH2 | `0x42` (`CH2_CFG1`) | Bottom | `90°` | `(  0.000,  21.213, -15.000)` |
| **Mic 03** (Ch 3) | `channel_3` | `0x4D` | CH1 | `0x3D` (`CH1_CFG1`) | Bottom | `180°` | `(-21.213,   0.000, -15.000)` |
| **Mic 04** (Ch 4) | `channel_4` | `0x4D` | CH2 | `0x42` (`CH2_CFG1`) | Bottom | `270°` | `(  0.000, -21.213, -15.000)` |
| **Mic 05** (Ch 5) | `channel_5` | `0x4E` | CH1 | `0x3D` (`CH1_CFG1`) | Top | `45°` | `( 15.000,  15.000,  15.000)` |
| **Mic 06** (Ch 6) | `channel_6` | `0x4E` | CH2 | `0x42` (`CH2_CFG1`) | Top | `135°` | `(-15.000,  15.000,  15.000)` |
| **Mic 07** (Ch 7) | `channel_7` | `0x4F` | CH1 | `0x3D` (`CH1_CFG1`) | Top | `225°` | `(-15.000, -15.000,  15.000)` |
| **Mic 08** (Ch 8) | `channel_8` | `0x4F` | CH2 | `0x42` (`CH2_CFG1`) | Top | `315°` | `( 15.000, -15.000,  15.000)` |

### Key I2C Registers (Page `0x00`)

* **`0x75` (`PWR_CFG`)**: Set to `0x00` to power down the chips before configuration, and `0xE0` to power up ADC and PLL blocks after setup.
* **`0x14` (`MST_CFG1`)**: Configures the I2S sample rate across all four chips:
  * `48000 Hz` → `0x44`
  * `96000 Hz` → `0x54`
  * `192000 Hz` → `0x64`
  * `384000 Hz` → `0x74`
* **`0x3D` / `0x42` (`CH1_CFG1` / `CH2_CFG1`)**: Sets individual channel PGA gain (`0` to `42 dB` in 1 dB steps, shifted left by 2 bits: `(gain_db & 0x3F) << 2`).

---

## B-Format Channel Ordering (ACN / SN3D)

Because an 8-capsule array provides 8 spatial degrees of freedom, the generated `*_B.wav` file encodes all 1st-order components plus the 4 horizontal/tilted 2nd-order spherical harmonics (SN3D normalized, omitting ACN 6 / $Y_2^0$):

| WAV Channel | ACN Index | Degree / Order $(l, m)$ | FuMa Equiv. | Spherical Harmonic Formula |
| :---: | :---: | :---: | :---: | :--- |
| **1** | ACN 0 | $(0, 0)$ | **W** | $1$ |
| **2** | ACN 1 | $(1, -1)$ | **Y** | $y$ |
| **3** | ACN 2 | $(1, 0)$ | **Z** | $z$ |
| **4** | ACN 3 | $(1, +1)$ | **X** | $x$ |
| **5** | ACN 4 | $(2, -2)$ | **V** | $\sqrt{3}\,xy$ |
| **6** | ACN 5 | $(2, -1)$ | **T** | $\sqrt{3}\,yz$ |
| **7** | ACN 7 | $(2, +1)$ | **R** | $\sqrt{3}\,xz$ |
| **8** | ACN 8 | $(2, +2)$ | **U** | $\frac{\sqrt{3}}{2}(x^2 - y^2)$ |

*(Note: When loading into a 9-channel 2nd-order AmbiX DAW bus, insert a silent track at **ACN 6** between WAV channels 6 and 7).*
---

## Configuration (`ambisonics.conf`)

Place `ambisonics.conf` in the root of the mounted USB drive (`/media/ensor/Ensor384/ambisonics.conf`). If missing, the script falls back to built-in defaults.

```ini
[RECORDING]
# Enable or disable recording on boot (yes / no)
recorder = yes

# Total session duration in seconds (0 = record continuously until stopped)
duration = 10

# Split recording into chunks of N seconds (0 = single file)
segment_seconds = 0

# ALSA capture device identified by card name or hw:card,device
alsa_device = hw:i2sEnsor16ch,1

# RPi5 in i2s slave mode only
# Sampling rate in Hz (supported: 48000, 96000, 192000, 384000)
sample_rate = 48000

[ACOUSTICS]
max_gain_db = 18.0
highpass_hz = 45.0
sphere_radius = 0.025891

# Individual PGA gain for the 8 channels (TLV320ADC6140). Valid range: 0 to 42 dB
channel_1 = 36
channel_2 = 36
channel_3 = 36
channel_4 = 36
channel_5 = 36
channel_6 = 36
channel_7 = 36
channel_8 = 36

[OUTPUT]
generate_b_format = true
generate_binaural = true

[ALARM]
# Daily automatic wake-up time (HH:MM format)
POWER_ON_TIME = 19:30
```

---

## Usage

Because the script accesses I2C, `/sys/class/rtc/rtc0/wakealarm`, and `/sbin/shutdown`, run it with `sudo`:

```bash
sudo python3 /home/ensor/Ensor/ambisonics_recorder_8ch.py [OPTIONS]
```

### Command-Line Options

| Flag | Description |
| :--- | :--- |
| `-d`, `--duration <SEC>` | Override `duration` from `ambisonics.conf` (in seconds). |
| `-s`, `--segment <SEC>` | Override `segment_seconds` from `ambisonics.conf` (in seconds). |
| `--no-shutdown` | Skip setting the RTC wake alarm and shutting down after recording (recommended for bench testing). |
| `--alarm` | Skip recording, set the next RTC wake-up time from `ambisonics.conf`, and shut down immediately. |

### Examples

* **Bench test (record for 15 seconds without shutting down):**
  ```bash
  sudo python3 /home/ensor/Ensor/ambisonics_recorder_8ch.py -d 15 --no-shutdown
  ```
* **Production run (follows `ambisonics.conf`, sets RTC alarm, and powers off):**
  ```bash
  sudo python3 /home/ensor/Ensor/ambisonics_recorder_8ch.py
  ```
* **Update RTC wake-up time and power off without recording:**
  ```bash
  sudo python3 /home/ensor/Ensor/ambisonics_recorder_8ch.py --alarm
  ```

---

## Autostart on Boot (`systemd` Service)

If you did not use `setup.sh`, you can manually configure the `systemd` service so the recorder starts automatically on every boot (including scheduled RTC wake-ups):

1. **Create the service file:**
   ```bash
   sudo nano /etc/systemd/system/ambisonics-recorder.service
   ```

2. **Add the following configuration:**
   ```ini
   [Unit]
   Description=8-MEMS Ambisonics Recorder (A-Format, B-Format, and Binaural)
   After=sound.target local-fs.target media-ensor-Ensor384.mount
   RequiresMountsFor=/media/ensor/Ensor384

   [Service]
   Type=simple
   User=root
   Group=audio
   WorkingDirectory=/home/ensor/Ensor
   ExecStartPre=/bin/sleep 3
   ExecStartPre=/usr/bin/python3 -u /home/ensor/Ensor/tlv320_conf.py
   ExecStart=/usr/bin/python3 -u /home/ensor/Ensor/ambisonics_recorder_8ch.py
   KillSignal=SIGINT
   TimeoutStopSec=300
   Restart=on-failure
   RestartSec=5

   [Install]
   WantedBy=multi-user.target
   ```

3. **Enable the service:**
   ```bash
   sudo systemctl daemon-reload
   sudo systemctl enable ambisonics-recorder.service
   ```

4. **Service management commands:**
   * **Start manually now:** `sudo systemctl start ambisonics-recorder.service`
   * **View live logs:** `sudo journalctl -u ambisonics-recorder.service -f`
   * **Disable autostart:** `sudo systemctl disable ambisonics-recorder.service`

---

## Output Directory Structure

Recordings are automatically organized on the USB drive by date and incremental session index:

```text
/media/ensor/Ensor384/
├── ambisonics.conf
└── YYYY/
    └── MM/
        └── DD/
            └── 1/
                ├── A_Format/
                │   └── YYYYMMDD_HHMMSS_A.wav   # 8-ch raw PCM_32
                ├── B_Format/
                │   └── YYYYMMDD_HHMMSS_B.wav   # 8-ch 2nd-order Ambisonics PCM_32
                └── Binaural/
                    └── YYYYMMDD_HHMMSS_Bi.wav  # 2-ch stereo headphone render PCM_32
```

---

## Acoustic & Spatial Analysis Tool (`analyze_ambisonics.py`)

An offline diagnostic and spatial analysis utility (`analyze_ambisonics.py`) is included to inspect large A-Format and B-Format WAV recordings via low-memory block streaming. *(Requires `matplotlib`: `sudo apt install -y python3-matplotlib` or `pip install matplotlib`).*

### Capabilities
* **Audio Health Audit**: Runs automatically on every invocation to report **Peak (dBFS)**, **RMS (dBFS)**, **DC Offset**, clipping/silence flags, and inter-capsule gain spread across all 8 channels.
* **Full-Band Spectrogram**: Exports a high-resolution PNG spectrogram up to the Nyquist frequency (up to `192 kHz` at `Fs = 384 kHz`).
* **Direction of Arrival (DOA)**: Computes active acoustic intensity vectors ($\mathbf{I} = W \cdot [X, Y, Z]$) from ACN B-Format files to estimate and plot **Azimuth** and **Elevation** over time.

### Usage & Options

```bash
python3 /home/ensor/Ensor/analyze_ambisonics.py <WAV_FILE> [OPTIONS]
```

| Flag | Description |
| :--- | :--- |
| `--spectrogram` | Generate a full-band PNG spectrogram (`*_spectrogram_chN.png`). |
| `--channel <1-8>` | Select the channel to plot in the spectrogram (default: `1`). |
| `--max-sec <SEC>` | Maximum duration in seconds to render in the spectrogram (default: `60.0`). |
| `--doa` | Estimate and plot Azimuth and Elevation (`*_doa.png`) from a B-Format WAV file. |
| `--show` | Open an interactive `matplotlib` window (zoom/pan) in addition to saving PNGs. |

### Examples

* **Run a quick level & balance check on an A-Format recording:**
  ```bash
  python3 /home/ensor/Ensor/analyze_ambisonics.py /media/ensor/Ensor384/2026/12/14/1/A_Format/20261214_193000_A.wav
  ```
* **Generate a spectrogram (Channel 1) and a DOA spatial plot from a B-Format file:**
  ```bash
  python3 /home/ensor/Ensor/analyze_ambisonics.py /media/ensor/Ensor384/2026/12/14/1/B_Format/20261214_193000_B.wav --spectrogram --channel 1 --doa
  ```

## Troubleshooting

* **Verify I2C detection of the 4 ADCs:**
  ```bash
  sudo i2cdetect -y 1
  ```
  Addresses `0x4C`, `0x4D`, `0x4E`, and `0x4F` should appear in the bus scan.
* **Verify ALSA capture device name:**
  ```bash
  arecord -l
  ```
  Ensure `alsa_device` in `ambisonics.conf` matches the listed card name or hardware index (e.g., `hw:i2sEnsor16ch,1` or `hw:2,1`).
* **Check RTC wakealarm status:**
  ```bash
  cat /proc/driver/rtc | grep alrm
  ```
  Displays the scheduled alarm time in **UTC** (or empty if no alarm is currently armed).


---

## Acknowledgments

Developed and documented with the assistance of **Google Gemini**.

---

## License

This project is licensed under the **Apache-2.0 license**

