"""
stress_simulator.py — 2D Stress Field Simulator for GravitOff.

Implements a lightweight finite element analysis (FEA) model over the die grid.
Computes composite stress scores from three components:
  1. Gravitational stress — based on gravity vector and wire orientation
  2. Thermal stress — based on cell switching activity and CTE mismatch
  3. Vibration stress — based on wire lengths and resonance with vibration band

Outputs an N×N stress heatmap as a NumPy array and generates Matplotlib
visualizations with cell overlay.
"""

import math
import numpy as np
import matplotlib
matplotlib.use('Agg')  # Non-interactive backend
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from matplotlib.colors import LinearSegmentedColormap
from typing import Dict, Optional, Tuple

from constants import (
    DEFAULT_MESH_SIZE,
    GRAVITY_STRESS_WEIGHT,
    THERMAL_STRESS_WEIGHT,
    VIBRATION_STRESS_WEIGHT,
    GRAVITY_ACCELERATION,
    COPPER_DENSITY,
    COPPER_YOUNGS_MODULUS,
    CTE_MISMATCH,
    REFERENCE_TEMPERATURE_C,
    THERMAL_SCALING_FACTOR,
    VIBRATION_WIRE_LENGTH_REF_UM,
    VIBRATION_RESONANCE_BANDWIDTH_HZ,
    ENVIRONMENT_STRESS_MULTIPLIER,
    STRESS_MULTIPLIER_MIN,
    STRESS_MULTIPLIER_MAX,
)
from parser import FloorplanData, DeploymentProfile, Cell, Net, estimate_net_segments


# ═══════════════════════════════════════════════════════════
# STRESS FIELD COMPUTATION
# ═══════════════════════════════════════════════════════════

def compute_stress_field(
    floorplan: FloorplanData,
    deployment: DeploymentProfile,
    mesh_size: int = DEFAULT_MESH_SIZE
) -> np.ndarray:
    """
    Compute the composite 2D stress field over the die.

    Args:
        floorplan: Parsed floorplan data with cells, nets, and metal stack.
        deployment: Deployment profile with gravity, vibration, and temperature.
        mesh_size: Number of divisions along each axis (N×N mesh).

    Returns:
        2D NumPy array of shape (mesh_size, mesh_size) with composite stress
        scores normalized to [0, 1].

    Algorithm:
        1. Create N×N mesh covering the die area.
        2. For each mesh cell, compute:
           - Gravitational stress: dot product of gravity vector with
             wire density orientation at that location.
           - Thermal stress: weighted sum of nearby cell switching activities,
             scaled by CTE mismatch and temperature delta.
           - Vibration stress: proportional to wire length passing through
             the mesh cell and resonance with vibration frequency.
        3. Combine with configurable weights and normalize to [0, 1].
        4. Apply environment stress multiplier.
    """
    die_w = floorplan.die_width_um
    die_h = floorplan.die_height_um
    cells = floorplan.cells
    nets = floorplan.nets

    # Mesh cell dimensions
    cell_w = die_w / mesh_size
    cell_h = die_h / mesh_size

    # Initialize component arrays
    grav_stress = np.zeros((mesh_size, mesh_size))
    thermal_stress = np.zeros((mesh_size, mesh_size))
    vibration_stress = np.zeros((mesh_size, mesh_size))

    # ── Gravity vector components ──
    grav_angle_rad = math.radians(deployment.gravity_direction_deg)
    grav_x = math.sin(grav_angle_rad)   # horizontal component
    grav_y = -math.cos(grav_angle_rad)  # vertical component (screen coords)

    # ── Temperature delta ──
    temp_delta = deployment.temp_max_celsius - REFERENCE_TEMPERATURE_C

    # ── Compute wire segments for all nets ──
    all_segments = []
    for net in nets.values():
        segs = estimate_net_segments(net, cells)
        all_segments.extend(segs)

    # ── Populate mesh cells ──
    for i in range(mesh_size):
        for j in range(mesh_size):
            # Mesh cell center coordinates
            mx = (j + 0.5) * cell_w
            my = (i + 0.5) * cell_h

            # --- Gravitational stress ---
            grav_stress[i, j] = _compute_gravity_stress_at(
                mx, my, cell_w, cell_h, grav_x, grav_y, all_segments
            )

            # --- Thermal stress ---
            thermal_stress[i, j] = _compute_thermal_stress_at(
                mx, my, cell_w, cell_h, cells, temp_delta
            )

            # --- Vibration stress ---
            vibration_stress[i, j] = _compute_vibration_stress_at(
                mx, my, cell_w, cell_h, all_segments, deployment
            )

    # ── Normalize each component to [0, 1] ──
    grav_stress = _safe_normalize(grav_stress)
    thermal_stress = _safe_normalize(thermal_stress)
    vibration_stress = _safe_normalize(vibration_stress)

    # ── Composite weighted stress ──
    composite = (
        GRAVITY_STRESS_WEIGHT * grav_stress +
        THERMAL_STRESS_WEIGHT * thermal_stress +
        VIBRATION_STRESS_WEIGHT * vibration_stress
    )

    # ── Apply environment multiplier ──
    env_mult = ENVIRONMENT_STRESS_MULTIPLIER.get(deployment.environment, 1.0)
    composite *= env_mult

    # ── Final normalization ──
    composite = _safe_normalize(composite)

    print(f"  [StressSim] Computed {mesh_size}×{mesh_size} stress field: "
          f"min={composite.min():.4f}, max={composite.max():.4f}, "
          f"mean={composite.mean():.4f}")

    return composite


def _compute_gravity_stress_at(
    mx: float, my: float, cell_w: float, cell_h: float,
    grav_x: float, grav_y: float,
    segments: list
) -> float:
    """
    Compute gravitational stress at a mesh cell.

    The stress is proportional to how many wire segments pass through
    or near this cell, weighted by the dot product of the gravity vector
    with the perpendicular direction of each wire segment (max sag risk
    when gravity is perpendicular to the wire).

    Args:
        mx, my: Mesh cell center coordinates.
        cell_w, cell_h: Mesh cell dimensions.
        grav_x, grav_y: Gravity vector components.
        segments: List of (x1, y1, x2, y2) wire segments.

    Returns:
        Unnormalized gravitational stress value.
    """
    stress = 0.0
    for x1, y1, x2, y2 in segments:
        # Check if segment passes near this mesh cell
        if not _segment_near_cell(x1, y1, x2, y2, mx, my, cell_w, cell_h):
            continue

        seg_len = math.sqrt((x2 - x1)**2 + (y2 - y1)**2)
        if seg_len < 1e-6:
            continue

        # Wire direction (unit vector)
        wire_dx = (x2 - x1) / seg_len
        wire_dy = (y2 - y1) / seg_len

        # Perpendicular to wire
        perp_x = -wire_dy
        perp_y = wire_dx

        # Dot product of gravity with wire perpendicular = sag factor
        sag_factor = abs(grav_x * perp_x + grav_y * perp_y)

        # Stress proportional to segment length × sag factor
        stress += seg_len * sag_factor

    return stress


def _compute_thermal_stress_at(
    mx: float, my: float, cell_w: float, cell_h: float,
    cells: Dict[str, Cell], temp_delta: float
) -> float:
    """
    Compute thermal stress at a mesh cell.

    Uses cell switching activity as a proxy for local heat generation.
    Stress includes CTE mismatch contribution scaled by temperature delta.

    Args:
        mx, my: Mesh cell center coordinates.
        cell_w, cell_h: Mesh cell dimensions.
        cells: Dictionary of cells.
        temp_delta: Temperature above reference (°C).

    Returns:
        Unnormalized thermal stress value.
    """
    stress = 0.0
    influence_radius = max(cell_w, cell_h) * 3.0  # thermal influence zone

    for cell in cells.values():
        dist = math.sqrt((cell.cx - mx)**2 + (cell.cy - my)**2)
        if dist > influence_radius:
            continue

        # Inverse-distance weighting of switching activity
        weight = 1.0 / (1.0 + dist / (cell_w * 0.5))
        thermal_contrib = cell.switching_activity * weight

        # CTE mismatch stress
        cte_stress = abs(CTE_MISMATCH) * temp_delta * THERMAL_SCALING_FACTOR
        stress += thermal_contrib * (1.0 + cte_stress)

    return stress


def _compute_vibration_stress_at(
    mx: float, my: float, cell_w: float, cell_h: float,
    segments: list, deployment: DeploymentProfile
) -> float:
    """
    Compute vibration-induced stress at a mesh cell.

    Proportional to wire length passing through the cell, with a
    resonance factor based on how the wire's natural frequency relates
    to the deployment vibration band.

    Args:
        mx, my: Mesh cell center coordinates.
        cell_w, cell_h: Mesh cell dimensions.
        segments: List of wire segments.
        deployment: Deployment profile.

    Returns:
        Unnormalized vibration stress value.
    """
    stress = 0.0
    vib_center = (deployment.vibration_freq_min_hz + deployment.vibration_freq_max_hz) / 2.0
    vib_bandwidth = deployment.vibration_freq_max_hz - deployment.vibration_freq_min_hz

    for x1, y1, x2, y2 in segments:
        if not _segment_near_cell(x1, y1, x2, y2, mx, my, cell_w, cell_h):
            continue

        seg_len = math.sqrt((x2 - x1)**2 + (y2 - y1)**2)
        if seg_len < 1e-6:
            continue

        # Estimate wire natural frequency (simplified beam model)
        # f_n ∝ 1/L² — longer wires resonate at lower frequencies
        if seg_len > 0:
            est_freq = VIBRATION_WIRE_LENGTH_REF_UM**2 / (seg_len**2 + 1e-6) * vib_center
        else:
            est_freq = 0

        # Resonance factor: higher when wire frequency is within vibration band
        freq_delta = abs(est_freq - vib_center)
        resonance = math.exp(-(freq_delta**2) / (2 * (vib_bandwidth / 2)**2 + 1e-6))

        # Stress proportional to length × resonance × amplitude
        stress += seg_len * resonance * deployment.vibration_amplitude_g

    return stress


# ═══════════════════════════════════════════════════════════
# STRESS FIELD UTILITIES
# ═══════════════════════════════════════════════════════════

def _segment_near_cell(
    x1: float, y1: float, x2: float, y2: float,
    mx: float, my: float, cell_w: float, cell_h: float
) -> bool:
    """
    Check if a wire segment passes near a mesh cell.

    Uses bounding box overlap with a small margin.

    Args:
        x1, y1, x2, y2: Segment endpoints.
        mx, my: Mesh cell center.
        cell_w, cell_h: Mesh cell dimensions.

    Returns:
        True if the segment's bounding box overlaps the mesh cell.
    """
    margin = max(cell_w, cell_h) * 0.5
    seg_min_x = min(x1, x2) - margin
    seg_max_x = max(x1, x2) + margin
    seg_min_y = min(y1, y2) - margin
    seg_max_y = max(y1, y2) + margin

    cell_min_x = mx - cell_w / 2
    cell_max_x = mx + cell_w / 2
    cell_min_y = my - cell_h / 2
    cell_max_y = my + cell_h / 2

    return not (seg_max_x < cell_min_x or seg_min_x > cell_max_x or
                seg_max_y < cell_min_y or seg_min_y > cell_max_y)


def _safe_normalize(arr: np.ndarray) -> np.ndarray:
    """
    Normalize array to [0, 1] range, handling zero-range case.

    Args:
        arr: Input NumPy array.

    Returns:
        Normalized array.
    """
    vmin = arr.min()
    vmax = arr.max()
    if vmax - vmin < 1e-12:
        return np.zeros_like(arr)
    return (arr - vmin) / (vmax - vmin)


def get_stress_at_point(
    stress_field: np.ndarray,
    x: float, y: float,
    die_width: float, die_height: float
) -> float:
    """
    Look up the stress value at a given (x, y) coordinate on the die.

    Args:
        stress_field: 2D stress array (mesh_size × mesh_size).
        x, y: Coordinates in μm.
        die_width, die_height: Die dimensions in μm.

    Returns:
        Stress value at the given location, clamped to valid indices.
    """
    mesh_size = stress_field.shape[0]
    col = int(x / die_width * mesh_size)
    row = int(y / die_height * mesh_size)
    col = max(0, min(col, mesh_size - 1))
    row = max(0, min(row, mesh_size - 1))
    return float(stress_field[row, col])


def get_stress_multiplier(
    stress_field: np.ndarray,
    x: float, y: float,
    die_width: float, die_height: float
) -> float:
    """
    Get the stress-adjusted current density multiplier at a point.

    Maps normalized stress [0, 1] → multiplier [STRESS_MULTIPLIER_MIN, STRESS_MULTIPLIER_MAX].

    Args:
        stress_field: 2D stress array.
        x, y: Coordinates in μm.
        die_width, die_height: Die dimensions.

    Returns:
        Current density multiplier in [1.0, 2.5].
    """
    s = get_stress_at_point(stress_field, x, y, die_width, die_height)
    return STRESS_MULTIPLIER_MIN + s * (STRESS_MULTIPLIER_MAX - STRESS_MULTIPLIER_MIN)


# ═══════════════════════════════════════════════════════════
# DECOMPOSED STRESS FIELDS
# ═══════════════════════════════════════════════════════════

def compute_gravity_field(
    floorplan: FloorplanData,
    deployment: DeploymentProfile,
    mesh_size: int = DEFAULT_MESH_SIZE
) -> np.ndarray:
    """
    Compute only the gravitational stress component.

    Args:
        floorplan: Parsed floorplan data.
        deployment: Deployment profile.
        mesh_size: Mesh resolution.

    Returns:
        Normalized gravitational stress field.
    """
    die_w = floorplan.die_width_um
    die_h = floorplan.die_height_um
    cell_w = die_w / mesh_size
    cell_h = die_h / mesh_size

    grav_angle_rad = math.radians(deployment.gravity_direction_deg)
    grav_x = math.sin(grav_angle_rad)
    grav_y = -math.cos(grav_angle_rad)

    all_segments = []
    for net in floorplan.nets.values():
        all_segments.extend(estimate_net_segments(net, floorplan.cells))

    field = np.zeros((mesh_size, mesh_size))
    for i in range(mesh_size):
        for j in range(mesh_size):
            mx = (j + 0.5) * cell_w
            my = (i + 0.5) * cell_h
            field[i, j] = _compute_gravity_stress_at(
                mx, my, cell_w, cell_h, grav_x, grav_y, all_segments
            )
    return _safe_normalize(field)


def compute_thermal_field(
    floorplan: FloorplanData,
    deployment: DeploymentProfile,
    mesh_size: int = DEFAULT_MESH_SIZE
) -> np.ndarray:
    """
    Compute only the thermal stress component.

    Args:
        floorplan: Parsed floorplan data.
        deployment: Deployment profile.
        mesh_size: Mesh resolution.

    Returns:
        Normalized thermal stress field.
    """
    die_w = floorplan.die_width_um
    die_h = floorplan.die_height_um
    cell_w = die_w / mesh_size
    cell_h = die_h / mesh_size
    temp_delta = deployment.temp_max_celsius - REFERENCE_TEMPERATURE_C

    field = np.zeros((mesh_size, mesh_size))
    for i in range(mesh_size):
        for j in range(mesh_size):
            mx = (j + 0.5) * cell_w
            my = (i + 0.5) * cell_h
            field[i, j] = _compute_thermal_stress_at(
                mx, my, cell_w, cell_h, floorplan.cells, temp_delta
            )
    return _safe_normalize(field)


# ═══════════════════════════════════════════════════════════
# HEATMAP VISUALIZATION
# ═══════════════════════════════════════════════════════════

def visualize_stress_heatmap(
    stress_field: np.ndarray,
    floorplan: FloorplanData,
    output_path: str,
    title: str = "Composite Stress Heatmap",
    show_cells: bool = True
) -> str:
    """
    Generate a stress heatmap visualization with cell placement overlay.

    Args:
        stress_field: 2D stress array (mesh_size × mesh_size).
        floorplan: Floorplan data for cell overlay.
        output_path: File path to save the PNG image.
        title: Plot title.
        show_cells: Whether to overlay cell rectangles.

    Returns:
        Path to the saved image file.

    Algorithm:
        - Create a Matplotlib figure with the stress heatmap.
        - Use a custom blue→yellow→red colormap.
        - Overlay cell placements as labeled rectangles.
        - Add colorbar, axis labels, and grid.
    """
    fig, ax = plt.subplots(1, 1, figsize=(10, 8))

    # Custom colormap: deep blue → cyan → yellow → orange → deep red
    colors = ['#0d1b2a', '#1b4965', '#2a9d8f', '#e9c46a', '#f4845f', '#e63946']
    cmap = LinearSegmentedColormap.from_list('gravitoff_stress', colors, N=256)

    die_w = floorplan.die_width_um
    die_h = floorplan.die_height_um

    # Plot heatmap
    im = ax.imshow(
        stress_field,
        cmap=cmap,
        extent=[0, die_w, die_h, 0],
        aspect='equal',
        interpolation='bilinear',
        vmin=0, vmax=1
    )

    # Overlay cells
    if show_cells:
        for cell in floorplan.cells.values():
            rect = patches.Rectangle(
                (cell.x, cell.y), cell.width, cell.height,
                linewidth=1.0,
                edgecolor='white',
                facecolor='none',
                alpha=0.8,
                linestyle='-'
            )
            ax.add_patch(rect)
            ax.text(
                cell.cx, cell.cy, cell.cell_id,
                fontsize=5, color='white',
                ha='center', va='center',
                fontweight='bold',
                alpha=0.9
            )

    # Colorbar
    cbar = fig.colorbar(im, ax=ax, shrink=0.85, pad=0.02)
    cbar.set_label('Composite Stress (normalized)', fontsize=10)

    # Labels and title
    ax.set_xlabel('X (μm)', fontsize=11)
    ax.set_ylabel('Y (μm)', fontsize=11)
    ax.set_title(title, fontsize=13, fontweight='bold', pad=10)

    # Style
    ax.tick_params(labelsize=9)
    fig.patch.set_facecolor('#0a0a0a')
    ax.set_facecolor('#0a0a0a')
    ax.tick_params(colors='white')
    ax.xaxis.label.set_color('white')
    ax.yaxis.label.set_color('white')
    ax.title.set_color('white')
    cbar.ax.yaxis.set_tick_params(color='white')
    cbar.ax.yaxis.label.set_color('white')
    plt.setp(plt.getp(cbar.ax.axes, 'yticklabels'), color='white')

    for spine in ax.spines.values():
        spine.set_color('#333333')

    plt.tight_layout()
    plt.savefig(output_path, dpi=150, bbox_inches='tight',
                facecolor=fig.get_facecolor(), edgecolor='none')
    plt.close(fig)

    print(f"  [StressSim] Saved stress heatmap: {output_path}")
    return output_path
