# 3rd-Order Ambisonics Suite for 16-Channel Rigid Sphere Array (Fliege–Maier, R = 75 mm)

A complete **real-time and offline spatial audio processing, recording, beamforming, simulation, and visualization suite** designed for a **16-capsule rigid spherical microphone array** arranged on **Fliege–Maier quadrature nodes** ($R = 75\text{ mm}$, Infineon IM73A135V01 MEMS capsules, $48\text{ kHz}$).

Built to run both on embedded Linux SBCs (such as the **Radxa Rock 4D** via JACK2) for live field capture and on desktop workstations for batch post-production and spatial analysis.

---

## ✨ Key Features

* **Real-Time Live DSP & Multitrack Capture**: Converts 16-channel A-Format inputs into **3rd-Order B-Format (AmbiX: ACN/SN3D, 32-bit float)** on the fly while simultaneously feeding a **2-channel MagLS binaural stereo mix** to headphones.
* **Offline CLI & Batch Processing**: Zero-phase high-pass filtering, regularized modal radial equalization (rigid sphere model), 3D soundfield rotation (`yaw`, `pitch`, `roll`), and global peak normalization.
* **Diffuse-Field Capsule Calibration**: Computes per-capsule gain compensation factors from diffuse pink-noise recordings.
* **Spatial Beamforming**: Extracts superdirective mono virtual microphones (`hypercardioid`, `cardioid`, `max_re`, `figure8`) or coincident virtual stereo pairs at arbitrary azimuth and elevation angles.
* **Acoustic Energy Mapping**: Generates equirectangular 2D heatmaps (Azimuth vs. Elevation) using Plane-Wave Decomposition (PWD) to localize sound sources.
* **Physical Acoustic Simulator**: Synthesizes realistic 16-channel A-Format test recordings using high-order ($N=12$) rigid-sphere diffraction modeling and realistic capsule thermal noise (~73 dB SNR).

---

## 📂 Repository Structure

```text
fliege16-ambisonics/
├── README.md                     # Full project documentation
├── install.sh                    # Automated setup script for Radxa Rock 4D / Linux
├── requirements.txt              # Python dependencies
├── .gitignore                    # Ignores heavy WAV recordings, logs, and virtual environments
│
├── live/                         # Real-time capture & DSP engine (Radxa Rock 4D)
│   ├── record_ambisonics.sh      # All-in-one launcher (JACK2 + Python DSP + jack_capture)
│   └── realtime_fliege16.py      # Live Overlap-Save FIR & MagLS binaural processor
│
├── offline/                      # Post-production, calibration, and spatial analysis
│   ├── fliege16_cli.py           # Master CLI (calibrate, encode, beam-mono, beam-stereo)
│   ├── batch_fliege16.py         # Batch folder processor for 16ch A-Format WAVs
│   └── energy_map.py             # Equirectangular acoustic energy heatmap generator
│
├── simulation/                   # Physical diffraction simulation & math verification
│   ├── simulate_sphere.py        # Rigid sphere (R=75mm) synthetic A-Format generator
│   ├── verify_sht.py             # Spherical Harmonic Transform (SHT) accuracy validator
│   └── print_nodes.py            # Fliege–Maier node coordinates & weights exporter
│
├── calibration/                  # Directory for capsule sensitivity profiles
│   └── .gitkeep                  # Store generated cal_gains.npy files here
│
└── docs/                         # Documentation figures & visual examples
    └── energy_heatmap_example.png
```

---

## 🛠️ Installation & Prerequisites

### Option A: Automated Setup (Recommended for Radxa Rock 4D / Debian / Armbian)
Clone the repository and run the automated installation script. It installs JACK2 and native C libraries (`libsndfile1`, `libportaudio2`), configures `@audio` real-time scheduling limits (`rtprio 95`), creates a `.venv` virtual environment, and installs all Python dependencies:

```bash
git clone https://github.com/your-username/fliege16-ambisonics.git
cd fliege16-ambisonics
chmod +x install.sh
./install.sh
```

> **Note:** After running `install.sh` for the first time, **log out and log back in** (or reboot) so the `@audio` real-time priority permissions take effect, then activate your virtual environment before running any Python script:
> ```bash
> source .venv/bin/activate
> ```

---

### Option B: Manual Installation

1. **System Audio & Native Libraries:**
   ```bash
   sudo apt update
   sudo apt install -y jackd2 jack-tools jack-capture alsa-utils libsndfile1 libportaudio2 python3-pip python3-venv
   ```

2. **Python Dependencies:**
   ```bash
   pip3 install -r requirements.txt
   ```

3. **Script Permissions:**
   ```bash
   chmod +x live/record_ambisonics.sh
   ```

---

## 🚀 Usage Guide

### 1. Live Field Recording & Binaural Monitoring (`live/`)
First, identify your ALSA capture (16ch interface) and playback (headphone) device IDs:
```bash
arecord -l
aplay -l
```

Update the hardware variables at the top of `live/record_ambisonics.sh` (pointing `CAL_FILE` to `../calibration/cal_gains.npy` if calibrated):
```bash
ALSA_IN_DEV="hw:1"                      # 16-microphone input card
ALSA_OUT_DEV="hw:0"                     # Headphone output card
SAMPLE_RATE=48000
BLOCK_SIZE=512
CAL_FILE="../calibration/cal_gains.npy" # Leave empty "" if uncalibrated
OUTPUT_DIR="./live_recordings"
```

Activate the virtual environment, navigate to `live/`, and start the live session:
```bash
source .venv/bin/activate
cd live
./record_ambisonics.sh
```
* **Channels 1–16** (`B-Format AmbiX`) are recorded to `live/live_recordings/take_YYYYMMDD_HHMMSS_B_format_AmbiX_32f.wav` in **32-bit float**.
* **Channels 17–18** (`MagLS Binaural`) are routed directly to your headphones for real-time monitoring.
* Press **`Ctrl+C`** to safely stop recording and tear down JACK services.

---

### 2. Capsule Sensitivity Calibration (`offline/fliege16_cli.py`)
Record ~10–15 seconds of diffuse pink noise (or uniformly rotate the array in a diffuse field), then compute the 16 per-capsule gain multipliers:
```bash
python3 offline/fliege16_cli.py calibrate diffuse_noise_16ch.wav \
    -o calibration/cal_gains.npy \
    --low 200 --high 1500
```

---

### 3. Offline Encoding: A-Format $\rightarrow$ B-Format & Binaural (`offline/fliege16_cli.py`)
Convert a single 16-channel A-Format recording into 3rd-Order AmbiX (32-bit float) with optional 3D orientation correction and 24-bit binaural headphone render:
```bash
python3 offline/fliege16_cli.py encode take_01_A_format.wav \
    -o take_01_AmbiX3_32f.wav \
    -b take_01_binaural.wav \
    --cal calibration/cal_gains.npy \
    --yaw -45.0 \
    --pitch 10.0 \
    --hpf 35.0 \
    --max-gain 25.0
```
*(Optional: Add `--sofa path/to/custom.sofa` to use a personalized HRTF dataset).*

---

### 4. Batch Processing an Entire Folder (`offline/batch_fliege16.py`)
Process all 16-channel `.wav` files in an input directory automatically (skips non-16ch files and already-processed takes unless `--overwrite` is passed):
```bash
python3 offline/batch_fliege16.py ./raw_takes ./processed_ambix \
    --cal calibration/cal_gains.npy \
    --binaural \
    --yaw 0.0
```

---

### 5. Virtual Microphone Beamforming (`offline/fliege16_cli.py`)
Extract directional mono or coincident stereo tracks from any 16-channel B-Format AmbiX file:

**Mono Superdirective Virtual Mic:**
```bash
python3 offline/fliege16_cli.py beam-mono take_01_AmbiX3_32f.wav \
    -o spot_vocal.wav \
    --az 30.0 --el 5.0 \
    --pattern hypercardioid --order 3
```

**Coincident Virtual Stereo Pair (e.g., 90° Cardioid XY/ORTF-style):**
```bash
python3 offline/fliege16_cli.py beam-stereo take_01_AmbiX3_32f.wav \
    -o stereo_pair.wav \
    --spread 90.0 --az 0.0 --el 0.0 \
    --pattern cardioid --order 3
```
*Supported polar patterns:* `hypercardioid`, `cardioid`, `max_re`, `figure8`.

---

### 6. Acoustic Energy Map Visualization (`offline/energy_map.py`)
Generate an equirectangular spatial heatmap (Azimuth vs. Elevation) for a specific time window to inspect source localization and array performance:
```bash
python3 offline/energy_map.py take_01_AmbiX3_32f.wav \
    --start 2.7 --dur 0.8 \
    --range 15.0 \
    -o docs/energy_heatmap_example.png
```

---

### 7. Physical Acoustic Simulation & Math Verification (`simulation/`)
Test the entire processing pipeline without hardware by generating a synthetic 16-channel A-Format recording containing 4 sequential directional pink-noise bursts (`Front`, `Left`, `Back-Right`, `Up`):
```bash
# 1. Simulate rigid sphere diffraction (R = 75 mm)
python3 simulation/simulate_sphere.py

# 2. Encode synthetic A-Format to B-Format
python3 offline/fliege16_cli.py encode test_16ch_A_format.wav \
    -o test_AmbiX3.wav \
    -b test_binaural.wav

# 3. Verify direction of arrival on the 3rd burst (Back-Right: Az=-135°, El=0°)
python3 offline/energy_map.py test_AmbiX3.wav --start 2.7 --dur 0.8
```

You can also inspect the raw Fliege–Maier quadrature node coordinates and verify Spherical Harmonic Transform (SHT) orthogonality:
```bash
python3 simulation/print_nodes.py
python3 simulation/verify_sht.py
```

---

## 📐 Signal Processing Specifications

* **Array Geometry**: 16 Fliege–Maier quadrature nodes on a rigid sphere of radius $R = 0.075\text{ m}$.
* **Ambisonics Convention**: 3rd-Order ($N = 3$, 16 channels), **AmbiX** standard (**ACN** channel ordering, **SN3D** normalization).
* **Coordinate System**: Right-handed Ambisonics convention ($+X$ Front, $+Y$ Left / $+90^\circ$ Azimuth, $+Z$ Up / $+90^\circ$ Elevation).
* **Radial Equalization**: Tikhonov-regularized rigid-sphere modal filters $H_n(kr) = \frac{b_n^*(kr)}{|b_n(kr)|^2 + \lambda^2}$ capped at `max_gain_db` (default `25 dB`) to prevent low-frequency capsule noise amplification.
* **Binaural Decoder**: Magnitude Least-Squares (**MagLS**) spherical harmonic binaural rendering via `spaudiopy`.

---

## 🔧 Troubleshooting

* **`Error: JACK device not found in sounddevice`**: Check `/tmp/jackd.log`. Verify that `ALSA_IN_DEV` supports 16-channel capture at `48000 Hz` and is not locked by PulseAudio/PipeWire (`systemctl --user stop pipewire.socket pipewire` if necessary).
* **Audio Dropouts / `xruns` in Live Mode**: Increase `BLOCK_SIZE` from `512` (~10.6 ms) to `1024` (~21.3 ms) in `live/record_ambisonics.sh` or via `--block 1024`.
* **CPU Governor Permission Denied**: Ensure passwordless `sudo` access for `/sys/devices/system/cpu/cpu*/cpufreq/scaling_governor` or set the performance governor prior to execution.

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

