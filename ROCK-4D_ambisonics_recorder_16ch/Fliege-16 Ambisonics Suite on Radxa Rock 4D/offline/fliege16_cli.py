#!/usr/bin/env python3
"""
Ambisonics processing CLI for a 16-microphone rigid spherical array
(Fliege-Maier nodes, Radius = 75 mm, Infineon IM73A135V01 capsules, 48 kHz).
"""

import argparse
import sys
import numpy as np
import scipy.signal as signal
import soundfile as sf
import spaudiopy as spa

# ==============================================================================
# 1. CAPSULE CALIBRATION
# ==============================================================================
def compute_calibration_gains(cal_wav_path, band=(200.0, 1500.0), save_npy_path="cal_gains.npy"):
    cal_sig, fs = sf.read(cal_wav_path, always_2d=True)
    cal_sig = cal_sig.T

    if cal_sig.shape[0] != 16:
        raise ValueError(f"Calibration file must have 16 channels (has {cal_sig.shape[0]}).")

    sos = signal.butter(4, band, btype='bandpass', fs=fs, output='sos')
    cal_filtered = signal.sosfiltfilt(sos, cal_sig, axis=-1)

    rms_per_mic = np.sqrt(np.mean(cal_filtered ** 2, axis=-1))
    ref_rms = np.median(rms_per_mic)
    gains = ref_rms / rms_per_mic
    gains_db = 20.0 * np.log10(gains)

    print("\n--- CALIBRATION RESULTS (16 INFINEON CAPSULES) ---")
    for i, (g, db) in enumerate(zip(gains, gains_db)):
        print(f"Mic {i+1:2d}: factor = {g:.5f} ({db:+.2f} dB)")

    if save_npy_path:
        np.save(save_npy_path, gains)
        print(f"\n✅ Gains saved to: {save_npy_path}")

    return gains

# ==============================================================================
# 2. GLOBAL NORMALIZATION (WITHOUT ALTERING SPATIAL BALANCE)
# ==============================================================================
def normalize_ambisonics_global(b_format_signals, target_peak_dbfs=-1.0, only_on_clip=True):
    peak_linear = np.max(np.abs(b_format_signals))
    if peak_linear == 0:
        return b_format_signals

    peak_dbfs = 20.0 * np.log10(peak_linear)
    target_linear = 10.0 ** (target_peak_dbfs / 20.0)

    print(f"B-Format maximum peak: {peak_dbfs:+.2f} dBFS")

    if peak_linear > 1.0:
        gain = target_linear / peak_linear
        gain_db = 20.0 * np.log10(gain)
        print(f"⚠️  Peak above 0 dBFS detected. Globally adjusting by {gain_db:.2f} dB to {target_peak_dbfs} dBFS.")
        return b_format_signals * gain
    elif not only_on_clip:
        gain = target_linear / peak_linear
        gain_db = 20.0 * np.log10(gain)
        print(f"Globally normalizing ({gain_db:+.2f} dB) to {target_peak_dbfs} dBFS.")
        return b_format_signals * gain
    else:
        print("✅ Optimal level without clipping. Keeping calibrated gain.")
        return b_format_signals

# ==============================================================================
# 3. A-FORMAT (16CH) -> B-FORMAT (16CH AMBIX 32-BIT) + BINAURAL ENCODING
# ==============================================================================
def encode_fliege16_recording(
    input_wav_path,
    bformat_out_path,
    binaural_out_path=None,
    sofa_path=None,
    cal_gains_path=None,
    yaw_deg=0.0,
    pitch_deg=0.0,
    roll_deg=0.0,
    hp_cutoff=35.0,
    max_gain_db=25.0,
    target_peak_dbfs=-1.0,
    normalize_always=False
):
    mic_signals, fs = sf.read(input_wav_path, always_2d=True)
    mic_signals = mic_signals.T

    if mic_signals.shape[0] != 16:
        raise ValueError(f"Expected 16 channels, but file has {mic_signals.shape[0]}.")

    input_peak = np.max(np.abs(mic_signals))
    if input_peak >= 0.999:
        print(f"⚠️  Warning: A-Format input reaches {20*np.log10(input_peak):+.2f} dBFS (possible interface clipping).")

    if cal_gains_path is not None:
        cal_gains = np.load(cal_gains_path).reshape(16, 1)
        mic_signals = mic_signals * cal_gains
        print(f"🎛️  Calibration applied from: {cal_gains_path}")

    num_samples = mic_signals.shape[1]

    if hp_cutoff is not None and hp_cutoff > 0:
        sos = signal.butter(4, hp_cutoff, btype='highpass', fs=fs, output='sos')
        mic_signals = signal.sosfiltfilt(sos, mic_signals, axis=-1)

    R = 0.075
    c = 343.0
    N_order = 3

    vecs, _ = spa.grids.load_Fliege_Maier_nodes(grid_order=4)
    azi, zen, _ = spa.utils.cart2sph(*vecs.T)

    Y_16 = spa.sph.sh_matrix(N_order, azi, zen, sh_type='real')
    spatial_reg = 1e-2
    Y_inv = np.linalg.inv(Y_16.T @ Y_16 + (spatial_reg**2) * np.eye(16)) @ Y_16.T
    sh_raw_n3d = Y_inv @ mic_signals

    nfft_filters = 8192
    freqs_grid = np.fft.rfftfreq(nfft_filters, d=1.0 / fs)
    kr = 2 * np.pi * freqs_grid * R / c
    kr[0] = 1e-6

    b_n = np.zeros((N_order + 1, len(freqs_grid)), dtype=complex)
    for n in range(N_order + 1):
        b_n[n] = spa.sph.mode_strength(n, kr, sphere_type='rigid')

    reg_factor = 10 ** (-max_gain_db / 20.0)
    radial_filters = np.conj(b_n) / (np.abs(b_n) ** 2 + reg_factor ** 2)
    radial_filters[:, 0] = 0.0

    sh_fft = np.fft.rfft(sh_raw_n3d, n=num_samples, axis=-1)
    freqs_sig = np.fft.rfftfreq(num_samples, d=1.0 / fs)

    sh_eq_n3d_fft = np.zeros_like(sh_fft)
    for acn in range(16):
        n = int(np.floor(np.sqrt(acn)))
        H_real = np.interp(freqs_sig, freqs_grid, radial_filters[n].real)
        H_imag = np.interp(freqs_sig, freqs_grid, radial_filters[n].imag)
        sh_eq_n3d_fft[acn] = sh_fft[acn] * (H_real + 1j * H_imag)

    sh_eq_n3d = np.fft.irfft(sh_eq_n3d_fft, n=num_samples, axis=-1)

    if any(angle != 0.0 for angle in (yaw_deg, pitch_deg, roll_deg)):
        rot_matrix = spa.sph.sh_rotation_matrix(
            N_order,
            np.radians(yaw_deg),
            np.radians(pitch_deg),
            np.radians(roll_deg),
            sh_type='real'
        )
        sh_eq_n3d = rot_matrix @ sh_eq_n3d
        print(f"🧭 Soundfield rotated: Yaw={yaw_deg:+.1f}°, Pitch={pitch_deg:+.1f}°, Roll={roll_deg:+.1f}°")

    b_format_sn3d = spa.sph.n3d_to_sn3d(sh_eq_n3d)
    b_format_sn3d = normalize_ambisonics_global(
        b_format_sn3d,
        target_peak_dbfs=target_peak_dbfs,
        only_on_clip=(not normalize_always)
    )

    sf.write(bformat_out_path, b_format_sn3d.T, fs, subtype='FLOAT')
    print(f"💾 B-Format saved (32-bit float, 16ch AmbiX): {bformat_out_path}")

    if binaural_out_path is not None:
        b_n3d_for_bin = spa.sph.sn3d_to_n3d(b_format_sn3d)
        hrirs = spa.io.load_sofa_hrirs(sofa_path) if sofa_path else spa.io.load_hrirs(fs=fs)

        if hrirs.fs != fs:
            raise ValueError(f"HRTF has fs={hrirs.fs} Hz, but audio is at fs={fs} Hz.")

        hrirs_sh = spa.decoder.magls_bin(hrirs, N_order)
        binaural_out = spa.decoder.sh2bin(b_n3d_for_bin, hrirs_sh)

        bin_peak = np.max(np.abs(binaural_out))
        if bin_peak > 0.891:
            binaural_out = binaural_out * (0.891 / bin_peak)

        sf.write(binaural_out_path, binaural_out.T, fs, subtype='PCM_24')
        print(f"🎧 Binaural render saved (24-bit stereo): {binaural_out_path}")

# ==============================================================================
# 4. BEAMFORMING: MONO VIRTUAL MICROPHONE AND COINCIDENT STEREO PAIR
# ==============================================================================
def _get_modal_weights(pattern, order):
    if pattern == "hypercardioid":
        return np.ones(order + 1)
    elif pattern == "cardioid":
        return spa.sph.cardioid_modal_weights(order)
    elif pattern == "max_re":
        return spa.sph.max_re_weights(order)
    elif pattern == "figure8":
        c_n = np.zeros(order + 1)
        c_n[1] = 1.0
        return c_n
    else:
        raise ValueError("Invalid pattern. Use 'cardioid', 'hypercardioid', 'max_re', or 'figure8'.")

def extract_virtual_mic(bformat_wav_path, output_mono_wav_path, azimuth_deg, elevation_deg, pattern="hypercardioid", order=3):
    b_sn3d, fs = sf.read(bformat_wav_path, always_2d=True)
    b_sn3d = b_sn3d.T

    num_channels = (order + 1) ** 2
    if b_sn3d.shape[0] < num_channels:
        raise ValueError(f"File only has {b_sn3d.shape[0]} channels (insufficient for order {order}).")

    b_n3d = spa.sph.sn3d_to_n3d(b_sn3d[:num_channels])

    azi_rad = np.radians(azimuth_deg)
    zen_rad = np.radians(90.0 - elevation_deg)
    Y_dir = spa.sph.sh_matrix(order, azi_rad, zen_rad, sh_type='real').flatten()

    c_n = _get_modal_weights(pattern, order)
    modal_weights_acn = np.array([c_n[int(np.floor(np.sqrt(acn)))] for acn in range(num_channels)])
    beam_weights = Y_dir * modal_weights_acn
    beam_weights /= np.dot(beam_weights, Y_dir)

    virtual_mic_sig = beam_weights @ b_n3d
    sf.write(output_mono_wav_path, virtual_mic_sig, fs, subtype='FLOAT')
    print(f"🎙️  Virtual microphone ({pattern}, order {order}) -> Az={azimuth_deg}°, El={elevation_deg}°: {output_mono_wav_path}")

def extract_virtual_stereo_pair(
    bformat_wav_path, output_stereo_wav_path, spread_angle_deg=90.0,
    center_azimuth_deg=0.0, elevation_deg=0.0, pattern="cardioid", order=3
):
    b_sn3d, fs = sf.read(bformat_wav_path, always_2d=True)
    b_sn3d = b_sn3d.T

    num_channels = (order + 1) ** 2
    if b_sn3d.shape[0] < num_channels:
        raise ValueError(f"File only has {b_sn3d.shape[0]} channels (insufficient for order {order}).")

    b_n3d = spa.sph.sn3d_to_n3d(b_sn3d[:num_channels])

    half_angle = spread_angle_deg / 2.0
    azi_left_rad = np.radians(center_azimuth_deg + half_angle)
    azi_right_rad = np.radians(center_azimuth_deg - half_angle)
    zen_rad = np.radians(90.0 - elevation_deg)

    Y_left = spa.sph.sh_matrix(order, azi_left_rad, zen_rad, sh_type='real').flatten()
    Y_right = spa.sph.sh_matrix(order, azi_right_rad, zen_rad, sh_type='real').flatten()

    c_n = _get_modal_weights(pattern, order)
    modal_weights_acn = np.array([c_n[int(np.floor(np.sqrt(acn)))] for acn in range(num_channels)])

    w_left = Y_left * modal_weights_acn
    w_left /= np.dot(w_left, Y_left)

    w_right = Y_right * modal_weights_acn
    w_right /= np.dot(w_right, Y_right)

    stereo_out = np.vstack([w_left @ b_n3d, w_right @ b_n3d])
    sf.write(output_stereo_wav_path, stereo_out.T, fs, subtype='FLOAT')
    print(f"🎧 Virtual stereo pair ({pattern}, spread {spread_angle_deg}°, order {order}): {output_stereo_wav_path}")

# ==============================================================================
# 5. COMMAND-LINE INTERFACE (ARGPARSE)
# ==============================================================================
def main():
    parser = argparse.ArgumentParser(
        description="Ambisonics suite for a 16-microphone rigid sphere (Fliege-Maier, R=75mm).",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    subparsers = parser.add_subparsers(dest="command", required=True, help="Available subcommands")

    # --- SUBCOMMAND: calibrate ---
    p_cal = subparsers.add_parser("calibrate", help="Compute gain factors from diffuse noise")
    p_cal.add_argument("input_wav", help="Calibration WAV file (16 channels)")
    p_cal.add_argument("-o", "--output", default="cal_gains.npy", help="Output .npy file with gains")
    p_cal.add_argument("--low", type=float, default=200.0, help="Lower analysis frequency (Hz)")
    p_cal.add_argument("--high", type=float, default=1500.0, help="Upper analysis frequency (Hz)")

    # --- SUBCOMMAND: encode ---
    p_enc = subparsers.add_parser("encode", help="Convert A-Format (16ch) to B-Format AmbiX (16ch 32-bit float)")
    p_enc.add_argument("input_wav", help="Input A-Format WAV file (16 channels)")
    p_enc.add_argument("-o", "--output", required=True, help="Output B-Format WAV file (16 channels)")
    p_enc.add_argument("-b", "--binaural", default=None, help="Optional: stereo WAV path for binaural render")
    p_enc.add_argument("--sofa", default=None, help="Optional: path to HRTF .sofa file for binaural")
    p_enc.add_argument("-c", "--cal", default=None, help="Capsule calibration .npy file")
    p_enc.add_argument("--yaw", type=float, default=0.0, help="Horizontal Yaw rotation in degrees (+ left)")
    p_enc.add_argument("--pitch", type=float, default=0.0, help="Vertical Pitch tilt in degrees (+ down)")
    p_enc.add_argument("--roll", type=float, default=0.0, help="Lateral Roll tilt in degrees (+ right)")
    p_enc.add_argument("--hpf", type=float, default=35.0, help="High-pass filter frequency (Hz). 0 to disable")
    p_enc.add_argument("--max-gain", type=float, default=25.0, help="Maximum low-frequency radial gain limit (dB)")
    p_enc.add_argument("--peak", type=float, default=-1.0, help="Target peak level in dBFS")
    p_enc.add_argument("--norm-always", action="store_true", help="Always normalize to target peak even without clipping")

    # --- SUBCOMMAND: beam-mono ---
    p_mono = subparsers.add_parser("beam-mono", help="Extract a mono superdirective virtual microphone from B-Format")
    p_mono.add_argument("bformat_wav", help="B-Format AmbiX WAV file (16 channels)")
    p_mono.add_argument("-o", "--output", required=True, help="Output mono WAV file")
    p_mono.add_argument("--az", type=float, required=True, help="Azimuth in degrees (+ left, - right)")
    p_mono.add_argument("--el", type=float, default=0.0, help="Elevation in degrees (+ up, - down)")
    p_mono.add_argument("--pattern", choices=["hypercardioid", "cardioid", "max_re", "figure8"], default="hypercardioid", help="Polar pattern")
    p_mono.add_argument("--order", type=int, choices=[1, 2, 3], default=3, help="Spatial order (1, 2, or 3)")

    # --- SUBCOMMAND: beam-stereo ---
    p_st = subparsers.add_parser("beam-stereo", help="Generate a coincident virtual stereo pair from B-Format")
    p_st.add_argument("bformat_wav", help="B-Format AmbiX WAV file (16 channels)")
    p_st.add_argument("-o", "--output", required=True, help="Output stereo WAV file")
    p_st.add_argument("--spread", type=float, default=90.0, help="Total spread angle between L and R (degrees)")
    p_st.add_argument("--az", type=float, default=0.0, help="Center azimuth the pair faces (degrees)")
    p_st.add_argument("--el", type=float, default=0.0, help="Elevation in degrees")
    p_st.add_argument("--pattern", choices=["cardioid", "hypercardioid", "max_re", "figure8"], default="cardioid", help="Polar pattern")
    p_st.add_argument("--order", type=int, choices=[1, 2, 3], default=3, help="Spatial order (1, 2, or 3)")

    args = parser.parse_args()

    try:
        if args.command == "calibrate":
            compute_calibration_gains(args.input_wav, band=(args.low, args.high), save_npy_path=args.output)

        elif args.command == "encode":
            encode_fliege16_recording(
                input_wav_path=args.input_wav,
                bformat_out_path=args.output,
                binaural_out_path=args.binaural,
                sofa_path=args.sofa,
                cal_gains_path=args.cal,
                yaw_deg=args.yaw,
                pitch_deg=args.pitch,
                roll_deg=args.roll,
                hp_cutoff=args.hpf,
                max_gain_db=args.max_gain,
                target_peak_dbfs=args.peak,
                normalize_always=args.norm_always
            )

        elif args.command == "beam-mono":
            extract_virtual_mic(
                bformat_wav_path=args.bformat_wav,
                output_mono_wav_path=args.output,
                azimuth_deg=args.az,
                elevation_deg=args.el,
                pattern=args.pattern,
                order=args.order
            )

        elif args.command == "beam-stereo":
            extract_virtual_stereo_pair(
                bformat_wav_path=args.bformat_wav,
                output_stereo_wav_path=args.output,
                spread_angle_deg=args.spread,
                center_azimuth_deg=args.az,
                elevation_deg=args.el,
                pattern=args.pattern,
                order=args.order
            )

    except Exception as e:
        print(f"\n❌ Error: {e}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
