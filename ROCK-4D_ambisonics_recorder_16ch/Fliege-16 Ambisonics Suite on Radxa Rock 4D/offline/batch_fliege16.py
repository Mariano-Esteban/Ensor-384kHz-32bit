#!/usr/bin/env python3
"""
Batch Processor for 16-channel A-Format recordings (Fliege-Maier, R=75mm).
Requires fliege16_cli.py in the same directory.
"""

import argparse
import sys
import time
from pathlib import Path
import soundfile as sf
from fliege16_cli import encode_fliege16_recording

def batch_process_folder(
    input_dir,
    output_dir,
    cal_gains_path=None,
    render_binaural=False,
    sofa_path=None,
    yaw_deg=0.0,
    pitch_deg=0.0,
    roll_deg=0.0,
    hp_cutoff=35.0,
    max_gain_db=25.0,
    target_peak_dbfs=-1.0,
    normalize_always=False,
    skip_existing=True
):
    in_path = Path(input_dir)
    out_path = Path(output_dir)

    if not in_path.is_dir():
        raise FileNotFoundError(f"Input folder does not exist: {in_path}")

    # Create output folder (and binaural subfolder if applicable)
    out_path.mkdir(parents=True, exist_ok=True)
    bin_dir = out_path / "binaural"
    if render_binaural:
        bin_dir.mkdir(parents=True, exist_ok=True)

    # Find all .wav files (case-insensitive)
    wav_files = sorted([f for f in in_path.iterdir() if f.is_file() and f.suffix.lower() == ".wav"])

    if not wav_files:
        print(f"No .wav files found in: {in_path}")
        return

    print(f"📂 Found {len(wav_files)} WAV files in '{in_path}'.")
    print("=" * 70)

    processed_count = 0
    skipped_count = 0
    error_count = 0
    start_total = time.time()

    for idx, wav_file in enumerate(wav_files, start=1):
        # Quickly check via header that it has 16 channels before loading
        try:
            info = sf.info(str(wav_file))
            if info.channels != 16:
                print(f"[{idx}/{len(wav_files)}] ⏭️  Skipped '{wav_file.name}' (has {info.channels} channels, 16 required).")
                skipped_count += 1
                continue
        except Exception as e:
            print(f"[{idx}/{len(wav_files)}] ❌ Error reading header of '{wav_file.name}': {e}")
            error_count += 1
            continue

        # Define output paths
        bformat_file = out_path / f"{wav_file.stem}_AmbiX3_32f.wav"
        binaural_file = (bin_dir / f"{wav_file.stem}_binaural.wav") if render_binaural else None

        if skip_existing and bformat_file.exists():
            if not render_binaural or (binaural_file and binaural_file.exists()):
                print(f"[{idx}/{len(wav_files)}] ⏭️  '{bformat_file.name}' already exists, skipping.")
                skipped_count += 1
                continue

        print(f"\n[{idx}/{len(wav_files)}] 🔄 Processing: {wav_file.name} ({info.duration:.1f}s, {info.samplerate} Hz)")
        t0 = time.time()

        try:
            encode_fliege16_recording(
                input_wav_path=str(wav_file),
                bformat_out_path=str(bformat_file),
                binaural_out_path=str(binaural_file) if binaural_file else None,
                sofa_path=sofa_path,
                cal_gains_path=cal_gains_path,
                yaw_deg=yaw_deg,
                pitch_deg=pitch_deg,
                roll_deg=roll_deg,
                hp_cutoff=hp_cutoff,
                max_gain_db=max_gain_db,
                target_peak_dbfs=target_peak_dbfs,
                normalize_always=normalize_always
            )
            elapsed = time.time() - t0
            print(f"⏱️  Completed in {elapsed:.2f} s.")
            processed_count += 1

        except Exception as e:
            print(f"❌ Error processing '{wav_file.name}': {e}", file=sys.stderr)
            error_count += 1

    total_time = time.time() - start_total
    print("\n" + "=" * 70)
    print(f"📊 BATCH SUMMARY (Total time: {total_time:.2f} s)")
    print(f"   ✅ Successfully processed : {processed_count}")
    print(f"   ⏭️  Skipped                : {skipped_count}")
    print(f"   ❌ Errors                 : {error_count}")

def main():
    parser = argparse.ArgumentParser(
        description="Batch processing of A-Format (16ch) folders to B-Format AmbiX.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    parser.add_argument("input_dir", help="Folder containing 16-channel WAV recordings")
    parser.add_argument("output_dir", help="Destination folder for B-Format files")
    parser.add_argument("-c", "--cal", default=None, help="Capsule calibration .npy file")
    parser.add_argument("-b", "--binaural", action="store_true", help="Also generate binaural versions in /binaural subfolder")
    parser.add_argument("--sofa", default=None, help="Optional path to HRTF .sofa file")
    parser.add_argument("--yaw", type=float, default=0.0, help="Horizontal Yaw rotation (degrees)")
    parser.add_argument("--pitch", type=float, default=0.0, help="Pitch tilt (degrees)")
    parser.add_argument("--roll", type=float, default=0.0, help="Roll tilt (degrees)")
    parser.add_argument("--hpf", type=float, default=35.0, help="High-pass filter frequency (Hz)")
    parser.add_argument("--max-gain", type=float, default=25.0, help="Maximum low-frequency radial gain (dB)")
    parser.add_argument("--peak", type=float, default=-1.0, help="Target peak level (dBFS)")
    parser.add_argument("--norm-always", action="store_true", help="Always normalize to target peak")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite already processed files")

    args = parser.parse_args()

    batch_process_folder(
        input_dir=args.input_dir,
        output_dir=args.output_dir,
        cal_gains_path=args.cal,
        render_binaural=args.binaural,
        sofa_path=args.sofa,
        yaw_deg=args.yaw,
        pitch_deg=args.pitch,
        roll_deg=args.roll,
        hp_cutoff=args.hpf,
        max_gain_db=args.max_gain,
        target_peak_dbfs=args.peak,
        normalize_always=args.norm_always,
        skip_existing=(not args.overwrite)
    )

if __name__ == "__main__":
    main()
