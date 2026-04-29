"""
via_inserter.py — Redundant Via Insertion Engine for GravitOff.

After placement optimization, this module:
  1. Re-evaluates the stress field on the optimized layout.
  2. Identifies via locations in high-stress mesh cells (above 70th percentile).
  3. Inserts redundant (double) vias at flagged locations.
  4. Reports total vias inserted and estimated MTTF improvement.

Industry data shows ~40% MTTF improvement per redundant via insertion.
"""

import numpy as np
from typing import Dict, List, Tuple
from dataclasses import dataclass

from constants import (
    VIA_STRESS_PERCENTILE,
    VIA_MTTF_IMPROVEMENT_FACTOR,
    DEFAULT_MESH_SIZE,
)
from parser import FloorplanData, DeploymentProfile, Net, estimate_net_segments
from stress_simulator import compute_stress_field, get_stress_at_point


# ═══════════════════════════════════════════════════════════
# DATA CLASSES
# ═══════════════════════════════════════════════════════════

@dataclass
class ViaLocation:
    """Represents a via location on the die."""
    x: float              # μm
    y: float              # μm
    net_id: str
    layer_transition: str  # e.g., "M1→M2"
    stress_score: float
    is_redundant: bool     # True if a redundant via was inserted


@dataclass
class ViaInsertionResult:
    """Summary of the redundant via insertion process."""
    total_vias_identified: int
    vias_in_high_stress: int
    redundant_vias_inserted: int
    estimated_mttf_improvement_pct: float
    via_locations: List[ViaLocation]


# ═══════════════════════════════════════════════════════════
# VIA LOCATION ESTIMATION
# ═══════════════════════════════════════════════════════════

def estimate_via_locations(
    floorplan: FloorplanData
) -> List[ViaLocation]:
    """
    Estimate via locations from the routing topology.

    For each net, vias are placed at the L-bend points of the
    rectilinear routes between driver and sinks (where horizontal
    and vertical segments meet — requiring a layer transition).

    Args:
        floorplan: Floorplan data with cells and nets.

    Returns:
        List of ViaLocation objects (without stress scores filled in).

    Algorithm:
        - For each net, compute L-shaped routes from driver to sinks.
        - The corner point of each L-route requires a via (layer change).
        - Assign alternating layer transitions (M1→M2, M2→M3, etc.).
    """
    vias = []
    metal_layers = sorted(floorplan.metal_stack.keys())

    for net in floorplan.nets.values():
        driver = floorplan.cells.get(net.driver_cell)
        if not driver:
            continue

        for idx, sink_id in enumerate(net.sink_cells):
            sink = floorplan.cells.get(sink_id)
            if not sink:
                continue

            # L-bend point: horizontal from driver, then vertical to sink
            via_x = sink.cx
            via_y = driver.cy

            # Assign layer transition
            layer_idx = idx % max(1, len(metal_layers) - 1)
            if layer_idx + 1 < len(metal_layers):
                layer_trans = f"{metal_layers[layer_idx]}→{metal_layers[layer_idx + 1]}"
            else:
                layer_trans = f"{metal_layers[-2]}→{metal_layers[-1]}"

            vias.append(ViaLocation(
                x=via_x,
                y=via_y,
                net_id=net.net_id,
                layer_transition=layer_trans,
                stress_score=0.0,
                is_redundant=False
            ))

    return vias


# ═══════════════════════════════════════════════════════════
# REDUNDANT VIA INSERTION
# ═══════════════════════════════════════════════════════════

def insert_redundant_vias(
    floorplan: FloorplanData,
    deployment: DeploymentProfile,
    stress_field: np.ndarray,
    mesh_size: int = DEFAULT_MESH_SIZE
) -> ViaInsertionResult:
    """
    Identify and insert redundant vias in high-stress regions.

    Args:
        floorplan: Optimized floorplan data.
        deployment: Deployment profile.
        stress_field: Current 2D stress field (post-optimization).
        mesh_size: Mesh resolution.

    Returns:
        ViaInsertionResult with statistics and via locations.

    Algorithm:
        1. Estimate all via locations from routing topology.
        2. Look up stress score at each via location.
        3. Compute the 70th percentile stress threshold.
        4. Flag all vias above threshold for redundant insertion.
        5. Calculate estimated MTTF improvement.
    """
    # Step 1: Estimate via locations
    vias = estimate_via_locations(floorplan)

    if not vias:
        print("  [ViaInserter] No vias identified in the design.")
        return ViaInsertionResult(
            total_vias_identified=0,
            vias_in_high_stress=0,
            redundant_vias_inserted=0,
            estimated_mttf_improvement_pct=0.0,
            via_locations=[]
        )

    # Step 2: Look up stress at each via location
    for via in vias:
        via.stress_score = get_stress_at_point(
            stress_field,
            via.x, via.y,
            floorplan.die_width_um,
            floorplan.die_height_um
        )

    # Step 3: Compute stress threshold
    stress_scores = [v.stress_score for v in vias]
    stress_threshold = np.percentile(stress_scores, VIA_STRESS_PERCENTILE)

    # Step 4: Flag and insert redundant vias
    redundant_count = 0
    for via in vias:
        if via.stress_score >= stress_threshold:
            via.is_redundant = True
            redundant_count += 1

    # Step 5: Estimate MTTF improvement
    # Each redundant via improves MTTF by ~40% (industry estimate)
    # Overall improvement weighted by ratio of redundant vias
    total_vias = len(vias)
    if total_vias > 0:
        improvement_pct = (redundant_count / total_vias) * VIA_MTTF_IMPROVEMENT_FACTOR * 100
    else:
        improvement_pct = 0.0

    result = ViaInsertionResult(
        total_vias_identified=total_vias,
        vias_in_high_stress=redundant_count,
        redundant_vias_inserted=redundant_count,
        estimated_mttf_improvement_pct=improvement_pct,
        via_locations=vias
    )

    print(f"  [ViaInserter] Via insertion complete:")
    print(f"    Total vias identified: {result.total_vias_identified}")
    print(f"    Vias in high-stress zones: {result.vias_in_high_stress}")
    print(f"    Redundant vias inserted: {result.redundant_vias_inserted}")
    print(f"    Estimated MTTF improvement: {result.estimated_mttf_improvement_pct:.1f}%")

    return result
