"""
gravitational_drc.py — Gravitational Design Rule Check Engine for GravitOff.

Implements four novel "Gravitational DRC" rules that catch reliability hazards
caused by mechanical and environmental stress on VLSI interconnects:

  Rule G1: Long Horizontal Wire on High-Stress Axis (sag risk)
  Rule G2: High-Fanout Driver in Stress Hotspot (thermal + EM risk)
  Rule G3: Unbuffered Long Net in Vibration Band (fatigue risk)
  Rule G4: Thin Via Stack in Compound Stress Zone (delamination risk)

Each violation is classified as WARNING or ERROR based on severity.
"""

import math
import csv
import numpy as np
from typing import Dict, List
from dataclasses import dataclass

from constants import (
    DRC_G1_MAX_WIRE_LENGTH_UM,
    DRC_G1_GRAVITY_ANGLE_TOLERANCE_DEG,
    DRC_G2_FANOUT_THRESHOLD,
    DRC_G2_STRESS_PERCENTILE,
    DRC_G3_NET_LENGTH_UM,
    DRC_G3_PARALLEL_ANGLE_TOLERANCE_DEG,
    DRC_G4_THERMAL_STRESS_THRESHOLD,
    DRC_G4_GRAVITY_STRESS_THRESHOLD,
    DEFAULT_MESH_SIZE,
)
from parser import (
    FloorplanData, DeploymentProfile, Net,
    estimate_net_wirelength, estimate_net_segments
)
from stress_simulator import (
    get_stress_at_point,
    compute_gravity_field,
    compute_thermal_field,
)
from via_inserter import ViaLocation


# ═══════════════════════════════════════════════════════════
# DATA CLASSES
# ═══════════════════════════════════════════════════════════

@dataclass
class DRCViolation:
    """A single gravitational DRC violation."""
    rule_id: str          # G1, G2, G3, or G4
    rule_name: str
    location_x: float     # μm
    location_y: float     # μm
    severity: str         # "WARNING" or "ERROR"
    description: str
    recommended_fix: str
    net_id: str = ""
    cell_id: str = ""


# ═══════════════════════════════════════════════════════════
# DRC RULE IMPLEMENTATIONS
# ═══════════════════════════════════════════════════════════

def check_rule_g1(
    floorplan: FloorplanData,
    deployment: DeploymentProfile,
    stress_field: np.ndarray
) -> List[DRCViolation]:
    """
    Rule G1 — Long Horizontal Wire on High-Stress Axis.

    Flag any horizontal wire segment longer than 50μm located in a region
    where the gravitational stress vector is perpendicular to the wire
    (maximum sag risk).

    Args:
        floorplan: Floorplan data with cells and nets.
        deployment: Deployment profile with gravity direction.
        stress_field: 2D composite stress field.

    Returns:
        List of G1 violations.

    Algorithm:
        - For each net, compute wire segments.
        - For horizontal segments > 50μm, check if gravity is
          approximately vertical (perpendicular to horizontal wire).
        - Flag segments in high-stress regions as ERROR, others as WARNING.
    """
    violations = []
    gravity_angle = deployment.gravity_direction_deg % 360

    # Gravity is perpendicular to horizontal wires when it's near 0° or 180° (vertical)
    is_gravity_vertical = (
        abs(gravity_angle) < DRC_G1_GRAVITY_ANGLE_TOLERANCE_DEG or
        abs(gravity_angle - 180) < DRC_G1_GRAVITY_ANGLE_TOLERANCE_DEG or
        abs(gravity_angle - 360) < DRC_G1_GRAVITY_ANGLE_TOLERANCE_DEG
    )

    # Also check if gravity is perpendicular to vertical wires (90° or 270°)
    is_gravity_horizontal = (
        abs(gravity_angle - 90) < DRC_G1_GRAVITY_ANGLE_TOLERANCE_DEG or
        abs(gravity_angle - 270) < DRC_G1_GRAVITY_ANGLE_TOLERANCE_DEG
    )

    for net in floorplan.nets.values():
        segments = estimate_net_segments(net, floorplan.cells)

        for x1, y1, x2, y2 in segments:
            seg_len = math.sqrt((x2 - x1)**2 + (y2 - y1)**2)
            if seg_len < DRC_G1_MAX_WIRE_LENGTH_UM:
                continue

            # Determine if segment is horizontal or vertical
            is_horizontal = abs(y2 - y1) < 1e-6 and abs(x2 - x1) > 1e-6
            is_vertical = abs(x2 - x1) < 1e-6 and abs(y2 - y1) > 1e-6

            # Check perpendicularity
            is_perp = (is_horizontal and is_gravity_vertical) or \
                      (is_vertical and is_gravity_horizontal)

            if not is_perp:
                # Also flag horizontal wires even with horizontal gravity
                # since they still have sag risk along the gravity axis
                if is_horizontal and is_gravity_horizontal:
                    is_perp = True

            if not is_perp and seg_len < DRC_G1_MAX_WIRE_LENGTH_UM * 2:
                continue

            mid_x = (x1 + x2) / 2
            mid_y = (y1 + y2) / 2
            stress = get_stress_at_point(
                stress_field, mid_x, mid_y,
                floorplan.die_width_um, floorplan.die_height_um
            )

            severity = "ERROR" if stress > 0.7 else "WARNING"
            wire_dir = "horizontal" if is_horizontal else "vertical" if is_vertical else "diagonal"

            violations.append(DRCViolation(
                rule_id="G1",
                rule_name="Long Wire on High-Stress Axis",
                location_x=mid_x,
                location_y=mid_y,
                severity=severity,
                description=(
                    f"Long {wire_dir} wire segment ({seg_len:.1f}μm) on net {net.net_id} "
                    f"with gravity perpendicular — sag risk. Stress={stress:.3f}"
                ),
                recommended_fix=(
                    f"Break into shorter segments (<{DRC_G1_MAX_WIRE_LENGTH_UM}μm) "
                    f"or add support vias every {DRC_G1_MAX_WIRE_LENGTH_UM/2:.0f}μm"
                ),
                net_id=net.net_id
            ))

    return violations


def check_rule_g2(
    floorplan: FloorplanData,
    stress_field: np.ndarray
) -> List[DRCViolation]:
    """
    Rule G2 — High-Fanout Driver in Stress Hotspot.

    Flag any cell with fanout > 6 whose centroid falls within the
    top 10% stress mesh cells.

    Args:
        floorplan: Floorplan data.
        stress_field: 2D composite stress field.

    Returns:
        List of G2 violations.

    Algorithm:
        - Compute fanout for each cell.
        - Compute stress percentile threshold for top 10%.
        - Flag cells exceeding both fanout and stress thresholds.
    """
    violations = []

    # Compute per-cell fanout (as driver)
    fanout_map = {}
    for net in floorplan.nets.values():
        if net.driver_cell not in fanout_map:
            fanout_map[net.driver_cell] = 0
        fanout_map[net.driver_cell] += net.fanout

    # Stress threshold for top 10%
    stress_threshold = np.percentile(stress_field, DRC_G2_STRESS_PERCENTILE)

    for cell in floorplan.cells.values():
        fanout = fanout_map.get(cell.cell_id, 0)
        if fanout <= DRC_G2_FANOUT_THRESHOLD:
            continue

        stress = get_stress_at_point(
            stress_field, cell.cx, cell.cy,
            floorplan.die_width_um, floorplan.die_height_um
        )

        if stress < stress_threshold:
            continue

        severity = "ERROR" if stress > 0.85 else "WARNING"

        violations.append(DRCViolation(
            rule_id="G2",
            rule_name="High-Fanout Driver in Stress Hotspot",
            location_x=cell.cx,
            location_y=cell.cy,
            severity=severity,
            description=(
                f"Cell {cell.cell_id} ({cell.cell_type}) has fanout={fanout} "
                f"in top {100 - DRC_G2_STRESS_PERCENTILE}% stress zone. Stress={stress:.3f}"
            ),
            recommended_fix=(
                f"Move cell to lower-stress region or insert buffer tree "
                f"to reduce fanout below {DRC_G2_FANOUT_THRESHOLD}"
            ),
            cell_id=cell.cell_id
        ))

    return violations


def check_rule_g3(
    floorplan: FloorplanData,
    deployment: DeploymentProfile
) -> List[DRCViolation]:
    """
    Rule G3 — Unbuffered Long Net in Vibration Band.

    Flag any net longer than 100μm with no buffer insertion that runs
    parallel to the dominant vibration axis.

    Args:
        floorplan: Floorplan data.
        deployment: Deployment profile with vibration parameters.

    Returns:
        List of G3 violations.

    Algorithm:
        - For each net, compute total wirelength.
        - Check if the net direction is parallel to vibration axis.
        - Flag nets without buffers in the path.
    """
    violations = []
    vib_axis_deg = deployment.vibration_dominant_axis_deg

    # Buffer cell types
    buffer_types = {'BUF', 'CLKBUF', 'BUFX', 'TBUF'}

    for net in floorplan.nets.values():
        wirelength = estimate_net_wirelength(net, floorplan.cells)
        if wirelength < DRC_G3_NET_LENGTH_UM:
            continue

        # Check if any sink is a buffer (simple buffer detection)
        has_buffer = False
        for sink_id in net.sink_cells:
            cell = floorplan.cells.get(sink_id)
            if cell and cell.cell_type in buffer_types:
                has_buffer = True
                break

        if has_buffer:
            continue

        # Check if net runs parallel to vibration axis
        driver = floorplan.cells.get(net.driver_cell)
        if not driver:
            continue

        # Compute dominant direction of the net
        for sink_id in net.sink_cells:
            sink = floorplan.cells.get(sink_id)
            if not sink:
                continue

            dx = sink.cx - driver.cx
            dy = sink.cy - driver.cy
            if abs(dx) < 1e-6 and abs(dy) < 1e-6:
                continue

            net_angle = math.degrees(math.atan2(dy, dx)) % 360
            angle_diff = abs(net_angle - vib_axis_deg) % 180
            is_parallel = angle_diff < DRC_G3_PARALLEL_ANGLE_TOLERANCE_DEG or \
                          abs(angle_diff - 180) < DRC_G3_PARALLEL_ANGLE_TOLERANCE_DEG

            if not is_parallel:
                continue

            mid_x = (driver.cx + sink.cx) / 2
            mid_y = (driver.cy + sink.cy) / 2

            severity = "ERROR" if wirelength > DRC_G3_NET_LENGTH_UM * 2 else "WARNING"

            violations.append(DRCViolation(
                rule_id="G3",
                rule_name="Unbuffered Long Net in Vibration Band",
                location_x=mid_x,
                location_y=mid_y,
                severity=severity,
                description=(
                    f"Net {net.net_id} ({wirelength:.1f}μm) runs parallel to vibration axis "
                    f"({vib_axis_deg}°) without buffer insertion — fatigue risk"
                ),
                recommended_fix=(
                    f"Insert buffer at midpoint or reroute perpendicular to vibration axis"
                ),
                net_id=net.net_id
            ))
            break  # One violation per net

    return violations


def check_rule_g4(
    floorplan: FloorplanData,
    deployment: DeploymentProfile,
    via_locations: List[ViaLocation],
    mesh_size: int = DEFAULT_MESH_SIZE
) -> List[DRCViolation]:
    """
    Rule G4 — Thin Via Stack in Compound Stress Zone.

    Flag any single (non-redundant) via in a region where both thermal
    AND gravitational stress scores exceed 0.6.

    Args:
        floorplan: Floorplan data.
        deployment: Deployment profile.
        via_locations: List of via locations from via_inserter.
        mesh_size: Mesh resolution.

    Returns:
        List of G4 violations.

    Algorithm:
        - Compute decomposed gravitational and thermal stress fields.
        - For each non-redundant via, check if both stress components > 0.6.
        - Flag violations with severity based on combined stress magnitude.
    """
    violations = []

    if not via_locations:
        return violations

    # Compute individual stress components
    grav_field = compute_gravity_field(floorplan, deployment, mesh_size)
    thermal_field = compute_thermal_field(floorplan, deployment, mesh_size)

    for via in via_locations:
        if via.is_redundant:
            continue  # Skip already-reinforced vias

        # Look up decomposed stress components
        grav_stress = get_stress_at_point(
            grav_field, via.x, via.y,
            floorplan.die_width_um, floorplan.die_height_um
        )
        thermal_stress = get_stress_at_point(
            thermal_field, via.x, via.y,
            floorplan.die_width_um, floorplan.die_height_um
        )

        if (grav_stress >= DRC_G4_GRAVITY_STRESS_THRESHOLD and
                thermal_stress >= DRC_G4_THERMAL_STRESS_THRESHOLD):
            combined = (grav_stress + thermal_stress) / 2
            severity = "ERROR" if combined > 0.8 else "WARNING"

            violations.append(DRCViolation(
                rule_id="G4",
                rule_name="Thin Via in Compound Stress Zone",
                location_x=via.x,
                location_y=via.y,
                severity=severity,
                description=(
                    f"Single via on net {via.net_id} ({via.layer_transition}) at "
                    f"({via.x:.1f}, {via.y:.1f}) in compound stress zone: "
                    f"gravity={grav_stress:.3f}, thermal={thermal_stress:.3f}"
                ),
                recommended_fix=(
                    f"Insert redundant (double) via or use wider via stack"
                ),
                net_id=via.net_id
            ))

    return violations


# ═══════════════════════════════════════════════════════════
# FULL DRC RUN
# ═══════════════════════════════════════════════════════════

def run_gravitational_drc(
    floorplan: FloorplanData,
    deployment: DeploymentProfile,
    stress_field: np.ndarray,
    via_locations: List[ViaLocation],
    mesh_size: int = DEFAULT_MESH_SIZE
) -> List[DRCViolation]:
    """
    Run all four gravitational DRC rules and return combined results.

    Args:
        floorplan: Floorplan data (original or optimized).
        deployment: Deployment profile.
        stress_field: 2D composite stress field.
        via_locations: Via locations from the via inserter.
        mesh_size: Mesh resolution.

    Returns:
        Combined list of all DRC violations across all rules.
    """
    print("  [GravDRC] Running gravitational DRC checks...")

    g1 = check_rule_g1(floorplan, deployment, stress_field)
    g2 = check_rule_g2(floorplan, stress_field)
    g3 = check_rule_g3(floorplan, deployment)
    g4 = check_rule_g4(floorplan, deployment, via_locations, mesh_size)

    all_violations = g1 + g2 + g3 + g4

    # Summary
    errors = sum(1 for v in all_violations if v.severity == "ERROR")
    warnings = sum(1 for v in all_violations if v.severity == "WARNING")

    print(f"  [GravDRC] Results: {len(all_violations)} total violations "
          f"({errors} errors, {warnings} warnings)")
    print(f"    G1 (Long Wire Sag):      {len(g1)} violations")
    print(f"    G2 (High-Fanout Hotspot): {len(g2)} violations")
    print(f"    G3 (Unbuffered Vibration):{len(g3)} violations")
    print(f"    G4 (Thin Via Compound):   {len(g4)} violations")

    return all_violations


# ═══════════════════════════════════════════════════════════
# DRC REPORT (CSV)
# ═══════════════════════════════════════════════════════════

def write_drc_report_csv(
    violations: List[DRCViolation],
    output_path: str
) -> str:
    """
    Write gravitational DRC violations to a CSV file.

    Args:
        violations: List of DRC violations.
        output_path: Path for the CSV file.

    Returns:
        Path to the written CSV file.
    """
    with open(output_path, 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow([
            'Rule ID', 'Rule Name', 'Location X (μm)', 'Location Y (μm)',
            'Severity', 'Net ID', 'Cell ID', 'Description', 'Recommended Fix'
        ])

        for v in violations:
            writer.writerow([
                v.rule_id, v.rule_name,
                f'{v.location_x:.2f}', f'{v.location_y:.2f}',
                v.severity,
                v.net_id, v.cell_id,
                v.description, v.recommended_fix
            ])

    print(f"  [GravDRC] Wrote DRC report: {output_path}")
    return output_path
