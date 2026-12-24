#!/usr/bin/env python3
"""
Autonomous 3rd-Order Ambisonics Field Recorder (16-channel) for Radxa Rock-4D.
- Resets and initializes the 4 x TLV320ADC6140 PDM/MEMS ADCs (0x4C - 0x4F) via
  gpiochip1 (line 19) + SMBus(8) with 16-slot TDM routing (ASI_CH1..4 = 0x00..0x0F)
- Reads configuration from /media/rock/Ensor384/rock-4d_ambisonics.conf
- Captures 16-channel raw A-Format audio (48 kHz, 32-bit) directly to USB with
  smooth ALSA buffering for long-duration (8h+) recordings
- Powers down ADCs after capture and post-processes segment-by-segment via UFS
- Automatically remounts USB drive on power glitches and manages daily RTC wake-up
"""

import os
import sys
import time
import shutil
import signal
import argparse
import subprocess
import configparser
from datetime import datetime, timedelta
import numpy as np
import soundfile as sf
from scipy.special import sph_harm, spherical_jn, spherical_yn
from scipy.signal import oaconvolve, butter, sosfilt

import gpiod
from smbus2 import SMBus

# ==============================================================================
# 1. PHYSICAL CONSTANTS & HARDWARE REGISTER MAPS (4 x TLV320ADC6140 ROCK-4D)
# ==============================================================================
USB_LABEL = "Ensor384"
MOUNT_POINT = f"/media/rock/{USB_LABEL}"
CONFIG_PATH = os.path.join(MOUNT_POINT, "rock-4d_ambisonics.conf")

ALSA_FORMAT = "S32_LE"
NUM_CHANNELS = 16
AMBISONIC_ORDER = 3
SPEED_OF_SOUND = 343.0  # m/s

TLV320_ADDRS = [0x4C, 0x4D, 0x4E, 0x4F]

TI_REG = {
    "PAGE_CFG": 0x00,
    "SW_RESET": 0x01,
    "SLEEP_CFG": 0x02,
    "MISC_CFG": 0x03,
    "MISC": 0x04,
    "SHDN_CFG": 0x05,
    "ASI_CFG0": 0x07,
    "ASI_CFG1": 0x08,
    "ASI_CFG2": 0x09,
    "ASI_CH1": 0x0B,
    "ASI_CH2": 0x0C,
    "ASI_CH3": 0x0D,
    "ASI_CH4": 0x0E,
    "MST_CFG0": 0x13,
    "MST_CFG1": 0x14,
    "CLK_SRC": 0x16,
    "CLKGEN_CFG0": 0x17,
    "CLKGEN_CFG7": 0x1E,
    "PDMCLK_CFG": 0x1F,
    "GPIO_CFG0": 0x21,
    "GPO_CFG0": 0x22,
    "GPI_CFG0": 0x2B,
    "CH1_CFG0": 0x3C,
    "CH1_CFG1": 0x3D,
    "CH1_CFG2": 0x3E,
    "CH2_CFG0": 0x41,
    "CH2_CFG1": 0x42,
    "CH2_CFG2": 0x43,
    "CH3_CFG0": 0x46,
    "CH3_CFG1": 0x47,
    "CH3_CFG2": 0x48,
    "CH4_CFG0": 0x4B,
    "CH4_CFG1": 0x4C,
    "CH4_CFG2": 0x4D,
    "IN_CH_EN": 0x73,
    "ASI_OUT_CH_EN": 0x74,
    "PWR_CFG": 0x75,
}

# Hardware-verified MST_CFG1 sample rate map for Radxa Rock-4D TDM16
MST_CFG1_MAP = {
    48000: 0x44,
    96000: 0x54,
    192000: 0x64,
    384000: 0x74,
}

# Exact Cartesian coordinates (in mm) of the 16 Fliege-Maier nodes on a 75 mm sphere
FLIEGE_16_COORDS_MM = np.array([
    [   0.000000000000,    0.000000000000,   75.000000000000],  # Mic 1
    [  56.548411805475,    0.000000000000,   49.267404257550],  # Mic 2
    [  29.268160155300,   60.452405621550,  -33.374862631800],  # Mic 3
    [  37.115220174900,   -9.589119067950,  -64.463239345200],  # Mic 4
    [  26.662760548950,   60.481809215550,   35.440766835900],  # Mic 5
    [ -33.479788276575,   65.961080078400,  -12.379002053625],  # Mic 6
    [  12.659329658025,  -65.961076584825,  -33.374807091375],  # Mic 7
    [  71.277752023950,   19.779833801175,  -12.379024243125],  # Mic 8
    [ -44.390141482050,  -60.452416740150,    0.143699260425],  # Mic 9
    [ -39.546939329700,   44.505652597725,   45.610157602275],  # Mic 10
    [ -56.155781319525,  -19.779831980325,   45.610157544375],  # Mic 11
    [ -72.984863458950,    9.589124919450,  -14.361698686425],  # Mic 12
    [ -19.528591350825,   29.540601998025,  -66.113440036425],  # Mic 13
    [  60.367435617975,  -44.505640901475,    0.143683193850],  # Mic 14
    [   9.206879134650,  -60.481803386025,   43.384154201400],  # Mic 15
    [ -37.019853104850,  -29.540621360625,  -58.153952279475],  # Mic 16
], dtype=np.float64)

# Corresponding spherical quadrature weights (sum = 4 * pi)
FLIEGE_16_WEIGHTS = np.array([
    0.755674118356721,  # Mic 1
    0.755673975187776,  # Mic 2
    0.755674013381465,  # Mic 3
    0.874570763750276,  # Mic 4
    0.874570753060101,  # Mic 5
    0.755673876104811,  # Mic 6
    0.755673961615957,  # Mic 7
    0.755673979483462,  # Mic 8
    0.755674124026700,  # Mic 9
    0.755673985216451,  # Mic 10
    0.755673818818350,  # Mic 11
    0.874570818789155,  # Mic 12
    0.755673916307309,  # Mic 13
    0.755674020114415,  # Mic 14
    0.874570596431787,  # Mic 15
    0.755673893711746,  # Mic 16
], dtype=np.float64)

# ==============================================================================
# 2. CONFIGURATION PARSER (.CONF)
# ==============================================================================
def load_configuration(conf_path: str) -> dict:
    """Loads and validates recording, I2C, acoustic, and alarm parameters."""
    if not os.path.exists(conf_path):
        raise FileNotFoundError(f"Configuration file not found: {conf_path}")

    cfg = configparser.ConfigParser()
    cfg.read(conf_path, encoding="utf-8")

    channel_gains = []
    for ch in range(1, NUM_CHANNELS + 1):
        val = cfg.getfloat("ACOUSTICS", f"channel_{ch}", fallback=36.0)
        channel_gains.append(float(np.clip(val, 0.0, 42.0)))

    conf = {
        "recorder": cfg.getboolean("RECORDING", "recorder", fallback=False),
        "duration": cfg.getint("RECORDING", "duration", fallback=0),
        "segment_seconds": cfg.getint("RECORDING", "segment_seconds", fallback=0),
        "alsa_device": cfg.get("RECORDING", "alsa_device", fallback="hw:CARD=sai2tdm16master,DEV=0").strip(),
        "sample_rate": cfg.getint("RECORDING", "sample_rate", fallback=48000),
        "i2c_bus": cfg.getint("ACOUSTICS", "i2c_bus", fallback=8),
        "max_gain_db": cfg.getfloat("ACOUSTICS", "max_gain_db", fallback=18.0),
        "highpass_hz": cfg.getfloat("ACOUSTICS", "highpass_hz", fallback=45.0),
        "sphere_radius": cfg.getfloat("ACOUSTICS", "sphere_radius", fallback=0.075),
        "channel_gains_db": channel_gains,
        "generate_b_format": cfg.getboolean("OUTPUT", "generate_b_format", fallback=True),
        "generate_binaural": cfg.getboolean("OUTPUT", "generate_binaural", fallback=True),
        "power_on_time": cfg.get("ALARM", "POWER_ON_TIME", fallback="").strip(),
    }
    return conf
# ==============================================================================
# 3. HARDWARE GPIO RESET, I2C INITIALIZATION & POWER DOWN (4 x TLV320ADC6140)
# ==============================================================================
def reset_ti_hardware():
    """Performs the hardware GPIO reset sequence on gpiochip1 line 19 (Rock-4D)."""
    pin_no = 19
    print("[HW] Resetting TLV320ADC6140 array via GPIO (gpiochip1 line 19)...")
    chip = gpiod.Chip("gpiochip1")
    standby_pin = chip.get_line(pin_no)
    standby_pin.request(consumer="RESET", type=gpiod.LINE_REQ_DIR_OUT)

    try:
        standby_pin.set_value(1)
        time.sleep(1.0)
        standby_pin.set_value(0)
        time.sleep(1.0)
        standby_pin.set_value(1)
        time.sleep(1.0)
    finally:
        standby_pin.release()
        chip.close()

def build_chip_register_sequence(chip_idx: int, sample_rate: int, chip_gains_db: list) -> list:
    """
    Builds the exact ordered (register_name, value) initialization sequence for
    chip_idx (0..3) on Radxa Rock-4D with 16-slot TDM routing (0x00..0x0F) and
    all 4 PDM channels enabled (IN_CH_EN = 0xF0, ASI_OUT_CH_EN = 0xF0).
    """
    if sample_rate not in MST_CFG1_MAP:
        raise ValueError(
            f"Unsupported sample rate: {sample_rate} Hz. Valid: {list(MST_CFG1_MAP.keys())}"
        )

    mst_val = MST_CFG1_MAP[sample_rate]
    base_slot = chip_idx * 4
    pga_vals = [int(round(max(0, min(42, g)))) * 4 for g in chip_gains_db]

    return [
        ("PAGE_CFG", 0x00),
        ("SLEEP_CFG", 0x81),
        ("ASI_CFG0", 0x35),
        ("ASI_CFG1", 0x81),
        ("ASI_CH1", base_slot + 0),
        ("ASI_CH2", base_slot + 1),
        ("ASI_CH3", base_slot + 2),
        ("ASI_CH4", base_slot + 3),
        ("MST_CFG0", 0x07),
        ("MST_CFG1", mst_val),
        ("CLK_SRC", 0x00),
        ("CLKGEN_CFG0", 0x90),
        ("MISC", 0x40),
        ("GPIO_CFG0", 0xA2),
        ("GPO_CFG0", 0x00),
        ("GPI_CFG0", 0x00),
        ("CH1_CFG0", 0x00),
        ("CH1_CFG1", pga_vals[0]),
        ("CH1_CFG2", 0xC9),
        ("CH2_CFG0", 0x00),
        ("CH2_CFG1", pga_vals[1]),
        ("CH2_CFG2", 0xC9),
        ("CH3_CFG0", 0x00),
        ("CH3_CFG1", pga_vals[2]),
        ("CH3_CFG2", 0xC9),
        ("CH4_CFG0", 0x00),
        ("CH4_CFG1", pga_vals[3]),
        ("CH4_CFG2", 0xC9),
        ("IN_CH_EN", 0xF0),
        ("ASI_OUT_CH_EN", 0xF0),
        ("PAGE_CFG", 0x00),
        ("CLKGEN_CFG7", 0x82),
        ("PDMCLK_CFG", 0xC0),
        ("PWR_CFG", 0xE0),
    ]

def configure_tlv320_i2c(sample_rate: int, gains_db: list, i2c_bus: int = 8):
    """
    Resets the ADC array and writes the full 16-channel PDM + TDM + PGA
    configuration across all 4 TLV320ADC6140 chips (0x4C - 0x4F) over SMBus(8).
    """
    if len(gains_db) != 16:
        raise ValueError(f"Expected 16 gain values, received {len(gains_db)}")

    reset_ti_hardware()

    print(f"[I2C] Configuring 4 x TLV320ADC6140 on /dev/i2c-{i2c_bus} at {sample_rate} Hz...")
    with SMBus(i2c_bus) as bus:
        for chip_idx, chip_addr in enumerate(TLV320_ADDRS):
            chip_gains = gains_db[chip_idx * 4 : (chip_idx + 1) * 4]
            seq = build_chip_register_sequence(chip_idx, sample_rate, chip_gains)

            for reg_name, val in seq:
                bus.write_byte_data(chip_addr, TI_REG[reg_name], val, force=True)

            print(
                f"  [*] Chip 0x{chip_addr:02X} (Mics {chip_idx*4+1:02d}-{chip_idx*4+4:02d}, "
                f"TDM slots {chip_idx*4}-{chip_idx*4+3}): gains={chip_gains} dB | "
                f"MST_CFG1=0x{MST_CFG1_MAP[sample_rate]:02X} | PWR_CFG=0xE0"
            )

def power_down_tlv320(i2c_bus: int = 8):
    """Powers down the 4 TLV320ADC6140 chips and PDM microphones to save power before DSP & USB transfers."""
    print("[HW] Powering down TLV320ADC6140 array after capture...")
    try:
        with SMBus(i2c_bus) as bus:
            for chip_addr in TLV320_ADDRS:
                bus.write_byte_data(chip_addr, TI_REG["PWR_CFG"], 0x00, force=True)
                bus.write_byte_data(chip_addr, TI_REG["SLEEP_CFG"], 0x80, force=True)
    except Exception as e:
        print(f"[WARNING] Could not power down I2C ADCs cleanly: {e}", file=sys.stderr)

# ==============================================================================
# 4. RTC WAKE-UP ALARM & SAFE SHUTDOWN MANAGEMENT
# ==============================================================================
def calculate_next_wakeup(time_str: str, force_next_day: bool = False) -> datetime:
    """
    Computes the target datetime for POWER_ON_TIME (HH:MM format).
    - When force_next_day=True (after a recording session), always schedules tomorrow.
    - When force_next_day=False (--alarm mode), schedules today if >2 min away, else tomorrow.
    """
    if not time_str or ":" not in time_str:
        raise ValueError(f"Invalid POWER_ON_TIME='{time_str}'. Expected HH:MM format (e.g., 19:30).")

    hour_str, minute_str = time_str.split(":")
    now = datetime.now()
    target = now.replace(hour=int(hour_str), minute=int(minute_str), second=0, microsecond=0)

    if force_next_day or target <= now + timedelta(minutes=2):
        target += timedelta(days=1)

    return target

def schedule_rtc_and_shutdown(time_str: str, force_next_day: bool = False):
    """
    Programs the Radxa Rock-4D hardware RTC wakealarm, flushes and unmounts
    the exFAT USB drive safely, suspends the board, and reboots upon wake-up.
    """
    target = calculate_next_wakeup(time_str, force_next_day=force_next_day)
    target_epoch = int(target.timestamp())

    print(f"[RTC ALARM] Next wake-up scheduled for: {target.strftime('%Y-%m-%d %H:%M:%S')} (Epoch: {target_epoch})")

    os.sync()
    time.sleep(1.0)
    if os.path.ismount(MOUNT_POINT):
        print(f"[USB] Safely unmounting {MOUNT_POINT}...")
        subprocess.run(["sudo", "/usr/bin/umount", MOUNT_POINT], check=False)

    print("[RTC ALARM] Setting wakealarm and sleep mode system...")

    res = subprocess.run(
        ["sudo", "/usr/sbin/rtcwake", "-d", "/dev/rtc0", "-m", "mem", "-t", str(target_epoch)],
        capture_output=True,
        text=True,
    )

    if res.returncode != 0:
        print(f"[RTC ERROR] Failed to execute rtcwake: {res.stderr}", file=sys.stderr)
        sys.exit(1)

    print("[RTC ALARM] System woke up! Rebooting cleanly in 2 seconds...")
    time.sleep(2.0)
    subprocess.run(["sudo", "/usr/sbin/reboot"], check=True)
# ==============================================================================
# 5. USB AUTO-REMOUNT & SESSION DIRECTORY MANAGEMENT (DIRECT USB FOR 8H+)
# ==============================================================================
def ensure_usb_mounted(mount_point: str, label: str = USB_LABEL):
    """
    Comprueba si el USB responde realmente (no solo ismount). Si sufrió un
    microcorte y quedó en estado zombie (Errno 5), fuerza umount -l y lo remonta.
    """
    if os.path.ismount(mount_point):
        try:
            os.listdir(mount_point)
            return
        except OSError:
            print(f"[USB] {mount_point} stale/offline (I/O error). Forcing lazy unmount...")
            subprocess.run(["sudo", "/usr/bin/umount", "-l", mount_point], check=False)

    print(f"[USB] {mount_point} unmounted. Waiting 3s and remounting LABEL={label}...")
    time.sleep(3.0)
    subprocess.run(["sudo", "/usr/bin/mkdir", "-p", mount_point], check=False)

    for attempt in range(1, 5):
        res = subprocess.run(
            [
                "sudo",
                "/usr/bin/mount",
                "-o",
                f"uid={os.getuid()},gid={os.getgid()}",
                f"LABEL={label}",
                mount_point,
            ],
            capture_output=True,
            text=True,
        )
        if res.returncode == 0 and os.path.ismount(mount_point):
            print(f"[USB] Successfully remounted {mount_point} on attempt {attempt}.")
            return
        time.sleep(2.0)

    raise RuntimeError(f"Could not remount USB {label} at {mount_point}: {res.stderr}")


def prepare_session_directories(usb_base_path: str) -> dict:
    """
    Graba A_Format directamente en el USB para soportar sesiones de 8+ horas (~90 GB)
    y usa una carpeta temporal ligera en UFS para procesar un segmento cada vez.
    """
    ensure_usb_mounted(usb_base_path, label=USB_LABEL)

    now = datetime.now()
    usb_date_path = os.path.join(usb_base_path, now.strftime("%Y"), now.strftime("%m"), now.strftime("%d"))
    os.makedirs(usb_date_path, exist_ok=True)

    existing_indices = [
        int(d) for d in os.listdir(usb_date_path)
        if d.isdigit() and os.path.isdir(os.path.join(usb_date_path, d))
    ]
    next_idx = max(existing_indices, default=0) + 1
    usb_session_path = os.path.join(usb_date_path, str(next_idx))

    local_dsp_path = f"/home/rock/ambisonics_dsp_{now.strftime('%Y%m%d_%H%M%S')}"
    if os.path.exists(local_dsp_path):
        shutil.rmtree(local_dsp_path)

    dirs = {
        "usb_session": usb_session_path,
        "local_dsp": local_dsp_path,
        "A": os.path.join(usb_session_path, "A_Format"),  # Directo en USB
        "B": os.path.join(local_dsp_path, "B_Format"),      # Temporal en UFS
        "Bi": os.path.join(local_dsp_path, "Binaural"),     # Temporal en UFS
        "usb_B": os.path.join(usb_session_path, "B_Format"),
        "usb_Bi": os.path.join(usb_session_path, "Binaural"),
    }
    for key in ["usb_session", "A", "usb_B", "usb_Bi", "local_dsp", "B", "Bi"]:
        os.makedirs(dirs[key], exist_ok=True)

    return dirs

# ==============================================================================
# 6. CONTINUOUS A-FORMAT CAPTURE DIRECTLY TO USB (SMOOTH BUFFERING)
# ==============================================================================
def record_a_format_session(dirs: dict, conf: dict) -> list:
    """
    Graba A-Format directamente en el USB en segmentos de 10 minutos con búfer
    controlado (--buffer-time=2000000) para evitar ráfagas de escritura USB.
    """
    total_duration = conf["duration"]
    segment_sec = conf["segment_seconds"]
    fs = conf["sample_rate"]
    dev = conf["alsa_device"]

    stop_requested = False

    def handle_stop_signal(signum, frame):
        nonlocal stop_requested
        stop_requested = True
        print("\n[RECORDING] Stop signal received. Finalizing audio capture...")

    signal.signal(signal.SIGINT, handle_stop_signal)
    signal.signal(signal.SIGTERM, handle_stop_signal)

    base_pattern = os.path.join(dirs["A"], "%Y%m%d_%H%M%S_A.wav")
    cmd = [
        "arecord",
        "-D", dev,
        "-f", ALSA_FORMAT,
        "-r", str(fs),
        "-c", str(NUM_CHANNELS),
        "-t", "wav",
        "--buffer-time=2000000",
        "--period-time=250000",
        "--use-strftime",
    ]
    if total_duration > 0:
        cmd.extend(["-d", str(total_duration)])
    if segment_sec > 0:
        cmd.extend(["--max-file-time", str(segment_sec)])
    cmd.append(base_pattern)

    print(f"[RECORDING] Capturing directly to USB {dirs['A']} (total: {total_duration or 'continuous'}s, split: {segment_sec or 'none'}s)...")
    proc = subprocess.Popen(cmd)

    while proc.poll() is None:
        if stop_requested:
            proc.send_signal(signal.SIGINT)
            proc.wait()
            break
        time.sleep(0.5)

    signal.signal(signal.SIGINT, signal.default_int_handler)

    recorded_files = []
    for fname in sorted(os.listdir(dirs["A"])):
        if fname.endswith("_A.wav"):
            full_path = os.path.join(dirs["A"], fname)
            if os.path.getsize(full_path) > 1024:
                ts = fname.replace("_A.wav", "")
                recorded_files.append((ts, full_path))
            else:
                print(f"[WARNING] Segment {full_path} contains no valid audio data.", file=sys.stderr)

    return recorded_files
# ==============================================================================
# 7. DSP: HIGH-PASS FILTER + A-FORMAT -> B-FORMAT (ACN/SN3D + RIGID SPHERE EQ)
# ==============================================================================
def real_spherical_harmonics_sn3d(coords_xyz: np.ndarray, max_order: int) -> np.ndarray:
    """
    Computes the real spherical harmonics matrix Y using ACN channel ordering
    and SN3D normalization. Returns shape (N_mics, (max_order + 1)^2).
    """
    u = coords_xyz / np.linalg.norm(coords_xyz, axis=1, keepdims=True)
    x, y, z = u[:, 0], u[:, 1], u[:, 2]
    theta = np.arccos(np.clip(z, -1.0, 1.0))
    phi = np.arctan2(y, x)

    n_mics = len(coords_xyz)
    n_b_channels = (max_order + 1) ** 2
    Y = np.zeros((n_mics, n_b_channels), dtype=np.float64)

    for l in range(max_order + 1):
        for m in range(-l, l + 1):
            acn = l * l + l + m
            sn3d_factor = np.sqrt(4.0 * np.pi / (2.0 * l + 1.0))
            cs_phase = (-1) ** abs(m)
            if m == 0:
                Y[:, acn] = sn3d_factor * np.real(sph_harm(0, l, phi, theta))
            elif m > 0:
                Y[:, acn] = sn3d_factor * cs_phase * np.sqrt(2.0) * np.real(sph_harm(m, l, phi, theta))
            else:
                Y[:, acn] = sn3d_factor * cs_phase * np.sqrt(2.0) * np.imag(sph_harm(-m, l, phi, theta))
    return Y

def compute_fliege_encoding_matrix(
    coords_xyz: np.ndarray, weights: np.ndarray, max_order: int
) -> np.ndarray:
    """
    Computes the 3rd-order B-Format encoding matrix using Fliege-Maier
    spherical quadrature weights: M_enc = (Y^T W Y)^(-1) Y^T W.
    """
    Y = real_spherical_harmonics_sn3d(coords_xyz, max_order)
    W = np.diag(weights)
    YTW = Y.T @ W
    M_enc = np.linalg.solve(YTW @ Y, YTW)
    return M_enc

def design_rigid_sphere_radial_filters(
    max_order: int, radius: float, fs: int, n_fft: int = 2048, max_gain_db: float = 18.0
) -> np.ndarray:
    """
    Designs linear-phase FIR radial equalization filters to compensate for acoustic
    scattering on a rigid sphere of radius R using Tikhonov regularization.
    """
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / fs)
    kr = (2.0 * np.pi * freqs / SPEED_OF_SOUND) * radius
    beta = 10.0 ** (-max_gain_db / 20.0)
    fir_filters = np.zeros((max_order + 1, n_fft), dtype=np.float64)

    for l in range(max_order + 1):
        H_l = np.zeros_like(kr, dtype=np.complex128)
        for idx, x_val in enumerate(kr):
            if x_val < 1e-6:
                H_l[idx] = 1.0 if l == 0 else 0.0
            else:
                jn_p = spherical_jn(l, x_val, derivative=True)
                yn_p = spherical_yn(l, x_val, derivative=True)
                hn2_p = jn_p - 1j * yn_p
                H_l[idx] = (1j ** (l - 1)) / ((x_val ** 2) * hn2_p)

        W_eq = np.conj(H_l) / (np.abs(H_l) ** 2 + beta ** 2)
        W_eq[0] = 1.0 if l == 0 else 0.0

        ir = np.fft.ifftshift(np.fft.irfft(W_eq, n=n_fft)) * np.hanning(n_fft)
        fir_filters[l] = ir

    return fir_filters

def convert_a_to_b_format(path_a: str, path_b: str, conf: dict):
    """
    Converts 16-channel A-Format WAV into 3rd-order B-Format (ACN/SN3D) WAV
    using Fliege-Maier quadrature encoding and chunked overlap-add convolution.
    """
    fs = conf["sample_rate"]
    hp_hz = conf["highpass_hz"]
    radius = conf["sphere_radius"]
    max_gain = conf["max_gain_db"]

    print(f"[DSP B-FORMAT] Encoding {os.path.basename(path_b)} (Fliege-16, HPF={hp_hz}Hz, R={radius}m, MaxGain={max_gain}dB)...")
    M_enc = compute_fliege_encoding_matrix(FLIEGE_16_COORDS_MM, FLIEGE_16_WEIGHTS, AMBISONIC_ORDER)

    n_fft_fir = 2048
    fir_filters = design_rigid_sphere_radial_filters(
        AMBISONIC_ORDER, radius, fs, n_fft=n_fft_fir, max_gain_db=max_gain
    )

    channel_filters = np.zeros((NUM_CHANNELS, n_fft_fir), dtype=np.float64)
    for l in range(AMBISONIC_ORDER + 1):
        for m in range(-l, l + 1):
            channel_filters[l * l + l + m] = fir_filters[l]

    use_hpf = hp_hz > 0.0
    if use_hpf:
        sos_hpf = butter(4, hp_hz, btype="highpass", fs=fs, output="sos")
        zi_hpf = np.zeros((sos_hpf.shape[0], 2, NUM_CHANNELS), dtype=np.float64)

    info = sf.info(path_a)
    total_frames = info.frames
    chunk_frames = fs * 10
    overlap = n_fft_fir - 1
    group_delay = n_fft_fir // 2
    prev_tail = np.zeros((overlap, NUM_CHANNELS), dtype=np.float64)

    with sf.SoundFile(path_a, mode="r") as f_in, \
         sf.SoundFile(path_b, mode="w", samplerate=fs, channels=NUM_CHANNELS, subtype="PCM_32") as f_out:

        frames_read = 0
        while frames_read < total_frames:
            data_a = f_in.read(chunk_frames, dtype="float64", always_2d=True)
            n_read = len(data_a)
            if n_read == 0:
                break

            if use_hpf:
                data_a, zi_hpf = sosfilt(sos_hpf, data_a, axis=0, zi=zi_hpf)

            data_b_raw = data_a @ M_enc.T
            conv_in = np.vstack([prev_tail, data_b_raw])
            conv_out = np.zeros_like(conv_in)

            for ch in range(NUM_CHANNELS):
                conv_out[:, ch] = oaconvolve(conv_in[:, ch], channel_filters[ch], mode="full")[:len(conv_in)]

            if frames_read == 0:
                valid_chunk = conv_out[overlap + group_delay : overlap + n_read]
            else:
                valid_chunk = conv_out[overlap : overlap + n_read]

            prev_tail = data_b_raw[-overlap:]
            f_out.write(np.clip(valid_chunk, -0.999999, 0.999999))
            frames_read += n_read
# ==============================================================================
# 8. DSP: B-FORMAT -> STEREO BINAURAL DECODING
# ==============================================================================
def render_binaural_from_b_format(path_b: str, path_bi: str, fs: int):
    """
    Decodes 3rd-order B-Format (16ch ACN/SN3D) to stereo Binaural WAV using a
    24-node virtual Fibonacci loudspeaker array with max-rE weights and a
    spherical head acoustic shadow + Woodworth ITD model.
    """
    print(f"[DSP BINAURAL] Rendering {os.path.basename(path_bi)}...")

    n_speakers = 24
    indices = np.arange(n_speakers, dtype=np.float64) + 0.5
    phi_spk = np.pi * (1.0 + 5.0 ** 0.5) * indices
    z_spk = 1.0 - 2.0 * indices / n_speakers
    r_xy = np.sqrt(np.maximum(0.0, 1.0 - z_spk ** 2))
    spk_coords = np.column_stack([r_xy * np.cos(phi_spk), r_xy * np.sin(phi_spk), z_spk])

    Y_spk = real_spherical_harmonics_sn3d(spk_coords, AMBISONIC_ORDER)
    max_re_weights = np.zeros(NUM_CHANNELS)
    for l in range(AMBISONIC_ORDER + 1):
        g_l = np.cos(l * np.pi / (2.0 * AMBISONIC_ORDER + 2.0))
        for m in range(-l, l + 1):
            max_re_weights[l * l + l + m] = g_l

    D_dec = (Y_spk * max_re_weights) / n_speakers

    n_hrir = 256
    freqs = np.fft.rfftfreq(n_hrir, d=1.0 / fs)
    head_radius = 0.0875  # 8.75 cm
    hrir_L = np.zeros((n_speakers, n_hrir))
    hrir_R = np.zeros((n_speakers, n_hrir))

    ear_L = np.array([0.0, 1.0, 0.0])
    ear_R = np.array([0.0, -1.0, 0.0])

    for i, dir_v in enumerate(spk_coords):
        for ear_vec, hrir_target in [(ear_L, hrir_L), (ear_R, hrir_R)]:
            cos_theta = np.clip(np.dot(dir_v, ear_vec), -1.0, 1.0)
            theta_inc = np.arccos(cos_theta)

            if theta_inc <= np.pi / 2.0:
                delay_sec = (head_radius / SPEED_OF_SOUND) * (1.0 - cos_theta)
            else:
                delay_sec = (head_radius / SPEED_OF_SOUND) * (1.0 + (theta_inc - np.pi / 2.0))

            alpha = 1.075 + 0.925 * cos_theta
            tau = head_radius / (2.0 * SPEED_OF_SOUND)
            w = 2.0 * np.pi * freqs
            H_shadow = (1.0 + 1j * alpha * w * tau) / (1.0 + 1j * w * tau)

            phase_delay = np.exp(-1j * w * (delay_sec + (n_hrir // 4) / fs))
            hrir_target[i] = np.fft.irfft(H_shadow * phase_delay, n=n_hrir) * np.hanning(n_hrir)

    binaural_filters_L = D_dec.T @ hrir_L
    binaural_filters_R = D_dec.T @ hrir_R

    info = sf.info(path_b)
    total_frames = info.frames
    chunk_frames = fs * 10
    overlap = n_hrir - 1
    prev_tail = np.zeros((overlap, NUM_CHANNELS), dtype=np.float64)

    with sf.SoundFile(path_b, mode="r") as f_in, \
         sf.SoundFile(path_bi, mode="w", samplerate=fs, channels=2, subtype="PCM_32") as f_out:

        frames_read = 0
        while frames_read < total_frames:
            data_b = f_in.read(chunk_frames, dtype="float64", always_2d=True)
            n_read = len(data_b)
            if n_read == 0:
                break

            conv_in = np.vstack([prev_tail, data_b])
            ch_L = np.zeros(len(conv_in), dtype=np.float64)
            ch_R = np.zeros(len(conv_in), dtype=np.float64)

            for ch in range(NUM_CHANNELS):
                ch_L += oaconvolve(conv_in[:, ch], binaural_filters_L[ch], mode="full")[:len(conv_in)]
                ch_R += oaconvolve(conv_in[:, ch], binaural_filters_R[ch], mode="full")[:len(conv_in)]

            stereo = np.column_stack([ch_L, ch_R])[overlap : overlap + n_read]
            prev_tail = data_b[-overlap:]

            f_out.write(np.clip(stereo, -0.999999, 0.999999))
            frames_read += n_read

# ==============================================================================
# 9. MAIN ENTRY POINT (LONG-DURATION DIRECT USB + SEGMENT-BY-SEGMENT DSP)
# ==============================================================================
def main():
    parser = argparse.ArgumentParser(description="Autonomous 3rd-Order Ambisonics Recorder (Radxa Rock-4D)")
    parser.add_argument(
        "duration_override",
        nargs="?",
        type=int,
        default=None,
        help="Optional duration in seconds (forces a test recording even if recorder=no)",
    )
    parser.add_argument(
        "--alarm",
        action="store_true",
        help="Schedule the next RTC wake-up time (POWER_ON_TIME) and enter sleep mode immediately",
    )
    args = parser.parse_args()

    try:
        ensure_usb_mounted(MOUNT_POINT, label=USB_LABEL)
        conf = load_configuration(CONFIG_PATH)

        if args.alarm:
            print("=== RTC ALARM MODE (--alarm) ===")
            schedule_rtc_and_shutdown(conf["power_on_time"], force_next_day=False)
            sys.exit(0)

        force_run = args.duration_override is not None
        if force_run:
            conf["duration"] = args.duration_override

        if not conf["recorder"] and not force_run:
            print("[INFO] 'recorder = no' in rock-4d_ambisonics.conf. Recorder idle.")
            sys.exit(0)

        dirs = prepare_session_directories(MOUNT_POINT)
        print(f"=== Ambisonics Session Started: {dirs['usb_session']} ===")

        # 1. Reset hardware via GPIO and initialize 4 x TLV320ADC6140 over I2C
        configure_tlv320_i2c(
            sample_rate=conf["sample_rate"],
            gains_db=conf["channel_gains_db"],
            i2c_bus=conf["i2c_bus"],
        )

        # 2. Capture all 10-min A-Format segments directly to USB (48 files in 8 hours)
        recorded_a_files = record_a_format_session(dirs, conf)
        if not recorded_a_files:
            raise RuntimeError("No valid A-Format audio segments were recorded.")

        # 2.5 Power down the 4 ADCs and 16 microphones before DSP & USB transfers
        power_down_tlv320(i2c_bus=conf["i2c_bus"])

        # 3. Post-process segment by segment (keeps UFS usage under 4 GB even for 8h+)
        print(f"=== Post-processing {len(recorded_a_files)} segments one by one ===")
        for idx, (ts, path_a) in enumerate(recorded_a_files, start=1):
            print(f"--- Processing segment {idx}/{len(recorded_a_files)}: {ts} ---")
            ensure_usb_mounted(MOUNT_POINT, label=USB_LABEL)

            local_b = os.path.join(dirs["B"], f"{ts}_B.wav")
            local_bi = os.path.join(dirs["Bi"], f"{ts}_Bi.wav")

            if conf["generate_b_format"] or conf["generate_binaural"]:
                convert_a_to_b_format(path_a, local_b, conf)

            if conf["generate_binaural"]:
                render_binaural_from_b_format(local_b, local_bi, conf["sample_rate"])
                if not conf["generate_b_format"] and os.path.exists(local_b):
                    os.remove(local_b)

            # Transfer this segment's outputs to USB and delete from local UFS immediately
            ensure_usb_mounted(MOUNT_POINT, label=USB_LABEL)
            os.makedirs(dirs["usb_B"], exist_ok=True)
            os.makedirs(dirs["usb_Bi"], exist_ok=True)

            if conf["generate_b_format"] and os.path.exists(local_b):
                shutil.copyfile(local_b, os.path.join(dirs["usb_B"], f"{ts}_B.wav"))
                os.remove(local_b)
            if conf["generate_binaural"] and os.path.exists(local_bi):
                shutil.copyfile(local_bi, os.path.join(dirs["usb_Bi"], f"{ts}_Bi.wav"))
                os.remove(local_bi)

        os.sync()
        shutil.rmtree(dirs["local_dsp"], ignore_errors=True)
        print("=== Long-duration Recording and DSP processing completed ===")

        # 4. Schedule next day's RTC wake-up and enter sleep mode if in autonomous mode
        if conf["recorder"] and conf["power_on_time"]:
            schedule_rtc_and_shutdown(conf["power_on_time"], force_next_day=True)
        else:
            os.sync()
            print("[INFO] Manual test finished (recorder=no). System remains powered on.")

    except Exception as e:
        print(f"[CRITICAL ERROR] {e}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
