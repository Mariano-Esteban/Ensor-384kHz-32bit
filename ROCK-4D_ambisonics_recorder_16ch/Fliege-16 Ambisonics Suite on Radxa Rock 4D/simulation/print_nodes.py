#!/usr/bin/env python3
"""
Exports the 16 Fliege-Maier quadrature node coordinates (x, y, z) and weights.
"""

import spaudiopy as spa

vecs, weights = spa.grids.load_Fliege_Maier_nodes(grid_order=4)

print("nodes = [")
for v, w in zip(vecs, weights):
    print(f"    ({v[0]:.16f}, {v[1]:.16f}, {v[2]:.16f}, {w:.16f}),")
print("]")
