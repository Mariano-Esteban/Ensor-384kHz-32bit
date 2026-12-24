#!/usr/bin/env python3
"""
Spatial acoustic energy map generator (Azimuth vs. Elevation)
from 3rd-order (16-channel) B-Format AmbiX (ACN / SN3D) recordings.
"""

import argparse
import numpy as np
import soundfile as sf
import matplotlib.pyplot as plt
import spaudiopy as spa

def plot_acoustic_energy_map(
    bformat_wav_path,
    output_img_path=None,
    start_sec=0.0,
    duration_sec=None,
    order=3,
    dynamic_range_db=15.0
):
    """
    Computes and plots the directional energy map (dB) over the entire sphere
    using plane-wave decomposition (PWD / Hypercardioid beamforming).
    """
    # 1. Read B-Format file (SN3D)
    info = sf.info(bformat_wav_path)
    fs = info.samplerate
    start_frame = int(start_sec * fs)
    frames_to_read = int(duration_sec * fs) if duration_sec is not None else -1

    b_sn3d, _ = sf.read(
        bformat_wav_path,
        start=start_frame,
        frames=frames_to_read,
        always_2d=True
    )
    b_sn3d = b_sn3d.T  # Shape: (16, samples)

    num_channels = (order + 1) ** 2
    if b_sn3d.shape[0] < num_channels:
        raise ValueError(f"File has {b_sn3d.shape[0]} channels ({num_channels} required for order {order}).")

    # Convert to N3D for orthonormal projection
    b_n3d = spa.sph.sn3d_to_n3d(b_sn3d[:num_channels])

    # 2. Create dense spherical grid (Azimuth: -180° to +180°, Elevation: -90° to +90°)
    n_azi = 181  # 2° horizontal resolution
    n_ele = 91   # 2° vertical resolution
    azi_deg = np.linspace(-180.0, 180.0, n_azi)
    ele_deg = np.linspace(-90.0, 90.0, n_ele)

    AZI_GRID, ELE_GRID = np.meshgrid(azi_deg, ele_deg)
    azi_rad = np.radians(AZI_GRID.ravel())
    zen_rad = np.radians(90.0 - ELE_GRID.ravel())  # Colatitude

    # 3. Directional evaluation matrix (N_points, (order+1)^2)
    # In N3D, directly evaluating Y_nm corresponds to hypercardioid beamforming (maximum resolution)
    Y_grid = spa.sph.sh_matrix(order, azi_rad, zen_rad, sh_type='real')

    # 4. Compute mean energy (power) in every direction of the sphere
    # Power = diagonal(Y_grid @ R_xx @ Y_grid.T), where R_xx is the spatial covariance matrix (16x16)
    # Computing R_xx (16x16) first makes the process nearly instantaneous regardless of audio duration
    R_xx = (b_n3d @ b_n3d.T) / b_n3d.shape[1]
    power_map = np.sum((Y_grid @ R_xx) * Y_grid, axis=1)
    power_map = np.maximum(power_map, 1e-16)  # Avoid log(0)

    # Convert to decibels relative to the maximum peak (0 dB = loudest direction)
    energy_db = 10.0 * np.log10(power_map)
    energy_db -= np.max(energy_db)
    energy_grid = energy_db.reshape(n_ele, n_azi)

    # Locate the exact coordinates of the energy maximum
    max_idx = np.unravel_index(np.argmax(energy_grid), energy_grid.shape)
    peak_ele = ELE_GRID[max_idx]
    peak_azi = AZI_GRID[max_idx]
    print(f"🎯 Maximum energy peak detected at: Azimuth = {peak_azi:+.1f}°, Elevation = {peak_ele:+.1f}°")

    # 5. Generate equirectangular plot
    fig, ax = plt.subplots(figsize=(11, 5.5), dpi=120)

    levels = np.linspace(-dynamic_range_db, 0.0, 31)
    contour = ax.contourf(
        AZI_GRID, ELE_GRID, energy_grid,
        levels=levels, cmap="inferno", extend="min"
    )
    cbar = fig.colorbar(contour, ax=ax, pad=0.02)
    cbar.set_label("Relative Acoustic Energy (dB)", fontsize=10)

    # Mark the maximum intensity point and cardinal reference lines
    ax.plot(peak_azi, peak_ele, marker="+", color="cyan", markersize=12, markeredgewidth=2,
            label=f"Maximum ({peak_azi:+.0f}°, {peak_ele:+.0f}°)")
    ax.axhline(0, color="white", linestyle="--", linewidth=0.7, alpha=0.5)
    ax.axvline(0, color="white", linestyle="--", linewidth=0.7, alpha=0.5)

    # Standard Ambisonics orientation labels
    ax.text(0, -83, "FRONT (0°)", color="white", ha="center", fontsize=8, fontweight="bold")
    ax.text(90, -83, "LEFT (+90°)", color="white", ha="center", fontsize=8)
    ax.text(-90, -83, "RIGHT (-90°)", color="white", ha="center", fontsize=8)
    ax.text(175, -83, "BACK", color="white", ha="right", fontsize=8)

    time_label = f"{start_sec:.1f}s – {(start_sec + duration_sec):.1f}s" if duration_sec else f"from {start_sec:.1f}s (full)"
    ax.set_title(f"Spatial Acoustic Energy Map (Order {order} | Window: {time_label})", fontsize=12, fontweight="bold")
    ax.set_xlabel("Azimuth (°)  [+ Left / - Right]", fontsize=10)
    ax.set_ylabel("Elevation (°)  [+ Up / - Down]", fontsize=10)
    ax.set_xlim(-180, 180)
    ax.set_ylim(-90, 90)
    ax.set_xticks(np.arange(-180, 181, 45))
    ax.set_yticks(np.arange(-90, 91, 30))
    ax.grid(True, linestyle=":", alpha=0.3, color="white")
    ax.legend(loc="upper right", framealpha=0.6)

    plt.tight_layout()

    if output_img_path:
        plt.savefig(output_img_path, dpi=150)
        print(f"🖼️  Map saved to: {output_img_path}")
    else:
        plt.show()

def main():
    parser = argparse.ArgumentParser(
        description="Visualize the 3D spatial energy map of a B-Format AmbiX file.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    parser.add_argument("bformat_wav", help="B-Format AmbiX WAV file (16 channels)")
    parser.add_argument("-o", "--output", default=None, help="Optional path to save PNG image (otherwise opens window)")
    parser.add_argument("--start", type=float, default=0.0, help="Start second to analyze")
    parser.add_argument("--dur", type=float, default=None, help="Duration in seconds to analyze (None = full)")
    parser.add_argument("--order", type=int, choices=[1, 2, 3], default=3, help="Spatial order to evaluate")
    parser.add_argument("--range", type=float, default=15.0, help="Heatmap dynamic range in dB")

    args = parser.parse_args()
    plot_acoustic_energy_map(
        bformat_wav_path=args.bformat_wav,
        output_img_path=args.output,
        start_sec=args.start,
        duration_sec=args.dur,
        order=args.order,
        dynamic_range_db=args.range
    )

if __name__ == "__main__":
    main()
