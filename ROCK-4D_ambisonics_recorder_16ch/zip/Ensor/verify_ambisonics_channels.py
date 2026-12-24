#!/usr/bin/env python3
"""
Real-time 16-Channel MEMS & Spatial Direction Verifier (Radxa Rock-4D).
- Measures individual RMS/Peak levels for all 16 TDM slots (Mics 1..16)
- Identifies the loudest capsule when tapping or speaking near each mic
- Computes live 1st-Order Ambisonics (W, Y, Z, X) Direction of Arrival (Azimuth & Elevation)
  to verify that physical wiring matches FLIEGE_16_COORDS_MM.
"""

import os
import sys
import time
import argparse
import subprocess
import configparser
import numpy as np
from scipy.special import sph_harm
from scipy.signal import butter, sosfilt

import gpiod
from smbus2 import SMBus

# ==============================================================================
# 1. HARDWARE & FLIEGE-MAIER 16-NODE CONSTANTS (r = 75 mm)
# ==============================================================================
MOUNT_POINT = "/media/rock/Ensor384"
CONFIG_PATH = os.path.join(MOUNT_POINT, "rock-4d_ambisonics.conf")
NUM_CHANNELS = 16
TLV320_ADDRS = [0x4C, 0x4D, 0x4E, 0x4F]

TI_REG = {
    "PAGE_CFG": 0x00, "SLEEP_CFG": 0x02, "ASI_CFG0": 0x07, "ASI_CFG1": 0x08,
    "ASI_CH1": 0x0B, "ASI_CH2": 0x0C, "ASI_CH3": 0x0D, "ASI_CH4": 0x0E,
    "MST_CFG0": 0x13, "MST_CFG1": 0x14, "CLK_SRC": 0x16, "CLKGEN_CFG0": 0x17,
    "CLKGEN_CFG7": 0x1E, "PDMCLK_CFG": 0x1F, "GPIO_CFG0": 0x21, "GPO_CFG0": 0x22,
    "GPI_CFG0": 0x2B, "MISC": 0x04,
    "CH1_CFG0": 0x3C, "CH1_CFG1": 0x3D, "CH1_CFG2": 0x3E,
    "CH2_CFG0": 0x41, "CH2_CFG1": 0x42, "CH2_CFG2": 0x43,
    "CH3_CFG0": 0x46, "CH3_CFG1": 0x47, "CH3_CFG2": 0x48,
    "CH4_CFG0": 0x4B, "CH4_CFG1": 0x4C, "CH4_CFG2": 0x4D,
    "IN_CH_EN": 0x73, "ASI_OUT_CH_EN": 0x74, "PWR_CFG": 0x75,
}

MST_CFG1_MAP = {48000: 0x44, 96000: 0x54, 192000: 0x64, 384000: 0x74}

FLIEGE_16_COORDS_MM = np.array([
    [   0.000000000000,    0.000000000000,   75.000000000000],  # Mic 1  (Top / +Z)
    [  56.548411805475,    0.000000000000,   49.267404257550],  # Mic 2  (Front-Up / +X,+Z)
    [  29.268160155300,   60.452405621550,  -33.374862631800],  # Mic 3  (Front-Left-Down)
    [  37.115220174900,   -9.589119067950,  -64.463239345200],  # Mic 4  (Front-Down)
    [  26.662760548950,   60.481809215550,   35.440766835900],  # Mic 5  (Front-Left-Up)
    [ -33.479788276575,   65.961080078400,  -12.379002053625],  # Mic 6  (Back-Left)
    [  12.659329658025,  -65.961076584825,  -33.374807091375],  # Mic 7  (Right-Down)
    [  71.277752023950,   19.779833801175,  -12.379024243125],  # Mic 8  (Front / +X)
    [ -44.390141482050,  -60.452416740150,    0.143699260425],  # Mic 9  (Back-Right)
    [ -39.546939329700,   44.505652597725,   45.610157602275],  # Mic 10 (Back-Left-Up)
    [ -56.155781319525,  -19.779831980325,   45.610157544375],  # Mic 11 (Back-Up)
    [ -72.984863458950,    9.589124919450,  -14.361698686425],  # Mic 12 (Back / -X)
    [ -19.528591350825,   29.540601998025,  -66.113440036425],  # Mic 13 (Back-Down)
    [  60.367435617975,  -44.505640901475,    0.143683193850],  # Mic 14 (Front-Right)
    [   9.206879134650,  -60.481803386025,   43.384154201400],  # Mic 15 (Right-Up)
    [ -37.019853104850,  -29.540621360625,  -58.153952279475],  # Mic 16 (Back-Right-Down)
], dtype=np.float64)

FLIEGE_16_WEIGHTS = np.array([
    0.755674118356721, 0.755673975187776, 0.755674013381465, 0.874570763750276,
    0.874570753060101, 0.755673876104811, 0.755673961615957, 0.755673979483462,
    0.755674124026700, 0.755673985216451, 0.755673818818350, 0.874570818789155,
    0.755673916307309, 0.755674020114415, 0.874570596431787, 0.755673893711746,
], dtype=np.float64)


# ==============================================================================
# 2. HARDWARE INIT & ENCODING HELPERS
# ==============================================================================
def init_hardware_if_requested(conf_path: str):
    """Initializes GPIO and 4 x TLV320ADC6140 chips using settings from .conf."""
    cfg = configparser.ConfigParser()
    if os.path.exists(conf_path):
        cfg.read(conf_path, encoding="utf-8")

    fs = cfg.getint("RECORDING", "sample_rate", fallback=48000)
    i2c_bus = cfg.getint("ACOUSTICS", "i2c_bus", fallback=8)
    gains = [
        float(np.clip(cfg.getfloat("ACOUSTICS", f"channel_{ch}", fallback=36.0), 0.0, 42.0))
        for ch in range(1, NUM_CHANNELS + 1)
    ]

    chip = gpiod.Chip("gpiochip1")
    pin = chip.get_line(19)
    pin.request(consumer="RESET", type=gpiod.LINE_REQ_DIR_OUT)
    try:
        pin.set_value(1)
        time.sleep(0.5)
        pin.set_value(0)
        time.sleep(0.5)
        pin.set_value(1)
        time.sleep(0.5)
    finally:
        pin.release()
        chip.close()

    mst_val = MST_CFG1_MAP[fs]
    with SMBus(i2c_bus) as bus:
        for idx, addr in enumerate(TLV320_ADDRS):
            base = idx * 4
            pga = [int(round(g)) * 4 for g in gains[base:base + 4]]
            seq = [
                ("PAGE_CFG", 0x00), ("SLEEP_CFG", 0x81), ("ASI_CFG0", 0x35), ("ASI_CFG1", 0x81),
                ("ASI_CH1", base), ("ASI_CH2", base + 1), ("ASI_CH3", base + 2), ("ASI_CH4", base + 3),
                ("MST_CFG0", 0x07), ("MST_CFG1", mst_val), ("CLK_SRC", 0x00), ("CLKGEN_CFG0", 0x90),
                ("MISC", 0x40), ("GPIO_CFG0", 0xA2), ("GPO_CFG0", 0x00), ("GPI_CFG0", 0x00),
                ("CH1_CFG0", 0x00), ("CH1_CFG1", pga[0]), ("CH1_CFG2", 0xC9),
                ("CH2_CFG0", 0x00), ("CH2_CFG1", pga[1]), ("CH2_CFG2", 0xC9),
                ("CH3_CFG0", 0x00), ("CH3_CFG1", pga[2]), ("CH3_CFG2", 0xC9),
                ("CH4_CFG0", 0x00), ("CH4_CFG1", pga[3]), ("CH4_CFG2", 0xC9),
                ("IN_CH_EN", 0xF0), ("ASI_OUT_CH_EN", 0xF0), ("PAGE_CFG", 0x00),
                ("CLKGEN_CFG7", 0x82), ("PDMCLK_CFG", 0xC0), ("PWR_CFG", 0xE0),
            ]
            for reg, val in seq:
                bus.write_byte_data(addr, TI_REG[reg], val, force=True)
def build_foa_encoding_matrix() -> np.ndarray:
    """Builds the 4x16 1st-Order Ambisonics (W, Y, Z, X) encoding matrix."""
    u = FLIEGE_16_COORDS_MM / np.linalg.norm(FLIEGE_16_COORDS_MM, axis=1, keepdims=True)
    theta = np.arccos(np.clip(u[:, 2], -1.0, 1.0))
    phi = np.arctan2(u[:, 1], u[:, 0])

    Y = np.zeros((NUM_CHANNELS, 4), dtype=np.float64)
    for l in range(2):
        for m in range(-l, l + 1):
            acn = l * l + l + m
            sn3d = np.sqrt(4.0 * np.pi / (2.0 * l + 1.0))
            cs = (-1) ** abs(m)
            if m == 0:
                Y[:, acn] = sn3d * np.real(sph_harm(0, l, phi, theta))
            elif m > 0:
                Y[:, acn] = sn3d * cs * np.sqrt(2.0) * np.real(sph_harm(m, l, phi, theta))
            else:
                Y[:, acn] = sn3d * cs * np.sqrt(2.0) * np.imag(sph_harm(-m, l, phi, theta))

    W = np.diag(FLIEGE_16_WEIGHTS)
    YTW = Y.T @ W
    return np.linalg.solve(YTW @ Y, YTW)


def coords_to_az_el(xyz: np.ndarray) -> tuple:
    """Converts Cartesian [x, y, z] to Ambisonics Azimuth (+Left) and Elevation (+Up) in degrees."""
    x, y, z = xyz / np.linalg.norm(xyz)
    az = np.degrees(np.arctan2(y, x))
    el = np.degrees(np.arcsin(np.clip(z, -1.0, 1.0)))
    return az, el


# ==============================================================================
# 3. LIVE DIAGNOSTIC LOOP
# ==============================================================================
def run_live_verifier(device: str, fs: int, threshold_dbfs: float):
    M_foa = build_foa_encoding_matrix()
    sos_bp = butter(4, [200.0, 4000.0], btype="bandpass", fs=fs, output="sos")
    zi_bp = np.zeros((sos_bp.shape[0], 2, NUM_CHANNELS), dtype=np.float64)

    block_frames = int(fs * 0.25)  # 250 ms refresh rate
    bytes_per_block = block_frames * NUM_CHANNELS * 4  # S32_LE = 4 bytes/sample

    cmd = [
        "arecord", "-D", device, "-f", "S32_LE",
        "-r", str(fs), "-c", str(NUM_CHANNELS), "-t", "raw", "-q"
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    print("=== LIVE 16-CH AMBISONICS CHANNEL & DIRECTION VERIFIER ===")
    print("Convención Ambisonics: +X (0° Az) = Frente | +Y (+90° Az) = Izquierda | +Z (+90° El) = Arriba")
    print("Da un chasquido, palmada o habla cerca de cada cápsula. Pulsa Ctrl+C para salir.\n")

    try:
        while True:
            raw_bytes = proc.stdout.read(bytes_per_block)
            if len(raw_bytes) < bytes_per_block:
                break

            samples = np.frombuffer(raw_bytes, dtype=np.int32).reshape(-1, NUM_CHANNELS)
            audio = samples.astype(np.float64) / 2147483648.0
            audio_filt, zi_bp = sosfilt(sos_bp, audio, axis=0, zi=zi_bp)

            # 1. Per-channel RMS level (dBFS)
            rms = np.sqrt(np.mean(audio_filt ** 2, axis=0)) + 1e-12
            dbfs = 20.0 * np.log10(rms)
            loudest_idx = int(np.argmax(dbfs))
            loudest_db = dbfs[loudest_idx]

            # 2. 1st-Order Ambisonics Intensity Vector -> Direction of Arrival (DoA)
            # ACN 0=W, 1=Y (+Left), 2=Z (+Up), 3=X (+Front)
            B_foa = audio_filt @ M_foa.T
            W_sig = B_foa[:, 0]
            I_y = np.mean(W_sig * B_foa[:, 1])
            I_z = np.mean(W_sig * B_foa[:, 2])
            I_x = np.mean(W_sig * B_foa[:, 3])

            doa_az = np.degrees(np.arctan2(I_y, I_x))
            doa_el = np.degrees(np.arctan2(I_z, np.hypot(I_x, I_y)))

            # Expected angle of the loudest physical capsule
            exp_az, exp_el = coords_to_az_el(FLIEGE_16_COORDS_MM[loudest_idx])

            # 3. Render compact status line
            bars = "".join(
                f"{i+1:02d}:{'#' if dbfs[i] > threshold_dbfs else '.'}"
                for i in range(NUM_CHANNELS)
            )
            sys.stdout.write(f"\r[{bars}] ")

            if loudest_db > threshold_dbfs:
                sys.stdout.write(
                    f"ACTIVO -> Mic {loudest_idx+1:02d} ({loudest_db:5.1f} dBFS) | "
                    f"DoA Detectada: Az={doa_az:+6.1f}°, El={doa_el:+5.1f}° "
                    f"(Esperada Mic {loudest_idx+1:02d}: Az={exp_az:+6.1f}°, El={exp_el:+5.1f}°)   "
                )
            else:
                sys.stdout.write(
                    f"Silencio (Max: Mic {loudest_idx+1:02d} a {loudest_db:5.1f} dBFS)                        "
                )
            sys.stdout.flush()

    except KeyboardInterrupt:
        print("\n\n[INFO] Verificación finalizada.")
    finally:
        proc.terminate()
        proc.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Verify 16-ch MEMS wiring & Ambisonics DoA")
    parser.add_argument("--init", action="store_true", help="Reset GPIO & initialize TLV320ADC6140 via I2C first")
    parser.add_argument("--device", default="hw:CARD=sai2tdm16master,DEV=0", help="ALSA capture device")
    parser.add_argument("--rate", type=int, default=48000, help="Sample rate in Hz")
    parser.add_argument("--thresh", type=float, default=-45.0, help="Trigger threshold in dBFS (default: -45 dB)")
    args = parser.parse_args()

    if args.init:
        print("[HW] Inicializando GPIO e I2C de los 4 x TLV320ADC6140...")
        init_hardware_if_requested(CONFIG_PATH)

    run_live_verifier(device=args.device, fs=args.rate, threshold_dbfs=args.thresh)
