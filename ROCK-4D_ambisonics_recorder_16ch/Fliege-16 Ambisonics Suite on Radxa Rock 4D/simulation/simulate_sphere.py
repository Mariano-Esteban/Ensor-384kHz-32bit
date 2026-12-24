#!/usr/bin/env python3
"""
Physical acoustic simulator for a 16-channel rigid spherical array
(Fliege-Maier nodes, R = 75 mm, 48 kHz) with sequential directional pink-noise sources.
"""

import numpy as np
import scipy.signal as signal
import soundfile as sf
import spaudiopy as spa

def generate_pink_burst(duration_sec, fs):
    """Generates a pink noise burst with a smooth envelope (fade in/out)."""
    n_samples = int(duration_sec * fs)
    white = np.random.randn(n_samples)
    # Approximate pink noise filter (-3 dB/octave)
    b = [0.049922035, -0.095993537, 0.050612699, -0.004408786]
    a = [1, -2.494956002, 2.017265875, -0.522189400]
    pink = signal.lfilter(b, a, white)
    pink /= np.max(np.abs(pink))

    # 30 ms envelope to prevent clicks
    fade_len = int(0.03 * fs)
    env = np.ones(n_samples)
    env[:fade_len] = np.linspace(0, 1, fade_len)
    env[-fade_len:] = np.linspace(1, 0, fade_len)
    return pink * env * 0.5

def simulate_rigid_sphere_aformat(output_wav="test_16ch_A_format.wav", fs=48000):
    """
    Simulates a 16-channel A-Format recording at the Fliege-Maier nodes
    on a rigid sphere of R = 75 mm with 4 sequential directional sources.
    """
    R = 0.075       # Rigid sphere radius: 75 mm
    c = 343.0       # Speed of sound (m/s)
    N_sim = 12      # High order to simulate exact diffraction physics

    # 1. Load the 16 Fliege-Maier nodes
    vecs, _ = spa.grids.load_Fliege_Maier_nodes(grid_order=4)
    mic_azi, mic_zen, _ = spa.utils.cart2sph(*vecs.T)

    # 2. Define the 4 test directions: (Azimuth°, Elevation°, Label)
    sources = [
        (0.0,    0.0,  "1. Front (Az=0°, El=0°)"),
        (90.0,   0.0,  "2. Left (Az=+90°, El=0°)"),
        (-135.0, 0.0,  "3. Back-Right (Az=-135°, El=0°)"),
        (0.0,    80.0, "4. Up (Az=0°, El=+80°)")
    ]

    burst_dur = 1.0
    gap_dur = 0.3
    total_dur = len(sources) * (burst_dur + gap_dur)
    total_samples = int(total_dur * fs)

    # Output matrix (16 microphones, total samples)
    a_format_out = np.zeros((16, total_samples))

    # Frequency grid to compute the exact physical transfer function
    nfft = 1 << (int(burst_dur * fs) - 1).bit_length()
    freqs = np.fft.rfftfreq(nfft, d=1.0 / fs)
    kr = 2 * np.pi * freqs * R / c
    kr[0] = 1e-6

    # Precompute rigid sphere mode strength b_n(kr) up to order N_sim
    b_n = np.zeros((N_sim + 1, len(freqs)), dtype=complex)
    for n in range(N_sim + 1):
        b_n[n] = spa.sph.mode_strength(n, kr, sphere_type='rigid')

    # Spherical harmonics evaluated at the 16 microphones: shape (16, (N_sim+1)^2)
    Y_mics = spa.sph.sh_matrix(N_sim, mic_azi, mic_zen, sh_type='real')

    print("Generating physical acoustic simulation of a rigid sphere (R = 75 mm)...")
    for idx, (az_deg, el_deg, label) in enumerate(sources):
        print(f"  -> Simulating source {label}")
        src_sig = generate_pink_burst(burst_dur, fs)
        src_fft = np.fft.rfft(src_sig, n=nfft)

        # Source direction of arrival
        src_azi = np.radians(az_deg)
        src_zen = np.radians(90.0 - el_deg)
        Y_src = spa.sph.sh_matrix(N_sim, src_azi, src_zen, sh_type='real').flatten()

        # Plane-wave expansion on a rigid sphere:
        # P(r_mic, k) = sum_{n,m} b_n(kr) * Y_nm(mic) * Y_nm(src) * S(k)
        H_mics = np.zeros((16, len(freqs)), dtype=complex)
        for acn in range((N_sim + 1) ** 2):
            n = int(np.floor(np.sqrt(acn)))
            spatial_coupling = Y_mics[:, acn:acn+1] * Y_src[acn]  # (16, 1)
            H_mics += spatial_coupling * b_n[n:n+1, :]

        # Apply physical diffraction response and transform back to time domain
        mics_fft = H_mics * src_fft[np.newaxis, :]
        mics_time = np.fft.irfft(mics_fft, n=nfft, axis=-1)[:, :int(burst_dur * fs)]

        # Insert into the timeline
        start_sample = int(idx * (burst_dur + gap_dur) * fs)
        a_format_out[:, start_sample:start_sample + mics_time.shape[1]] = mics_time

    # Add realistic thermal noise floor equivalent to Infineon IM73A135V01 (~73 dB SNR)
    noise_floor = 10 ** (-73.0 / 20.0) * 0.2
    a_format_out += np.random.randn(*a_format_out.shape) * noise_floor

    # Save 16-channel WAV in 24-bit (simulating your recording interface)
    sf.write(output_wav, a_format_out.T, fs, subtype='PCM_24')
    print(f"\n✅ Synthetic A-Format file generated: {output_wav} (16 channels, {fs} Hz)")

if __name__ == "__main__":
    simulate_rigid_sphere_aformat("test_16ch_A_format.wav")
