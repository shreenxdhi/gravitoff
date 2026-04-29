"""
constants.py — Central repository for all GravitOff physical and algorithmic constants.

All hardcoded values used across the tool are defined here for easy tuning.
Organized into sections: Physical Constants, Material Properties,
Electromigration Parameters, Stress Model Parameters, DRC Thresholds,
and Optimizer Defaults.
"""

import math

# ═══════════════════════════════════════════════════════════
# PHYSICAL CONSTANTS
# ═══════════════════════════════════════════════════════════

BOLTZMANN_CONSTANT_EV = 8.617333262e-5       # eV/K — Boltzmann constant
GRAVITY_ACCELERATION = 9.80665               # m/s² — Standard gravity
ABSOLUTE_ZERO_OFFSET = 273.15                # °C to K offset

# ═══════════════════════════════════════════════════════════
# MATERIAL PROPERTIES (Copper interconnects)
# ═══════════════════════════════════════════════════════════

COPPER_DENSITY = 8960.0                      # kg/m³
COPPER_YOUNGS_MODULUS = 130e9                 # Pa — Young's modulus
COPPER_THERMAL_EXPANSION = 16.5e-6           # 1/K — CTE for copper
SILICON_THERMAL_EXPANSION = 2.6e-6           # 1/K — CTE for silicon
DIELECTRIC_THERMAL_EXPANSION = 30e-6         # 1/K — CTE for low-k dielectric
CTE_MISMATCH = COPPER_THERMAL_EXPANSION - SILICON_THERMAL_EXPANSION  # CTE mismatch

# ═══════════════════════════════════════════════════════════
# ELECTROMIGRATION PARAMETERS (Black's Equation)
# ═══════════════════════════════════════════════════════════

EM_MATERIAL_CONSTANT_A = 1e12               # A — material-dependent constant (copper)
EM_CURRENT_DENSITY_EXPONENT_N = 2           # n — standard exponent for copper
EM_ACTIVATION_ENERGY_EA = 0.9               # eV — activation energy for copper EM
EM_DEFAULT_WIRE_WIDTH_UM = 0.1              # μm — default wire width
EM_DEFAULT_CURRENT_PER_FANOUT_MA = 0.05     # mA — estimated current per fanout
EM_DEFAULT_THRESHOLD_YEARS = 10             # years — minimum acceptable MTF

# MTF conversion
SECONDS_PER_YEAR = 365.25 * 24 * 3600      # seconds in one year

# ═══════════════════════════════════════════════════════════
# STRESS MODEL PARAMETERS
# ═══════════════════════════════════════════════════════════

# Stress field mesh
DEFAULT_MESH_SIZE = 50                       # N×N mesh divisions

# Gravitational stress weights
GRAVITY_STRESS_WEIGHT = 0.35                 # weight of gravitational component
THERMAL_STRESS_WEIGHT = 0.40                 # weight of thermal component
VIBRATION_STRESS_WEIGHT = 0.25              # weight of vibration component

# Gravitational stress multiplier range for EM adjustment
STRESS_MULTIPLIER_MIN = 1.0                 # minimum stress multiplier on J
STRESS_MULTIPLIER_MAX = 2.5                 # maximum stress multiplier on J

# Thermal stress
REFERENCE_TEMPERATURE_C = 25.0              # °C — reference temperature
MAX_SWITCHING_ACTIVITY = 1.0                # normalized max switching activity
THERMAL_SCALING_FACTOR = 0.5                # scaling factor for thermal stress

# Vibration stress
VIBRATION_WIRE_LENGTH_REF_UM = 100.0        # μm — reference wire length for vibration
VIBRATION_RESONANCE_BANDWIDTH_HZ = 50.0     # Hz — bandwidth for resonance detection

# ═══════════════════════════════════════════════════════════
# DRC THRESHOLDS (Gravitational DRC Rules)
# ═══════════════════════════════════════════════════════════

# Rule G1 — Long Horizontal Wire on High-Stress Axis
DRC_G1_MAX_WIRE_LENGTH_UM = 50.0            # μm — max horizontal wire in stress zone
DRC_G1_GRAVITY_ANGLE_TOLERANCE_DEG = 30.0   # degrees — tolerance for perpendicular check

# Rule G2 — High-Fanout Driver in Stress Hotspot
DRC_G2_FANOUT_THRESHOLD = 6                 # minimum fanout to trigger G2
DRC_G2_STRESS_PERCENTILE = 90               # top X% stress cells

# Rule G3 — Unbuffered Long Net in Vibration Band
DRC_G3_NET_LENGTH_UM = 100.0                # μm — minimum net length for G3
DRC_G3_PARALLEL_ANGLE_TOLERANCE_DEG = 30.0  # degrees — parallel alignment tolerance

# Rule G4 — Thin Via Stack in Compound Stress Zone
DRC_G4_THERMAL_STRESS_THRESHOLD = 0.6       # normalized thermal stress threshold
DRC_G4_GRAVITY_STRESS_THRESHOLD = 0.6       # normalized gravitational stress threshold

# ═══════════════════════════════════════════════════════════
# OPTIMIZER DEFAULTS
# ═══════════════════════════════════════════════════════════

DEFAULT_ITERATIONS = 100                     # optimizer iteration count
DEFAULT_FANOUT_THRESHOLD = 4                 # fanout threshold for critical cells
HIGH_STRESS_PERCENTILE = 80                  # top X% mesh cells = high stress
LOW_STRESS_PERCENTILE = 30                   # bottom X% mesh cells = low stress
MIN_CELL_SPACING_UM = 2.0                   # μm — minimum inter-cell spacing

# ═══════════════════════════════════════════════════════════
# REDUNDANT VIA INSERTION
# ═══════════════════════════════════════════════════════════

VIA_STRESS_PERCENTILE = 70                  # vias above this percentile get redundancy
VIA_MTTF_IMPROVEMENT_FACTOR = 0.40          # 40% MTTF improvement per redundant via

# ═══════════════════════════════════════════════════════════
# METAL LAYER DEFAULTS
# ═══════════════════════════════════════════════════════════

DEFAULT_METAL_LAYERS = {
    "M1": {"thickness_um": 0.10, "resistivity_ohm_um": 0.022},
    "M2": {"thickness_um": 0.10, "resistivity_ohm_um": 0.022},
    "M3": {"thickness_um": 0.14, "resistivity_ohm_um": 0.022},
    "M4": {"thickness_um": 0.14, "resistivity_ohm_um": 0.022},
    "M5": {"thickness_um": 0.28, "resistivity_ohm_um": 0.022},
    "M6": {"thickness_um": 0.28, "resistivity_ohm_um": 0.022},
    "M7": {"thickness_um": 0.80, "resistivity_ohm_um": 0.022},
    "M8": {"thickness_um": 0.80, "resistivity_ohm_um": 0.022},
}

# ═══════════════════════════════════════════════════════════
# DEPLOYMENT ENVIRONMENT STRESS MODIFIERS
# ═══════════════════════════════════════════════════════════

ENVIRONMENT_STRESS_MULTIPLIER = {
    "consumer":   1.0,
    "industrial": 1.3,
    "automotive": 1.6,
    "aerospace":  1.8,
    "satellite":  2.0,
}
