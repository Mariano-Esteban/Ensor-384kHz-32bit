#!/usr/bin/env python3
"""
3rd-Order Ambisonics (ACN/SN3D) Offline Post-Processor.
- rotate : Rotate 3D soundfield (Yaw, Pitch, Roll in degrees) preserving 3rd-order resolution
- mic    : Extract directional virtual microphones (mono or stereo pair) steered to any Az & El
- scan   : Scan a spherical beamforming grid to detect the peak acoustic event (Time, Az, El)
- track  : Dynamically steer a virtual 3rd-order microphone to follow a moving sound source
           with smooth 3D trajectory filtering and click-free sample-level weight interpolation.
"""

import os
import csv
import argparse
import numpy as np
import soundfile as sf
from scipy.special import sph_harm
from scipy.spatial.transform import Rotation
from scipy.signal import butter, sosfilt

AMBISONIC_ORDER = 3
NUM_CHANNELS = 16


# ==============================================================================
# 1. SPHERICAL HARMONICS & SPATIAL TRANSFORMATION MATRICES (ACN / SN3D)
# ==============================================================================
def real_spherical_harmonics_sn3d(dirs_xyz: np.ndarray, max_order: int = 3) -> np.ndarray:
    """Computes real spherical harmonics matrix Y (ACN ordering, SN3D normalization)."""
    u = dirs_xyz / np.linalg.norm(dirs_xyz, axis=1, keepdims=True)
    x, y, z = u[:, 0], u[:, 1], u[:, 2]
    theta = np.arccos(np.clip(z, -1.0, 1.0))
    phi = np.arctan2(y, x)

    n_dirs = len(dirs_xyz)
    n_ch = (max_order + 1) ** 2
    Y = np.zeros((n_dirs, n_ch), dtype=np.float64)

    for l in range(max_order + 1):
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
    return Y


def generate_fibonacci_sphere(n_pts: int) -> np.ndarray:
    """Generates quasi-uniform unit vectors on the sphere."""
    idx = np.arange(n_pts, dtype=np.float64) + 0.5
    phi = np.pi * (1.0 + 5.0 ** 0.5) * idx
    z = 1.0 - 2.0 * idx / n_pts
    r_xy = np.sqrt(np.maximum(0.0, 1.0 - z ** 2))
    return np.column_stack([r_xy * np.cos(phi), r_xy * np.sin(phi), z])


def compute_3d_rotation_matrix(yaw_deg: float, pitch_deg: float, roll_deg: float) -> np.ndarray:
    """Computes the exact 16x16 3rd-order Ambisonics rotation matrix (Z-Y-X)."""
    dirs = generate_fibonacci_sphere(64)
    rot = Rotation.from_euler("ZYX", [yaw_deg, pitch_deg, roll_deg], degrees=True)
    dirs_rot = rot.apply(dirs)

    Y_orig = real_spherical_harmonics_sn3d(dirs, AMBISONIC_ORDER)
    Y_rot = real_spherical_harmonics_sn3d(dirs_rot, AMBISONIC_ORDER)

    R_hoa, _, _, _ = np.linalg.lstsq(Y_orig, Y_rot, rcond=None)
    return R_hoa.T


def compute_virtual_mic_weights_from_vec(dir_xyz: np.ndarray, pattern: str = "max_re") -> np.ndarray:
    """Computes the 16-element normalized decoding vector for a 3D unit direction vector."""
    u = dir_xyz.reshape(1, 3) / np.linalg.norm(dir_xyz)
    y_vec = real_spherical_harmonics_sn3d(u, AMBISONIC_ORDER)[0]

    order_gains = np.zeros(NUM_CHANNELS)
    for l in range(AMBISONIC_ORDER + 1):
        if pattern == "max_re":
            g_l = np.cos(l * np.pi / (2.0 * AMBISONIC_ORDER + 2.0))
        elif pattern == "cardioid":
            g_l = [1.0, 0.75, 0.375, 0.09375][l]
        else:
            g_l = 1.0

        for m in range(-l, l + 1):
            order_gains[l * l + l + m] = g_l

    w = y_vec * order_gains
    return w / np.dot(w, y_vec)


def compute_virtual_mic_weights(az_deg: float, el_deg: float, pattern: str = "max_re") -> np.ndarray:
    """Computes the 16-element decoding vector to steer a virtual microphone toward (az_deg, el_deg)."""
    az = np.radians(az_deg)
    el = np.radians(el_deg)
    dir_xyz = np.array([np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)])
    return compute_virtual_mic_weights_from_vec(dir_xyz, pattern=pattern)
# ==============================================================================
# 2. AUTOMATIC SPHERICAL SCANNING & DYNAMIC SOURCE TRACKING
# ==============================================================================
def scan_peak_source(input_path: str, low_hz: float = 300.0, high_hz: float = 6000.0,
                     window_sec: float = 0.25, n_grid: int = 128) -> dict:
    """Scans the B-Format file across a 128-point grid to find the loudest event."""
    info = sf.info(input_path)
    if info.channels != NUM_CHANNELS:
        raise ValueError(f"Expected 16-channel B-Format WAV, got {info.channels} channels.")

    fs = info.samplerate
    dirs = generate_fibonacci_sphere(n_grid)
    Y_grid = real_spherical_harmonics_sn3d(dirs, AMBISONIC_ORDER)

    max_re = np.zeros(NUM_CHANNELS)
    for l in range(AMBISONIC_ORDER + 1):
        g_l = np.cos(l * np.pi / (2.0 * AMBISONIC_ORDER + 2.0))
        for m in range(-l, l + 1):
            max_re[l * l + l + m] = g_l

    W_grid = Y_grid * max_re
    W_grid /= np.sum(W_grid * Y_grid, axis=1, keepdims=True)

    sos_bp = butter(4, [low_hz, min(high_hz, fs * 0.48)], btype="bandpass", fs=fs, output="sos")
    zi_bp = np.zeros((sos_bp.shape[0], 2, NUM_CHANNELS), dtype=np.float64)

    win_frames = max(1, int(fs * window_sec))
    chunk_frames = win_frames * 40

    best_rms_db = -999.0
    best_time_sec = 0.0
    best_dir_idx = 0
    top_events = []

    frames_processed = 0
    with sf.SoundFile(input_path, mode="r") as f_in:
        while True:
            data = f_in.read(chunk_frames, dtype="float64", always_2d=True)
            if len(data) == 0:
                break

            data_filt, zi_bp = sosfilt(sos_bp, data, axis=0, zi=zi_bp)
            n_windows = len(data_filt) // win_frames

            for w_idx in range(n_windows):
                seg = data_filt[w_idx * win_frames : (w_idx + 1) * win_frames]
                beams = seg @ W_grid.T
                db_beams = 20.0 * np.log10(np.sqrt(np.mean(beams ** 2, axis=0)) + 1e-12)

                peak_idx = int(np.argmax(db_beams))
                peak_db = float(db_beams[peak_idx])
                t_sec = (frames_processed + w_idx * win_frames) / fs

                d_vec = dirs[peak_idx]
                az = float(np.degrees(np.arctan2(d_vec[1], d_vec[0])))
                el = float(np.degrees(np.arcsin(np.clip(d_vec[2], -1.0, 1.0))))
                top_events.append((peak_db, t_sec, az, el))

                if peak_db > best_rms_db:
                    best_rms_db = peak_db
                    best_time_sec = t_sec
                    best_dir_idx = peak_idx

            frames_processed += len(data)

    best_vec = dirs[best_dir_idx]
    top_events.sort(key=lambda x: x[0], reverse=True)

    return {
        "peak_db": best_rms_db,
        "time_sec": best_time_sec,
        "azimuth": float(np.degrees(np.arctan2(best_vec[1], best_vec[0]))),
        "elevation": float(np.degrees(np.arcsin(np.clip(best_vec[2], -1.0, 1.0)))),
        "top_windows": top_events[:5],
    }


def track_and_extract_source(
    input_path: str,
    output_wav: str,
    csv_path: str = None,
    low_hz: float = 300.0,
    high_hz: float = 6000.0,
    window_sec: float = 0.10,
    smooth: float = 0.35,
    thresh_dbfs: float = -55.0,
    pattern: str = "max_re",
    n_grid: int = 128,
):
    """
    Tracks the dominant moving sound source over time and renders a continuous,
    click-free mono WAV file by smoothly interpolating 3rd-order beamformer weights.
    """
    info = sf.info(input_path)
    if info.channels != NUM_CHANNELS:
        raise ValueError(f"Expected 16-channel B-Format WAV, got {info.channels} channels.")

    fs = info.samplerate
    dirs = generate_fibonacci_sphere(n_grid)
    Y_grid = real_spherical_harmonics_sn3d(dirs, AMBISONIC_ORDER)

    max_re = np.zeros(NUM_CHANNELS)
    for l in range(AMBISONIC_ORDER + 1):
        g_l = np.cos(l * np.pi / (2.0 * AMBISONIC_ORDER + 2.0))
        for m in range(-l, l + 1):
            max_re[l * l + l + m] = g_l

    W_grid = Y_grid * max_re
    W_grid /= np.sum(W_grid * Y_grid, axis=1, keepdims=True)

    sos_bp = butter(4, [low_hz, min(high_hz, fs * 0.48)], btype="bandpass", fs=fs, output="sos")
    zi_bp = np.zeros((sos_bp.shape[0], 2, NUM_CHANNELS), dtype=np.float64)

    win_frames = max(16, int(fs * window_sec))
    alpha = float(np.clip(smooth, 0.05, 1.0))

    current_dir = np.array([1.0, 0.0, 0.0], dtype=np.float64)
    w_prev = compute_virtual_mic_weights_from_vec(current_dir, pattern=pattern)
    initialized = False

    trajectory_log = []
    frames_processed = 0

    with sf.SoundFile(input_path, mode="r") as f_in, \
         sf.SoundFile(output_wav, mode="w", samplerate=fs, channels=1, subtype="PCM_32") as f_out:

        while True:
            raw_seg = f_in.read(win_frames, dtype="float64", always_2d=True)
            n_seg = len(raw_seg)
            if n_seg == 0:
                break

            filt_seg, zi_bp = sosfilt(sos_bp, raw_seg, axis=0, zi=zi_bp)
            beams = filt_seg @ W_grid.T
            db_beams = 20.0 * np.log10(np.sqrt(np.mean(beams ** 2, axis=0)) + 1e-12)

            peak_idx = int(np.argmax(db_beams))
            peak_db = float(db_beams[peak_idx])
            target_dir = dirs[peak_idx]

            if peak_db >= thresh_dbfs:
                if not initialized:
                    current_dir = target_dir.copy()
                    initialized = True
                else:
                    blended = alpha * target_dir + (1.0 - alpha) * current_dir
                    norm = np.linalg.norm(blended)
                    if norm > 1e-6:
                        current_dir = blended / norm

            w_curr = compute_virtual_mic_weights_from_vec(current_dir, pattern=pattern)

            ramp = np.linspace(0.0, 1.0, n_seg, endpoint=False)[:, None]
            W_interp = (1.0 - ramp) * w_prev[None, :] + ramp * w_curr[None, :]
            mono_out = np.sum(raw_seg * W_interp, axis=1, keepdims=True)

            f_out.write(np.clip(mono_out, -0.999999, 0.999999))
            w_prev = w_curr

            t_sec = frames_processed / fs
            az = float(np.degrees(np.arctan2(current_dir[1], current_dir[0])))
            el = float(np.degrees(np.arcsin(np.clip(current_dir[2], -1.0, 1.0))))
            trajectory_log.append((t_sec, az, el, peak_db, peak_db >= thresh_dbfs))

            frames_processed += n_seg

    if csv_path:
        with open(csv_path, "w", newline="", encoding="utf-8") as f_csv:
            writer = csv.writer(f_csv)
            writer.writerow(["Time_s", "Tracked_Azimuth_deg", "Tracked_Elevation_deg", "Peak_Level_dBFS", "Active"])
            for row in trajectory_log:
                writer.writerow([f"{row[0]:.3f}", f"{row[1]:+.2f}", f"{row[2]:+.2f}", f"{row[3]:.2f}", int(row[4])])

    return trajectory_log
# ==============================================================================
# 3. CHUNKED AUDIO PROCESSING
# ==============================================================================
def process_b_format_file(input_path: str, output_path: str, transform_matrix: np.ndarray):
    """Applies a linear spatial matrix (16x16 or Nx16) to a B-Format WAV in chunks."""
    info = sf.info(input_path)
    if info.channels != NUM_CHANNELS:
        raise ValueError(f"Expected 16-channel B-Format WAV, got {info.channels} channels.")

    out_channels = transform_matrix.shape[0]
    chunk_frames = info.samplerate * 10

    with sf.SoundFile(input_path, mode="r") as f_in, \
         sf.SoundFile(output_path, mode="w", samplerate=info.samplerate, channels=out_channels, subtype="PCM_32") as f_out:

        while True:
            data = f_in.read(chunk_frames, dtype="float64", always_2d=True)
            if len(data) == 0:
                break
            out_data = data @ transform_matrix.T
            f_out.write(np.clip(out_data, -0.999999, 0.999999))


# ==============================================================================
# 4. CLI ENTRY POINT
# ==============================================================================
def main():
    parser = argparse.ArgumentParser(description="3rd-Order Ambisonics B-Format Post-Processor")
    parser.add_argument("input_wav", help="Path to input 16-channel B-Format WAV (*_B.wav)")
    parser.add_argument("-o", "--output", default=None, help="Output WAV path (auto-generated if omitted)")

    subparsers = parser.add_subparsers(dest="mode", required=True, help="Processing mode")

    # Mode 1: 3D Soundfield Rotation
    rot_p = subparsers.add_parser("rotate", help="Rotate 3D soundfield (outputs 16-ch B-Format WAV)")
    rot_p.add_argument("--yaw", type=float, default=0.0, help="Yaw rotation in degrees (+Left / CCW)")
    rot_p.add_argument("--pitch", type=float, default=0.0, help="Pitch rotation in degrees (+Down)")
    rot_p.add_argument("--roll", type=float, default=0.0, help="Roll rotation in degrees (+CW)")

    # Mode 2: Virtual Microphone Extraction (Mono or Stereo Pair)
    mic_p = subparsers.add_parser("mic", help="Extract directional virtual microphone(s)")
    mic_p.add_argument("--az", type=float, default=0.0, help="Target Azimuth in degrees (0=Front, +90=Left)")
    mic_p.add_argument("--el", type=float, default=0.0, help="Target Elevation in degrees (0=Horizon, +90=Up)")
    mic_p.add_argument("--stereo-spread", type=float, default=0.0,
                       help="If >0 (e.g. 90), extracts a stereo pair at az +/- spread/2")
    mic_p.add_argument("--pattern", choices=["max_re", "cardioid", "hyper"], default="max_re",
                       help="Beamforming directivity pattern (default: max_re)")

    # Mode 3: Automatic Peak Event Scan & Extraction
    scan_p = subparsers.add_parser("scan", help="Scan sphere for loudest source and optionally extract it")
    scan_p.add_argument("--low-hz", type=float, default=300.0, help="Bandpass low cutoff in Hz (default: 300)")
    scan_p.add_argument("--high-hz", type=float, default=6000.0, help="Bandpass high cutoff in Hz (default: 6000)")
    scan_p.add_argument("--window", type=float, default=0.25, help="Analysis window in seconds (default: 0.25)")
    scan_p.add_argument("--extract", action="store_true", help="Extract mono WAV aimed at peak source")
    scan_p.add_argument("--pattern", choices=["max_re", "cardioid", "hyper"], default="max_re",
                        help="Directivity pattern if --extract is set (default: max_re)")

    # Mode 4: Dynamic Moving Source Tracking
    trk_p = subparsers.add_parser("track", help="Dynamically steer virtual mic to follow a moving source")
    trk_p.add_argument("--low-hz", type=float, default=300.0, help="Bandpass low cutoff in Hz (default: 300)")
    trk_p.add_argument("--high-hz", type=float, default=6000.0, help="Bandpass high cutoff in Hz (default: 6000)")
    trk_p.add_argument("--window", type=float, default=0.10, help="Tracking update window in seconds (default: 0.10)")
    trk_p.add_argument("--smooth", type=float, default=0.35,
                       help="Smoothing factor 0.05..1.0 (lower = smoother trajectory, default: 0.35)")
    trk_p.add_argument("--thresh", type=float, default=-55.0,
                       help="Activity threshold in dBFS to hold position during silence (default: -55.0)")
    trk_p.add_argument("--pattern", choices=["max_re", "cardioid", "hyper"], default="max_re",
                       help="Directivity pattern (default: max_re)")
    trk_p.add_argument("--csv", action="store_true", help="Save tracked Azimuth/Elevation trajectory to CSV")

    args = parser.parse_args()
    base, ext = os.path.splitext(args.input_wav)

    if args.mode == "rotate":
        out_path = args.output or f"{base}_rot_Y{args.yaw:+.0f}_P{args.pitch:+.0f}_R{args.roll:+.0f}{ext}"
        print(f"[ROTATE] Yaw={args.yaw}°, Pitch={args.pitch}°, Roll={args.roll}° -> {out_path}")
        M_rot = compute_3d_rotation_matrix(args.yaw, args.pitch, args.roll)
        process_b_format_file(args.input_wav, out_path, M_rot)

    elif args.mode == "mic":
        if args.stereo_spread > 0.0:
            az_L = args.az + args.stereo_spread / 2.0
            az_R = args.az - args.stereo_spread / 2.0
            out_path = args.output or f"{base}_stereo_Az{args.az:+.0f}_El{args.el:+.0f}_{args.pattern}{ext}"
            print(f"[VIRTUAL STEREO] L=({az_L:+.1f}°, {args.el:+.1f}°), R=({az_R:+.1f}°, {args.el:+.1f}°) [{args.pattern}] -> {out_path}")
            w_L = compute_virtual_mic_weights(az_L, args.el, args.pattern)
            w_R = compute_virtual_mic_weights(az_R, args.el, args.pattern)
            M_mic = np.vstack([w_L, w_R])
        else:
            out_path = args.output or f"{base}_mono_Az{args.az:+.0f}_El{args.el:+.0f}_{args.pattern}{ext}"
            print(f"[VIRTUAL MONO] Az={args.az:+.1f}°, El={args.el:+.1f}° [{args.pattern}] -> {out_path}")
            M_mic = compute_virtual_mic_weights(args.az, args.el, args.pattern).reshape(1, -1)

        process_b_format_file(args.input_wav, out_path, M_mic)

    elif args.mode == "scan":
        print(f"[SCAN] Scanning 128-point spherical grid ({args.low_hz:.0f}–{args.high_hz:.0f} Hz, window={args.window}s)...")
        res = scan_peak_source(args.input_wav, args.low_hz, args.high_hz, args.window)

        print(f"\n=== PEAK ACOUSTIC EVENT DETECTED ===")
        print(f"  Timestamp : {res['time_sec']:.2f} s")
        print(f"  Direction : Azimuth = {res['azimuth']:+.1f}°, Elevation = {res['elevation']:+.1f}°")
        print(f"  Beam Level: {res['peak_db']:.1f} dBFS\n")
        print("Top 5 time windows:")
        for rank, (db_val, t_val, az_val, el_val) in enumerate(res["top_windows"], 1):
            print(f"  {rank}. t={t_val:6.2f} s | Az={az_val:+6.1f}°, El={el_val:+5.1f}° | Level={db_val:5.1f} dBFS")

        if args.extract:
            out_path = args.output or f"{base}_auto_Az{res['azimuth']:+.0f}_El{res['elevation']:+.0f}_{args.pattern}{ext}"
            print(f"\n[EXTRACT] Steering virtual microphone to Az={res['azimuth']:+.1f}°, El={res['elevation']:+.1f}° -> {out_path}")
            M_mic = compute_virtual_mic_weights(res["azimuth"], res["elevation"], args.pattern).reshape(1, -1)
            process_b_format_file(args.input_wav, out_path, M_mic)

    elif args.mode == "track":
        out_path = args.output or f"{base}_tracked_{args.pattern}{ext}"
        csv_path = f"{os.path.splitext(out_path)[0]}_trajectory.csv" if args.csv else None
        print(f"[TRACK] Following moving source ({args.low_hz:.0f}–{args.high_hz:.0f} Hz, win={args.window}s, smooth={args.smooth})...")
        traj = track_and_extract_source(
            input_path=args.input_wav,
            output_wav=out_path,
            csv_path=csv_path,
            low_hz=args.low_hz,
            high_hz=args.high_hz,
            window_sec=args.window,
            smooth=args.smooth,
            thresh_dbfs=args.thresh,
            pattern=args.pattern,
        )
        active_frames = sum(1 for row in traj if row[4])
        print(f"[TRACK] Rendered -> {out_path} ({active_frames}/{len(traj)} active windows tracked)")
        if csv_path:
            print(f"[TRACK] Trajectory log saved -> {csv_path}")

    print("[DONE] Processing completed successfully.")


if __name__ == "__main__":
    main()
