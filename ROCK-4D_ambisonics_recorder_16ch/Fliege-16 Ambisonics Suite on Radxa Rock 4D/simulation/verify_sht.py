#!/usr/bin/env python3
"""
Spherical Harmonic Transform (SHT) accuracy validator for the 16 Fliege-Maier nodes.
"""

import numpy as np
import spaudiopy as spa

# 1. Load the 16 nodes and weights
vecs, weights = spa.grids.load_Fliege_Maier_nodes(grid_order=4)

# 2. Convert Cartesian coordinates (x, y, z) to spherical (azimuth, colatitude/zenith)
azi, zen, _ = spa.utils.cart2sph(*vecs.T)

# 3. Example function evaluated at the 16 nodes
f_vals = vecs[:, 0] + 0.5 * (vecs[:, 2]**2)

# 4. Project up to order N=2 (9 coefficients) using cubature weights
N_order = 2
coeffs = spa.sph.sht(f_vals, N_order, azi, zen, sh_type='real', weights=weights)

print("Spherical harmonic coefficients (ACN 0 to 8):")
print(coeffs)

# Reconstruct the function at the same 16 nodes to check the error
f_reconstructed = spa.sph.inverse_sht(coeffs, azi, zen, sh_type='real')

error_max = np.max(np.abs(f_vals - f_reconstructed.flatten()))
print(f"Maximum reconstruction error: {error_max:.2e}")

# Real spherical harmonics basis matrix (16 nodes x 9 channels)
Y = spa.sph.sh_matrix(N_order, azi, zen, sh_type='real')

# Least-squares projection (pseudoinverse) -> precision ~1e-15
coeffs_exact = np.linalg.pinv(Y) @ f_vals
f_rec_exact = Y @ coeffs_exact

print(f"Error with pseudoinverse: {np.max(np.abs(f_vals - f_rec_exact)):.2e}")
