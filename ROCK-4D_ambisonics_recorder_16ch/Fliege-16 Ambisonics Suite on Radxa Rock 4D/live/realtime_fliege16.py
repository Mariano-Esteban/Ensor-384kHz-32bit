#!/usr/bin/env python3
"""
REAL-TIME Ambisonics Processor (18ch Hybrid Mode) for Radxa Rock 4D.
Input: 16 channels A-Format (Fliege-Maier, R=75mm, 48 kHz).
Output with --binaural: Channels 1..16 = B-Format AmbiX | Channels 17..18 = Binaural Stereo.
"""

import argparse
import sys
import time
import numpy as np
import scipy.signal as signal
import sounddevice as sd
import spaudiopy as spa

class RealtimeFliege16Processor:
    def __init__(
        self,
        fs=48000,
        block_size=512,
        fir_taps=512,
        cal_gains_path=None,
        yaw_deg=0.0,
        pitch_deg=0.0,
        roll_deg=0.0,
        hp_cutoff=35.0,
        max_gain_db=25.0,
        binaural_mode=False,
        sofa_path=None
    ):
        self.fs = fs
        self.block_size = block_size
        self.fir_taps = fir_taps
        self.binaural_mode = binaural_mode
        self.N_order = 3
        R = 0.075
        c = 343.0

        print("⚙️  Precomputing spatial matrices and real-time FIR filters...")

        # 1. Per-capsule calibration gains (16, 1)
        if cal_gains_path:
            self.cal_gains = np.load(cal_gains_path).reshape(16, 1).astype(np.float32)
        else:
            self.cal_gains = np.ones((16, 1), dtype=np.float32)

        # 2. Causal IIR high-pass filter (4th-order Butterworth) with persistent state across blocks
        self.hp_cutoff = hp_cutoff
        if hp_cutoff and hp_cutoff > 0:
            self.sos_hp = signal.butter(4, hp_cutoff, btype='highpass', fs=fs, output='sos')
            self.zi_hp = np.zeros((self.sos_hp.shape[0], 16, 2), dtype=np.float64)
        else:
            self.sos_hp = None

        # 3. Combined matrix: Spatial Projection (Y_inv) + 3D Rotation + N3D->SN3D Conversion
        vecs, _ = spa.grids.load_Fliege_Maier_nodes(grid_order=4)
        azi, zen, _ = spa.utils.cart2sph(*vecs.T)

        Y_16 = spa.sph.sh_matrix(self.N_order, azi, zen, sh_type='real')
        spatial_reg = 1e-2
        Y_inv = np.linalg.inv(Y_16.T @ Y_16 + (spatial_reg**2) * np.eye(16)) @ Y_16.T

        if any(a != 0.0 for a in (yaw_deg, pitch_deg, roll_deg)):
            rot_mat = spa.sph.sh_rotation_matrix(
                self.N_order, np.radians(yaw_deg), np.radians(pitch_deg), np.radians(roll_deg), sh_type='real'
            )
            M_spatial = rot_mat @ Y_inv
        else:
            M_spatial = Y_inv

        sn3d_scales = np.array([1.0 / np.sqrt(2 * int(np.floor(np.sqrt(acn))) + 1) for acn in range(16)])
        self.M_total = (sn3d_scales[:, np.newaxis] * M_spatial).astype(np.float32)

        # 4. Linear-phase radial FIR filter design (for orders n = 0, 1, 2, 3)
        nfft_design = 8192
        freqs = np.fft.rfftfreq(nfft_design, d=1.0 / fs)
        kr = 2 * np.pi * freqs * R / c
        kr[0] = 1e-6

        reg_factor = 10 ** (-max_gain_db / 20.0)
        fir_orders = np.zeros((self.N_order + 1, fir_taps), dtype=np.float32)

        for n in range(self.N_order + 1):
            b_n = spa.sph.mode_strength(n, kr, sphere_type='rigid')
            H_n = np.conj(b_n) / (np.abs(b_n)**2 + reg_factor**2)
            H_n[0] = 0.0
            ir_full = np.fft.irfft(H_n, n=nfft_design)
            ir_centered = np.roll(ir_full, fir_taps // 2)[:fir_taps]
            fir_orders[n] = ir_centered * np.hanning(fir_taps)

        self.fir_acn = np.zeros((16, fir_taps), dtype=np.float32)
        for acn in range(16):
            n = int(np.floor(np.sqrt(acn)))
            self.fir_acn[acn] = fir_orders[n]

        self.fft_len = 1 << (block_size + fir_taps - 2).bit_length()
        self.H_fir_fft = np.fft.rfft(self.fir_acn, n=self.fft_len, axis=-1)
        self.overlap_buf = np.zeros((16, fir_taps - 1), dtype=np.float32)

        # 5. Optional setup for simultaneous Binaural decoding (Channels 17 and 18)
        if self.binaural_mode:
            print("🎧 Configuring live MagLS binaural engine (channels 17 and 18)...")
            hrirs = spa.io.load_sofa_hrirs(sofa_path) if sofa_path else spa.io.load_hrirs(fs=fs)
            if hrirs.fs != fs:
                raise ValueError(f"HRTF has fs={hrirs.fs} Hz, but fs={fs} Hz was requested.")
            hrirs_sh = spa.decoder.magls_bin(hrirs, self.N_order)
            inv_sn3d = 1.0 / sn3d_scales[:, np.newaxis]
            hrir_L = hrirs_sh.left * inv_sn3d
            hrir_R = hrirs_sh.right * inv_sn3d
            n_hrir = hrir_L.shape[1]

            self.bin_fft_len = 1 << (block_size + n_hrir - 2).bit_length()
            self.H_bin_L = np.fft.rfft(hrir_L, n=self.bin_fft_len, axis=-1)
            self.H_bin_R = np.fft.rfft(hrir_R, n=self.bin_fft_len, axis=-1)
            self.bin_overlap = np.zeros((16, n_hrir - 1), dtype=np.float32)

    def process_block(self, indata):
        """
        Processes an incoming block (block_size, 16) and returns:
        - (block_size, 18) in hybrid mode: [16ch B-Format AmbiX + 2ch Binaural]
        - (block_size, 16) in B-Format only mode
        """
        x = indata.T * self.cal_gains

        if self.sos_hp is not None:
            x, self.zi_hp = signal.sosfilt(self.sos_hp, x, axis=-1, zi=self.zi_hp)
            x = x.astype(np.float32)

        sh_block = self.M_total @ x

        # Fast Overlap-Save convolution with radial FIR filters
        x_padded = np.concatenate([self.overlap_buf, sh_block], axis=-1)
        self.overlap_buf = x_padded[:, -(self.fir_taps - 1):]

        X_fft = np.fft.rfft(x_padded, n=self.fft_len, axis=-1)
        y_full = np.fft.irfft(X_fft * self.H_fir_fft, n=self.fft_len, axis=-1)
        b_format_block = y_full[:, self.fir_taps - 1 : self.fir_taps - 1 + self.block_size]

        if not self.binaural_mode:
            return b_format_block.T  # Shape (block_size, 16)

        # Also compute the live binaural pair for simultaneous monitoring
        b_padded = np.concatenate([self.bin_overlap, b_format_block], axis=-1)
        n_ov = self.bin_overlap.shape[1]
        self.bin_overlap = b_padded[:, -n_ov:]

        B_fft = np.fft.rfft(b_padded, n=self.bin_fft_len, axis=-1)
        out_L = np.fft.irfft(np.sum(B_fft * self.H_bin_L, axis=0), n=self.bin_fft_len)[n_ov : n_ov + self.block_size]
        out_R = np.fft.irfft(np.sum(B_fft * self.H_bin_R, axis=0), n=self.bin_fft_len)[n_ov : n_ov + self.block_size]

        # Concatenate 16 B-Format channels + 2 Binaural channels -> (block_size, 18)
        return np.vstack([b_format_block, out_L, out_R]).T.astype(np.float32)

def main():
    parser = argparse.ArgumentParser(
        description="18ch Hybrid Real-Time Ambisonics Processor (Radxa Rock 4D / JACK).",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    parser.add_argument("--list-devices", action="store_true", help="Show available ALSA/JACK sound cards")
    parser.add_argument("--in-dev", type=int, default=None, help="16-channel input device ID")
    parser.add_argument("--out-dev", type=int, default=None, help="Output device ID (16ch B-Format or 18ch Hybrid)")
    parser.add_argument("--binaural", action="store_true", help="Enable 18ch hybrid mode (1..16 B-Format + 17..18 Binaural)")
    parser.add_argument("--sofa", default=None, help="Optional path to HRTF .sofa file")
    parser.add_argument("-c", "--cal", default=None, help="Capsule calibration .npy file")
    parser.add_argument("--block", type=int, default=512, help="Audio block size (samples). 512 = ~10.6 ms")
    parser.add_argument("--taps", type=int, default=512, help="Length of radial FIR filters")
    parser.add_argument("--yaw", type=float, default=0.0, help="Horizontal Yaw rotation (degrees)")
    parser.add_argument("--pitch", type=float, default=0.0, help="Pitch tilt (degrees)")
    parser.add_argument("--roll", type=float, default=0.0, help="Roll tilt (degrees)")
    parser.add_argument("--hpf", type=float, default=35.0, help="High-pass filter (Hz)")
    parser.add_argument("--max-gain", type=float, default=25.0, help="Low-frequency radial gain limit (dB)")

    args = parser.parse_args()

    if args.list_devices:
        print("\n--- AVAILABLE AUDIO DEVICES ---")
        print(sd.query_devices())
        sys.exit(0)

    processor = RealtimeFliege16Processor(
        fs=48000,
        block_size=args.block,
        fir_taps=args.taps,
        cal_gains_path=args.cal,
        yaw_deg=args.yaw,
        pitch_deg=args.pitch,
        roll_deg=args.roll,
        hp_cutoff=args.hpf,
        max_gain_db=args.max_gain,
        binaural_mode=args.binaural,
        sofa_path=args.sofa
    )

    out_channels = 18 if args.binaural else 16
    xruns = 0

    def audio_callback(indata, outdata, frames, time_info, status):
        nonlocal xruns
        if status:
            xruns += 1
        outdata[:] = processor.process_block(indata)

    print(f"\n🚀 Starting real-time stream (48 kHz | Block: {args.block} | Input: 16ch -> Output: {out_channels}ch)...")
    if args.binaural:
        print("   -> Channels 1-16 : B-Format AmbiX (ACN/SN3D)")
        print("   -> Channels 17-18: Stereo Binaural Monitoring")
    print("Press Ctrl+C to stop.\n")

    try:
        with sd.Stream(
            device=(args.in_dev, args.out_dev),
            samplerate=48000,
            blocksize=args.block,
            dtype='float32',
            channels=(16, out_channels),
            latency='low',
            callback=audio_callback
        ):
            while True:
                time.sleep(1.0)
                if xruns > 0:
                    print(f"⚠️  Buffer overruns (xruns) detected: {xruns} (try increasing --block to 1024)")
                    xruns = 0
    except KeyboardInterrupt:
        print("\n🛑 Real-time stream stopped cleanly.")
    except Exception as e:
        print(f"\n❌ Audio error: {e}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
