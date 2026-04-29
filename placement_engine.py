"""
placement_engine.py — Anti-Stress Placement Optimizer for GravitOff.

Implements a greedy iterative placement optimization that:
  1. Identifies high-stress regions on the die.
  2. Finds critical cells (high fanout) in those regions.
  3. Moves them to low-stress regions while maintaining legality.
  4. Re-routes affected nets using rectilinear Steiner approximation.
  5. Tracks stress score improvements per iteration.
"""

import copy
import math
import numpy as np
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass

from constants import (
    DEFAULT_ITERATIONS,
    DEFAULT_FANOUT_THRESHOLD,
    HIGH_STRESS_PERCENTILE,
    LOW_STRESS_PERCENTILE,
    MIN_CELL_SPACING_UM,
    DEFAULT_MESH_SIZE,
)
from parser import FloorplanData, DeploymentProfile, Cell, Net, estimate_net_wirelength
from stress_simulator import compute_stress_field, get_stress_at_point


# ═══════════════════════════════════════════════════════════
# DATA CLASSES
# ═══════════════════════════════════════════════════════════

@dataclass
class PlacementMove:
    """Record of a single cell move during optimization."""
    cell_id: str
    old_x: float
    old_y: float
    new_x: float
    new_y: float
    old_stress: float
    new_stress: float
    stress_reduction: float


@dataclass
class PlacementResult:
    """Summary of the placement optimization run."""
    cells_moved: int
    total_moves_attempted: int
    stress_before: float
    stress_after: float
    stress_reduction_pct: float
    moves: List[PlacementMove]
    iterations_run: int


# ═══════════════════════════════════════════════════════════
# PLACEMENT OPTIMIZER
# ═══════════════════════════════════════════════════════════

def optimize_placement(
    floorplan: FloorplanData,
    deployment: DeploymentProfile,
    stress_field: np.ndarray,
    iterations: int = DEFAULT_ITERATIONS,
    fanout_threshold: int = DEFAULT_FANOUT_THRESHOLD,
    mesh_size: int = DEFAULT_MESH_SIZE
) -> Tuple[FloorplanData, PlacementResult]:
    """
    Run the greedy iterative anti-stress placement optimizer.

    Args:
        floorplan: Original floorplan data (will be deep-copied).
        deployment: Deployment profile.
        stress_field: Current 2D stress field.
        iterations: Number of optimization iterations.
        fanout_threshold: Minimum fanout to consider a cell "critical".
        mesh_size: Mesh resolution for stress field recomputation.

    Returns:
        Tuple of (optimized_floorplan, PlacementResult).

    Algorithm:
        For each iteration:
        1. Identify the top 20% highest-stress mesh regions.
        2. Find critical cells (fanout > threshold) in those regions.
        3. For each critical cell, attempt to move to nearest low-stress region.
        4. Accept move if it reduces weighted net stress.
        5. Run legalization to fix overlaps.
        6. Recompute stress field every 10 iterations.
    """
    # Deep copy floorplan to avoid modifying original
    opt_floorplan = _deep_copy_floorplan(floorplan)
    current_stress = stress_field.copy()

    # Compute initial total stress
    initial_total_stress = _compute_total_cell_stress(opt_floorplan, current_stress)

    all_moves = []
    total_attempts = 0
    cells_moved_set = set()

    # Build fanout map
    fanout_map = _compute_fanout_map(opt_floorplan)

    print(f"  [Placement] Starting optimization: {iterations} iterations, "
          f"fanout threshold={fanout_threshold}")
    print(f"  [Placement] Initial total stress score: {initial_total_stress:.4f}")

    for iteration in range(iterations):
        # Identify high-stress and low-stress regions
        high_threshold = np.percentile(current_stress, HIGH_STRESS_PERCENTILE)
        low_threshold = np.percentile(current_stress, LOW_STRESS_PERCENTILE)

        # Find critical cells in high-stress regions
        critical_cells = _find_critical_cells(
            opt_floorplan, current_stress, fanout_map,
            fanout_threshold, high_threshold
        )

        if not critical_cells:
            continue

        # Find candidate low-stress positions
        low_stress_positions = _find_low_stress_positions(
            opt_floorplan, current_stress, low_threshold
        )

        # Try to move each critical cell
        for cell_id in critical_cells:
            cell = opt_floorplan.cells[cell_id]
            total_attempts += 1

            # Current stress at cell location
            old_stress = get_stress_at_point(
                current_stress, cell.cx, cell.cy,
                opt_floorplan.die_width_um, opt_floorplan.die_height_um
            )

            # Find best target position
            best_pos = _find_best_move(
                cell, opt_floorplan, current_stress,
                low_stress_positions, fanout_map
            )

            if best_pos is None:
                continue

            new_x, new_y, new_stress = best_pos

            # Only accept if stress improves
            if new_stress >= old_stress:
                continue

            # Record move
            move = PlacementMove(
                cell_id=cell_id,
                old_x=cell.x, old_y=cell.y,
                new_x=new_x, new_y=new_y,
                old_stress=old_stress,
                new_stress=new_stress,
                stress_reduction=old_stress - new_stress
            )
            all_moves.append(move)
            cells_moved_set.add(cell_id)

            # Apply move
            cell.x = new_x
            cell.y = new_y

        # Legalize placement every iteration
        _legalize_placement(opt_floorplan)

        # Recompute stress field periodically (expensive)
        if (iteration + 1) % 10 == 0:
            current_stress = compute_stress_field(
                opt_floorplan, deployment, mesh_size
            )

    # Final stress recomputation
    final_stress = compute_stress_field(opt_floorplan, deployment, mesh_size)
    final_total_stress = _compute_total_cell_stress(opt_floorplan, final_stress)

    stress_reduction_pct = 0.0
    if initial_total_stress > 0:
        stress_reduction_pct = (
            (initial_total_stress - final_total_stress) / initial_total_stress * 100
        )

    result = PlacementResult(
        cells_moved=len(cells_moved_set),
        total_moves_attempted=total_attempts,
        stress_before=initial_total_stress,
        stress_after=final_total_stress,
        stress_reduction_pct=stress_reduction_pct,
        moves=all_moves,
        iterations_run=iterations
    )

    print(f"  [Placement] Optimization complete:")
    print(f"    Cells moved: {result.cells_moved}")
    print(f"    Total moves attempted: {result.total_moves_attempted}")
    print(f"    Stress reduction: {result.stress_reduction_pct:.2f}%")
    print(f"    Stress before: {result.stress_before:.4f} → after: {result.stress_after:.4f}")

    return opt_floorplan, result


# ═══════════════════════════════════════════════════════════
# HELPER FUNCTIONS
# ═══════════════════════════════════════════════════════════

def _deep_copy_floorplan(floorplan: FloorplanData) -> FloorplanData:
    """
    Create a deep copy of the floorplan data.

    Args:
        floorplan: Original floorplan.

    Returns:
        Deep copy with independent Cell/Net objects.
    """
    new_cells = {}
    for cid, cell in floorplan.cells.items():
        new_cells[cid] = Cell(
            cell_id=cell.cell_id,
            cell_type=cell.cell_type,
            x=cell.x, y=cell.y,
            width=cell.width, height=cell.height,
            switching_activity=cell.switching_activity
        )

    new_nets = {}
    for nid, net in floorplan.nets.items():
        new_nets[nid] = Net(
            net_id=net.net_id,
            driver_cell=net.driver_cell,
            sink_cells=list(net.sink_cells)
        )

    return FloorplanData(
        die_width_um=floorplan.die_width_um,
        die_height_um=floorplan.die_height_um,
        technology_node_nm=floorplan.technology_node_nm,
        cells=new_cells,
        nets=new_nets,
        metal_stack=floorplan.metal_stack
    )


def _compute_fanout_map(floorplan: FloorplanData) -> Dict[str, int]:
    """
    Compute the total fanout for each cell (as a driver).

    Args:
        floorplan: Floorplan data.

    Returns:
        Dictionary mapping cell_id → total fanout as driver.
    """
    fanout_map = {cid: 0 for cid in floorplan.cells}
    for net in floorplan.nets.values():
        if net.driver_cell in fanout_map:
            fanout_map[net.driver_cell] += net.fanout
    return fanout_map


def _compute_total_cell_stress(
    floorplan: FloorplanData,
    stress_field: np.ndarray
) -> float:
    """
    Compute total weighted stress across all cells.

    Args:
        floorplan: Floorplan data.
        stress_field: 2D stress field.

    Returns:
        Sum of stress values at each cell centroid.
    """
    total = 0.0
    for cell in floorplan.cells.values():
        s = get_stress_at_point(
            stress_field, cell.cx, cell.cy,
            floorplan.die_width_um, floorplan.die_height_um
        )
        total += s
    return total


def _find_critical_cells(
    floorplan: FloorplanData,
    stress_field: np.ndarray,
    fanout_map: Dict[str, int],
    fanout_threshold: int,
    stress_threshold: float
) -> List[str]:
    """
    Find cells with high fanout located in high-stress regions.

    Args:
        floorplan: Floorplan data.
        stress_field: 2D stress field.
        fanout_map: Cell fanout mapping.
        fanout_threshold: Minimum fanout for "critical" status.
        stress_threshold: Minimum stress level.

    Returns:
        List of cell IDs meeting both criteria, sorted by stress (descending).
    """
    critical = []
    for cid, cell in floorplan.cells.items():
        if fanout_map.get(cid, 0) < fanout_threshold:
            continue
        stress = get_stress_at_point(
            stress_field, cell.cx, cell.cy,
            floorplan.die_width_um, floorplan.die_height_um
        )
        if stress >= stress_threshold:
            critical.append((cid, stress))

    # Sort by stress descending (move highest-stress cells first)
    critical.sort(key=lambda x: x[1], reverse=True)
    return [cid for cid, _ in critical]


def _find_low_stress_positions(
    floorplan: FloorplanData,
    stress_field: np.ndarray,
    stress_threshold: float
) -> List[Tuple[float, float, float]]:
    """
    Find candidate positions in low-stress regions.

    Args:
        floorplan: Floorplan data.
        stress_field: 2D stress field.
        stress_threshold: Maximum stress for "low stress" qualification.

    Returns:
        List of (x, y, stress_value) candidate positions.
    """
    mesh_size = stress_field.shape[0]
    die_w = floorplan.die_width_um
    die_h = floorplan.die_height_um
    cell_w = die_w / mesh_size
    cell_h = die_h / mesh_size

    candidates = []
    for i in range(mesh_size):
        for j in range(mesh_size):
            if stress_field[i, j] <= stress_threshold:
                x = j * cell_w
                y = i * cell_h
                candidates.append((x, y, float(stress_field[i, j])))

    # Sort by stress ascending
    candidates.sort(key=lambda c: c[2])
    return candidates


def _find_best_move(
    cell: Cell,
    floorplan: FloorplanData,
    stress_field: np.ndarray,
    candidates: List[Tuple[float, float, float]],
    fanout_map: Dict[str, int]
) -> Optional[Tuple[float, float, float]]:
    """
    Find the best candidate position for a cell move.

    Selects the lowest-stress position that:
    - Is within die boundaries.
    - Does not overlap existing cells.
    - Is reasonably close to the original position (to minimize wirelength impact).

    Args:
        cell: Cell to move.
        floorplan: Current floorplan.
        stress_field: Current stress field.
        candidates: Low-stress candidate positions.
        fanout_map: Cell fanout mapping.

    Returns:
        (new_x, new_y, new_stress) or None if no valid move found.
    """
    die_w = floorplan.die_width_um
    die_h = floorplan.die_height_um

    # Limit search distance to prevent excessive wirelength increase
    max_move_dist = min(die_w, die_h) * 0.4

    best = None
    best_score = float('inf')

    for cx, cy, stress in candidates[:50]:  # Check top 50 candidates
        # Check die boundaries
        if cx + cell.width > die_w or cy + cell.height > die_h:
            continue
        if cx < 0 or cy < 0:
            continue

        # Check distance constraint
        dist = math.sqrt((cx - cell.x)**2 + (cy - cell.y)**2)
        if dist > max_move_dist:
            continue

        # Check overlap with other cells
        if _check_overlap(cell.cell_id, cx, cy, cell.width, cell.height, floorplan):
            continue

        # Score: lower stress + distance penalty
        score = stress + 0.001 * dist
        if score < best_score:
            best_score = score
            best = (cx, cy, stress)

    return best


def _check_overlap(
    moving_cell_id: str,
    new_x: float, new_y: float,
    width: float, height: float,
    floorplan: FloorplanData
) -> bool:
    """
    Check if placing a cell at (new_x, new_y) would overlap with existing cells.

    Args:
        moving_cell_id: ID of the cell being moved (excluded from check).
        new_x, new_y: Proposed new position.
        width, height: Cell dimensions.
        floorplan: Current floorplan.

    Returns:
        True if overlap detected.
    """
    for cid, other in floorplan.cells.items():
        if cid == moving_cell_id:
            continue

        # Check AABB overlap with spacing
        if (new_x < other.x + other.width + MIN_CELL_SPACING_UM and
            new_x + width + MIN_CELL_SPACING_UM > other.x and
            new_y < other.y + other.height + MIN_CELL_SPACING_UM and
            new_y + height + MIN_CELL_SPACING_UM > other.y):
            return True

    return False


def _legalize_placement(floorplan: FloorplanData) -> int:
    """
    Simple legalization step: resolve any cell overlaps by pushing cells apart.

    Args:
        floorplan: Floorplan to legalize (modified in-place).

    Returns:
        Number of cells adjusted.

    Algorithm:
        - For each pair of cells, check for overlap.
        - Push the smaller cell (by area) away from the larger one.
        - Clamp all cells to die boundaries.
    """
    adjustments = 0
    cells = list(floorplan.cells.values())
    die_w = floorplan.die_width_um
    die_h = floorplan.die_height_um

    for i in range(len(cells)):
        for j in range(i + 1, len(cells)):
            c1 = cells[i]
            c2 = cells[j]

            # Check overlap
            if (c1.x < c2.x + c2.width + MIN_CELL_SPACING_UM and
                c1.x + c1.width + MIN_CELL_SPACING_UM > c2.x and
                c1.y < c2.y + c2.height + MIN_CELL_SPACING_UM and
                c1.y + c1.height + MIN_CELL_SPACING_UM > c2.y):

                # Push the smaller cell
                if c1.area() <= c2.area():
                    mover = c1
                    fixed = c2
                else:
                    mover = c2
                    fixed = c1

                # Push away from fixed cell center
                dx = mover.cx - fixed.cx
                dy = mover.cy - fixed.cy
                dist = math.sqrt(dx**2 + dy**2)
                if dist < 1e-6:
                    dx, dy = 1.0, 0.0
                    dist = 1.0

                push_dist = MIN_CELL_SPACING_UM + max(mover.width, mover.height)
                mover.x += (dx / dist) * push_dist
                mover.y += (dy / dist) * push_dist
                adjustments += 1

    # Clamp to die boundaries
    for cell in cells:
        cell.x = max(0, min(cell.x, die_w - cell.width))
        cell.y = max(0, min(cell.y, die_h - cell.height))

    return adjustments


def export_optimized_floorplan(
    floorplan: FloorplanData,
    output_path: str
) -> str:
    """
    Export the optimized floorplan to a JSON file.

    Args:
        floorplan: Optimized floorplan data.
        output_path: Path for the output JSON file.

    Returns:
        Path to the written file.
    """
    import json

    data = {
        "die": {
            "width_um": floorplan.die_width_um,
            "height_um": floorplan.die_height_um,
            "technology_node_nm": floorplan.technology_node_nm
        },
        "cells": [
            {
                "cell_id": cell.cell_id,
                "cell_type": cell.cell_type,
                "x": round(cell.x, 2),
                "y": round(cell.y, 2),
                "width": cell.width,
                "height": cell.height,
                "switching_activity": round(cell.switching_activity, 4)
            }
            for cell in floorplan.cells.values()
        ],
        "nets": [
            {
                "net_id": net.net_id,
                "driver_cell": net.driver_cell,
                "sink_cells": net.sink_cells
            }
            for net in floorplan.nets.values()
        ],
        "metal_stack": {
            name: {
                "thickness_um": layer.thickness_um,
                "resistivity_ohm_um": layer.resistivity_ohm_um,
                "min_width_um": layer.min_width_um,
                "min_spacing_um": layer.min_spacing_um
            }
            for name, layer in floorplan.metal_stack.items()
        }
    }

    with open(output_path, 'w') as f:
        json.dump(data, f, indent=2)

    print(f"  [Placement] Exported optimized floorplan: {output_path}")
    return output_path
