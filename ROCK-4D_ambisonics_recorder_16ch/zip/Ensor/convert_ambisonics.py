#!/usr/bin/env python3
"""
Standalone 3rd-Order Ambisonics Batch Converter (A-Format -> B-Format & Binaural).
Recursively finds all 16-channel Fliege-Maier A-Format WAV files (*_A.wav) under
a source path and writes 3rd-order B-Format (ACN/SN3D) and/or stereo Binaural
WAV files to the destination path, skipping already converted or corrupted files.
"""

import os
import sys
import argparse
import numpy as np
import soundfile as sf
from scipy.special import sph_harm, spherical_jn, spherical_yn
from scipy.signal import oaconvolve, butter, sosfilt

# ==============================================================================
# 1. PHYSICAL & GEOMETRIC CONSTANTS (FLIEGE-MAIER 16-NODE SPHERE, R = 75 mm)
# ==============================================================================
NUM_CHANNELS = 16
AMBISONIC_ORDER = 3
SPEED_OF_SOUND = 343.0  # m/s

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

FLIEGE_16_WEIGHTS = np.array([
    0.755674118356721, 0.755673975187776, 0.755674013381465, 0.874570763750276,
    0.874570753060101, 0.755673876104811, 0.755673961615957, 0.755673979483462,
    0.755674124026700, 0.755673985216451, 0.755673818818350, 0.874570818789155,
    0.755673916307309, 0.755674020114415, 0.874570596431787, 0.755673893711746,
], dtype=np.float64)

# ==============================================================================
# 2. AMBISONICS ENCODING & RIGID SPHERE RADIAL FILTERS
# ==============================================================================
def real_spherical_harmonics_sn3d(coords_xyz: np.ndarray, max_order: int) -> np.ndarray:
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

def compute_fliege_encoding_matrix(coords_xyz: np.ndarray, weights: np.ndarray, max_order: int) -> np.ndarray:
    Y = real_spherical_harmonics_sn3d(coords_xyz, max_order)
    W = np.diag(weights)
    YTW = Y.T @ W
    return np.linalg.solve(YTW @ Y, YTW)

def design_rigid_sphere_radial_filters(
    max_order: int, radius: float, fs: int, n_fft: int = 2048, max_gain_db: float = 18.0
) -> np.ndarray:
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

def convert_a_to_b_format(path_a: str, path_b: str, hp_hz: float, radius: float, max_gain: float):
    info = sf.info(path_a)
    fs = info.samplerate
    if info.channels != NUM_CHANNELS:
        raise ValueError(f"Expected {NUM_CHANNELS} channels in {path_a}, found {info.channels}")

    print(f"  [B-FORMAT] Encoding -> {os.path.basename(path_b)} (fs={fs}Hz, HPF={hp_hz}Hz, R={radius}m, MaxGain={max_gain}dB)")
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
# 3. STEREO BINAURAL DECODING
# ==============================================================================
def render_binaural_from_b_format(path_b: str, path_bi: str):
    info = sf.info(path_b)
    fs = info.samplerate
    print(f"  [BINAURAL] Rendering -> {os.path.basename(path_bi)}")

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
    head_radius = 0.0875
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
# 4. RECURSIVE CLI BATCH PROCESSOR (SKIP EXISTING & CORRUPTED FILES)
# ==============================================================================
def find_a_format_files_recursive(input_path: str) -> list:
    """Busca recursivamente todos los *_A.wav dentro de cualquier subcarpeta."""
    if not os.path.exists(input_path):
        raise FileNotFoundError(f"Input path does not exist: {input_path}")

    if os.path.isfile(input_path):
        return [input_path]

    found = []
    for root, _, files in os.walk(input_path):
        for f in sorted(files):
            if f.lower().endswith("_a.wav"):
                found.append(os.path.join(root, f))
    return sorted(found)

def is_valid_audio_file(filepath: str) -> bool:
    """Comprueba que el archivo exista y contenga datos reales (> 1 KB)."""
    return os.path.exists(filepath) and os.path.getsize(filepath) > 1024

def main():
    parser = argparse.ArgumentParser(
        description="Recursive batch converter for 16-channel A-Format WAV files to 3rd-order B-Format and Binaural."
    )
    parser.add_argument(
        "input_path",
        help="Root folder (e.g., /media/rock/Ensor384/2026), session folder, or single *_A.wav file",
    )
    parser.add_argument(
        "output_path",
        help="Destination root directory where mirrored B_Format and Binaural folders will be created",
    )
    parser.add_argument("--hpf", type=float, default=45.0, help="High-pass filter cutoff in Hz (default: 45.0)")
    parser.add_argument("--radius", type=float, default=0.075, help="Sphere radius in meters (default: 0.075)")
    parser.add_argument("--max-gain", type=float, default=18.0, help="Max radial EQ gain in dB (default: 18.0)")
    parser.add_argument("--no-bformat", action="store_true", help="Do not keep B-Format files (only generate Binaural)")
    parser.add_argument("--no-binaural", action="store_true", help="Do not generate Binaural files (only B-Format)")
    parser.add_argument("--force", action="store_true", help="Overwrite existing output files instead of skipping them")

    args = parser.parse_args()

    if args.no_bformat and args.no_binaural:
        print("[ERROR] Cannot disable both B-Format and Binaural outputs.", file=sys.stderr)
        sys.exit(1)

    a_files = find_a_format_files_recursive(args.input_path)
    if not a_files:
        print(f"[ERROR] No *_A.wav files found under: {args.input_path}", file=sys.stderr)
        sys.exit(1)

    input_root = os.path.abspath(args.input_path)
    output_root = os.path.abspath(args.output_path)

    skipped_count = 0
    processed_count = 0
    error_count = 0

    print(f"=== Found {len(a_files)} A-Format file(s) ===")
    for idx, path_a in enumerate(a_files, start=1):
        abs_a = os.path.abspath(path_a)
        base_name = os.path.basename(abs_a)
        stem = base_name[:-6] if base_name.lower().endswith("_a.wav") else os.path.splitext(base_name)[0]

        parent_dir = os.path.dirname(abs_a)
        if os.path.basename(parent_dir) == "A_Format":
            session_dir = os.path.dirname(parent_dir)
        else:
            session_dir = parent_dir

        rel_session = "" if os.path.isfile(input_root) else os.path.relpath(session_dir, input_root)
        target_session = os.path.normpath(os.path.join(output_root, rel_session))

        dir_b = os.path.join(target_session, "B_Format")
        dir_bi = os.path.join(target_session, "Binaural")
        path_b = os.path.join(dir_b, f"{stem}_B.wav")
        path_bi = os.path.join(dir_bi, f"{stem}_Bi.wav")

        need_b = not args.no_bformat
        need_bi = not args.no_binaural

        has_b = is_valid_audio_file(path_b)
        has_bi = is_valid_audio_file(path_bi)

        if not args.force:
            if (not need_b or has_b) and (not need_bi or has_bi):
                print(f"[{idx}/{len(a_files)}] [SKIP] Already converted: {rel_session}/{base_name}")
                skipped_count += 1
                continue

        print(f"\n[{idx}/{len(a_files)}] Processing {rel_session}/{base_name}...")

        try:
            if need_b or need_bi:
                os.makedirs(dir_b, exist_ok=True)
            if need_bi:
                os.makedirs(dir_bi, exist_ok=True)

            if args.force or not has_b:
                convert_a_to_b_format(abs_a, path_b, hp_hz=args.hpf, radius=args.radius, max_gain=args.max_gain)
            else:
                print(f"  [B-FORMAT] Using existing {os.path.basename(path_b)}")

            if need_bi:
                if args.force or not has_bi:
                    render_binaural_from_b_format(path_b, path_bi)
                else:
                    print(f"  [BINAURAL] Using existing {os.path.basename(path_bi)}")

                if args.no_bformat and os.path.exists(path_b):
                    os.remove(path_b)

            processed_count += 1

        except Exception as e:
            print(f"  [WARNING] Skipping corrupted/unreadable file {base_name}: {e}", file=sys.stderr)
            for tmp_out in (path_b, path_bi):
                if os.path.exists(tmp_out) and os.path.getsize(tmp_out) <= 1024:
                    os.remove(tmp_out)
            error_count += 1

    print(f"\n=== Batch finished: {processed_count} processed, {skipped_count} skipped, {error_count} corrupted/failed ===")

if __name__ == "__main__":
    main()
