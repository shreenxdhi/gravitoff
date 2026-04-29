"""
em_model.py — Electromigration Lifetime Model for GravitOff.

Implements Black's Equation to estimate Mean Time to Failure (MTF) for
each net segment, with gravitational stress adjustment.

Black's Equation:
    MTF = A * J^(-n) * exp(Ea / (k * T))

Where:
    A  = material constant (copper)
    J  = current density (A/μm²), estimated from fanout and wire width
    n  = current density exponent (2 for copper)
    Ea = activation energy (0.9 eV for copper)
    k  = Boltzmann constant (eV/K)
    T  = temperature in Kelvin

The current density J is multiplied by a gravitational stress factor
derived from the stress field at each wire location.
"""

import math
import csv
import numpy as np
from typing import Dict, List, Tuple
from dataclasses import dataclass

from constants import (
    EM_MATERIAL_CONSTANT_A,
    EM_CURRENT_DENSITY_EXPONENT_N,
    EM_ACTIVATION_ENERGY_EA,
    BOLTZMANN_CONSTANT_EV,
    ABSOLUTE_ZERO_OFFSET,
    EM_DEFAULT_WIRE_WIDTH_UM,
    EM_DEFAULT_CURRENT_PER_FANOUT_MA,
    EM_DEFAULT_THRESHOLD_YEARS,
    SECONDS_PER_YEAR,
)
from parser import FloorplanData, DeploymentProfile, Net, estimate_net_wirelength
from stress_simulator import get_stress_multiplier


# ═══════════════════════════════════════════════════════════
# DATA CLASSES
# ═══════════════════════════════════════════════════════════

@dataclass
class EMResult:
    """Electromigration analysis result for a single net."""
    net_id: str
    fanout: int
    wirelength_um: float
    current_density_A_per_um2: float
    stress_multiplier: float
    adjusted_current_density: float
    temperature_K: float
    mtf_seconds: float
    mtf_years: float
    is_violation: bool
    threshold_years: float


# ═══════════════════════════════════════════════════════════
# BLACK'S EQUATION IMPLEMENTATION
# ═══════════════════════════════════════════════════════════

def blacks_equation(
    J: float,
    T_kelvin: float,
    A: float = EM_MATERIAL_CONSTANT_A,
    n: float = EM_CURRENT_DENSITY_EXPONENT_N,
    Ea: float = EM_ACTIVATION_ENERGY_EA,
    k: float = BOLTZMANN_CONSTANT_EV
) -> float:
    """
    Compute Mean Time to Failure using Black's Equation.

    MTF = A * J^(-n) * exp(Ea / (k * T))

    Args:
        J: Current density in A/μm². Must be > 0.
        T_kelvin: Temperature in Kelvin. Must be > 0.
        A: Material constant (default: copper).
        n: Current density exponent (default: 2 for copper).
        Ea: Activation energy in eV (default: 0.9 for copper).
        k: Boltzmann constant in eV/K.

    Returns:
        MTF in seconds.

    Raises:
        ValueError: If J <= 0 or T_kelvin <= 0.
    """
    if J <= 0:
        raise ValueError(f"Current density J must be > 0, got {J}")
    if T_kelvin <= 0:
        raise ValueError(f"Temperature must be > 0 K, got {T_kelvin}")

    mtf = A * (J ** (-n)) * math.exp(Ea / (k * T_kelvin))
    return mtf


def estimate_current_density(
    fanout: int,
    wire_width_um: float = EM_DEFAULT_WIRE_WIDTH_UM,
    current_per_fanout_mA: float = EM_DEFAULT_CURRENT_PER_FANOUT_MA
) -> float:
    """
    Estimate current density for a net based on its fanout.

    J = (fanout * I_per_fanout) / (wire_width * wire_thickness)
    Simplified: J = (fanout * I_per_fanout) / wire_width²

    Args:
        fanout: Number of sink pins on the net.
        wire_width_um: Wire width in μm.
        current_per_fanout_mA: Estimated current per fanout in mA.

    Returns:
        Estimated current density in A/μm² (mA converted to A).
    """
    total_current_mA = max(1, fanout) * current_per_fanout_mA
    total_current_A = total_current_mA * 1e-3  # convert mA to A
    cross_section = wire_width_um * wire_width_um  # approximate square cross-section
    return total_current_A / cross_section


# ═══════════════════════════════════════════════════════════
# PER-NET EM ANALYSIS
# ═══════════════════════════════════════════════════════════

def analyze_net_em(
    net: Net,
    floorplan: FloorplanData,
    deployment: DeploymentProfile,
    stress_field: np.ndarray,
    threshold_years: float = EM_DEFAULT_THRESHOLD_YEARS
) -> EMResult:
    """
    Perform electromigration analysis for a single net.

    Args:
        net: Net object to analyze.
        floorplan: Floorplan data with cell positions.
        deployment: Deployment profile for temperature.
        stress_field: 2D stress field array.
        threshold_years: MTF threshold below which is a violation.

    Returns:
        EMResult with MTF calculation and violation flag.

    Algorithm:
        1. Estimate wirelength using HPWL.
        2. Compute base current density from fanout.
        3. Look up stress multiplier at the net's driver location.
        4. Compute adjusted J = J_base * stress_multiplier.
        5. Apply Black's equation at the worst-case temperature.
        6. Flag as violation if MTF < threshold.
    """
    cells = floorplan.cells
    wirelength = estimate_net_wirelength(net, cells)

    # Base current density
    J_base = estimate_current_density(net.fanout)

    # Stress multiplier at driver location
    driver = cells.get(net.driver_cell)
    if driver:
        stress_mult = get_stress_multiplier(
            stress_field,
            driver.cx, driver.cy,
            floorplan.die_width_um,
            floorplan.die_height_um
        )
    else:
        stress_mult = 1.0

    # Adjusted current density
    J_adjusted = J_base * stress_mult

    # Worst-case temperature (max operating)
    T_kelvin = deployment.temp_max_celsius + ABSOLUTE_ZERO_OFFSET

    # Black's equation
    mtf_seconds = blacks_equation(J_adjusted, T_kelvin)
    mtf_years = mtf_seconds / SECONDS_PER_YEAR

    is_violation = mtf_years < threshold_years

    return EMResult(
        net_id=net.net_id,
        fanout=net.fanout,
        wirelength_um=wirelength,
        current_density_A_per_um2=J_base,
        stress_multiplier=stress_mult,
        adjusted_current_density=J_adjusted,
        temperature_K=T_kelvin,
        mtf_seconds=mtf_seconds,
        mtf_years=mtf_years,
        is_violation=is_violation,
        threshold_years=threshold_years
    )


def run_em_analysis(
    floorplan: FloorplanData,
    deployment: DeploymentProfile,
    stress_field: np.ndarray,
    threshold_years: float = EM_DEFAULT_THRESHOLD_YEARS
) -> List[EMResult]:
    """
    Run electromigration analysis on all nets in the design.

    Args:
        floorplan: Parsed floorplan data.
        deployment: Deployment profile.
        stress_field: 2D stress field array.
        threshold_years: MTF threshold for violations.

    Returns:
        List of EMResult objects, one per net, sorted by MTF (ascending).
    """
    results = []
    for net in floorplan.nets.values():
        result = analyze_net_em(net, floorplan, deployment, stress_field, threshold_years)
        results.append(result)

    # Sort by MTF ascending (most critical first)
    results.sort(key=lambda r: r.mtf_years)

    violations = sum(1 for r in results if r.is_violation)
    print(f"  [EM Model] Analyzed {len(results)} nets: "
          f"{violations} EM violations (MTF < {threshold_years} years)")

    return results


# ═══════════════════════════════════════════════════════════
# EM VIOLATION REPORT (CSV)
# ═══════════════════════════════════════════════════════════

def write_em_report_csv(
    results: List[EMResult],
    output_path: str
) -> str:
    """
    Write EM violation report to a CSV file.

    Args:
        results: List of EMResult objects.
        output_path: Path for the CSV file.

    Returns:
        Path to the written CSV file.
    """
    with open(output_path, 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow([
            'Net ID', 'Fanout', 'Wirelength (μm)',
            'J_base (A/μm²)', 'Stress Multiplier', 'J_adjusted (A/μm²)',
            'Temperature (K)', 'MTF (seconds)', 'MTF (years)',
            'Violation', 'Threshold (years)'
        ])

        for r in results:
            writer.writerow([
                r.net_id, r.fanout, f'{r.wirelength_um:.2f}',
                f'{r.current_density_A_per_um2:.6e}', f'{r.stress_multiplier:.4f}',
                f'{r.adjusted_current_density:.6e}',
                f'{r.temperature_K:.2f}', f'{r.mtf_seconds:.2e}',
                f'{r.mtf_years:.4f}',
                'YES' if r.is_violation else 'NO',
                f'{r.threshold_years:.1f}'
            ])

    print(f"  [EM Model] Wrote EM report: {output_path}")
    return output_path
