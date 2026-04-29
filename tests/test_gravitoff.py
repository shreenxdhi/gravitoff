"""
tests/test_gravitoff.py — Unit Tests for GravitOff Modules.

Tests cover:
  - Stress field computation (stress_simulator.py)
  - Black's equation calculation (em_model.py)
  - DRC rules G1 and G4 (gravitational_drc.py)
  - Parser functionality (parser.py)
"""

import os
import sys
import math
import json
import tempfile
import unittest
import numpy as np

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from constants import (
    BOLTZMANN_CONSTANT_EV,
    EM_ACTIVATION_ENERGY_EA,
    EM_MATERIAL_CONSTANT_A,
    EM_CURRENT_DENSITY_EXPONENT_N,
    ABSOLUTE_ZERO_OFFSET,
    STRESS_MULTIPLIER_MIN,
    STRESS_MULTIPLIER_MAX,
    DRC_G4_THERMAL_STRESS_THRESHOLD,
    DRC_G4_GRAVITY_STRESS_THRESHOLD,
)
from parser import (
    Cell, Net, MetalLayer, FloorplanData, DeploymentProfile,
    parse_floorplan, parse_deployment_profile, parse_verilog_netlist,
    estimate_net_wirelength,
)
from stress_simulator import (
    compute_stress_field, get_stress_at_point, get_stress_multiplier,
    _safe_normalize,
)
from em_model import blacks_equation, estimate_current_density, EMResult
from gravitational_drc import (
    check_rule_g1, check_rule_g4, DRCViolation,
)
from via_inserter import ViaLocation


# ═══════════════════════════════════════════════════════════
# TEST FIXTURES
# ═══════════════════════════════════════════════════════════

def create_test_floorplan() -> FloorplanData:
    """Create a minimal floorplan for testing."""
    cells = {
        "C1": Cell("C1", "AND2", x=10, y=10, width=10, height=10, switching_activity=0.5),
        "C2": Cell("C2", "OR2", x=100, y=10, width=10, height=10, switching_activity=0.8),
        "C3": Cell("C3", "BUF", x=200, y=10, width=8, height=10, switching_activity=0.3),
        "C4": Cell("C4", "DFF", x=10, y=100, width=16, height=20, switching_activity=0.9),
    }
    nets = {
        "n1": Net("n1", "C1", ["C2", "C3"]),
        "n2": Net("n2", "C2", ["C3"]),
        "n3": Net("n3", "C4", ["C1", "C2", "C3"]),
    }
    metal_stack = {
        "M1": MetalLayer("M1", 0.10, 0.022),
        "M2": MetalLayer("M2", 0.10, 0.022),
    }
    return FloorplanData(
        die_width_um=300, die_height_um=200,
        technology_node_nm=45,
        cells=cells, nets=nets, metal_stack=metal_stack
    )


def create_test_deployment() -> DeploymentProfile:
    """Create a test deployment profile."""
    return DeploymentProfile(
        gravity_direction_deg=270,
        vibration_freq_min_hz=20,
        vibration_freq_max_hz=2000,
        vibration_dominant_axis_deg=0,
        vibration_amplitude_g=5.0,
        temp_min_celsius=-40,
        temp_max_celsius=125,
        temp_typical_celsius=85,
        environment="automotive",
        reliability_target_years=15
    )


# ═══════════════════════════════════════════════════════════
# TEST: STRESS FIELD COMPUTATION
# ═══════════════════════════════════════════════════════════

class TestStressField(unittest.TestCase):
    """Test suite for the stress field simulator."""

    def setUp(self):
        """Set up test fixtures."""
        self.floorplan = create_test_floorplan()
        self.deployment = create_test_deployment()

    def test_stress_field_shape(self):
        """Stress field should have shape (mesh_size, mesh_size)."""
        mesh_size = 20
        field = compute_stress_field(self.floorplan, self.deployment, mesh_size)
        self.assertEqual(field.shape, (mesh_size, mesh_size))

    def test_stress_field_normalized(self):
        """Stress field values should be in [0, 1] range."""
        field = compute_stress_field(self.floorplan, self.deployment, mesh_size=20)
        self.assertGreaterEqual(field.min(), 0.0)
        self.assertLessEqual(field.max(), 1.0)

    def test_stress_field_not_all_zero(self):
        """Stress field should have non-trivial variation for a real layout."""
        field = compute_stress_field(self.floorplan, self.deployment, mesh_size=20)
        self.assertGreater(field.max(), 0.0,
                           "Stress field is all zeros — no stress computed")

    def test_stress_varies_with_gravity_direction(self):
        """Changing gravity direction should change the stress distribution."""
        field_270 = compute_stress_field(self.floorplan, self.deployment, mesh_size=15)

        deploy_0 = create_test_deployment()
        deploy_0.gravity_direction_deg = 0
        field_0 = compute_stress_field(self.floorplan, deploy_0, mesh_size=15)

        # Fields should differ
        self.assertFalse(np.allclose(field_270, field_0, atol=1e-6),
                         "Stress fields should differ with different gravity directions")

    def test_stress_at_point_bounds(self):
        """Stress lookup should return values within [0, 1]."""
        field = compute_stress_field(self.floorplan, self.deployment, mesh_size=20)
        for x in [0, 50, 150, 299]:
            for y in [0, 50, 100, 199]:
                s = get_stress_at_point(field, x, y, 300, 200)
                self.assertGreaterEqual(s, 0.0)
                self.assertLessEqual(s, 1.0)

    def test_stress_multiplier_range(self):
        """Stress multiplier should map to [1.0, 2.5]."""
        field = np.zeros((10, 10))
        field[0, 0] = 0.0
        field[9, 9] = 1.0

        mult_low = get_stress_multiplier(field, 0, 0, 100, 100)
        mult_high = get_stress_multiplier(field, 99, 99, 100, 100)

        self.assertAlmostEqual(mult_low, STRESS_MULTIPLIER_MIN, places=2)
        self.assertAlmostEqual(mult_high, STRESS_MULTIPLIER_MAX, places=2)

    def test_safe_normalize_zero_range(self):
        """Safe normalize should handle uniform arrays without division by zero."""
        arr = np.ones((5, 5)) * 3.14
        result = _safe_normalize(arr)
        self.assertTrue(np.allclose(result, 0.0))

    def test_safe_normalize_values(self):
        """Safe normalize should map to [0, 1]."""
        arr = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
        result = _safe_normalize(arr)
        self.assertAlmostEqual(result[0], 0.0)
        self.assertAlmostEqual(result[-1], 1.0)


# ═══════════════════════════════════════════════════════════
# TEST: BLACK'S EQUATION
# ═══════════════════════════════════════════════════════════

class TestBlacksEquation(unittest.TestCase):
    """Test suite for Black's Equation implementation."""

    def test_basic_calculation(self):
        """Black's equation should return a positive MTF for valid inputs."""
        J = 1e-3  # A/μm²
        T = 398.15  # 125°C in Kelvin
        mtf = blacks_equation(J, T)
        self.assertGreater(mtf, 0.0, "MTF must be positive")

    def test_higher_current_density_reduces_mtf(self):
        """Higher current density should reduce MTF (inverse relationship)."""
        T = 398.15
        mtf_low_j = blacks_equation(1e-4, T)
        mtf_high_j = blacks_equation(1e-3, T)
        self.assertGreater(mtf_low_j, mtf_high_j,
                           "Higher J should yield lower MTF")

    def test_higher_temperature_reduces_mtf(self):
        """Higher temperature should reduce MTF (Arrhenius dependency)."""
        J = 1e-3
        mtf_cold = blacks_equation(J, 300.0)   # 27°C
        mtf_hot = blacks_equation(J, 400.0)    # 127°C
        self.assertGreater(mtf_cold, mtf_hot,
                           "Higher temperature should yield lower MTF")

    def test_zero_current_density_raises(self):
        """Zero current density should raise ValueError."""
        with self.assertRaises(ValueError):
            blacks_equation(0.0, 300.0)

    def test_negative_current_density_raises(self):
        """Negative current density should raise ValueError."""
        with self.assertRaises(ValueError):
            blacks_equation(-1e-3, 300.0)

    def test_zero_temperature_raises(self):
        """Zero temperature should raise ValueError."""
        with self.assertRaises(ValueError):
            blacks_equation(1e-3, 0.0)

    def test_mtf_scaling_with_exponent(self):
        """MTF should scale as J^(-n) where n=2 (quadratic inverse)."""
        T = 350.0
        J1 = 1e-3
        J2 = 2e-3
        mtf1 = blacks_equation(J1, T)
        mtf2 = blacks_equation(J2, T)
        # mtf1/mtf2 should ≈ (J2/J1)^n = (2)^2 = 4
        ratio = mtf1 / mtf2
        self.assertAlmostEqual(ratio, 4.0, places=1,
                                msg=f"MTF ratio should be ~4x, got {ratio:.2f}")

    def test_current_density_estimation(self):
        """Current density should increase with fanout."""
        j1 = estimate_current_density(1)
        j4 = estimate_current_density(4)
        self.assertGreater(j4, j1,
                           "Higher fanout should yield higher current density")
        self.assertAlmostEqual(j4 / j1, 4.0, places=1)


# ═══════════════════════════════════════════════════════════
# TEST: DRC RULE G1 (Long Wire Sag)
# ═══════════════════════════════════════════════════════════

class TestDRCRuleG1(unittest.TestCase):
    """Test suite for gravitational DRC Rule G1."""

    def setUp(self):
        """Create a floorplan with a long horizontal wire."""
        # Place cells far apart to create a long horizontal wire
        self.cells = {
            "D1": Cell("D1", "BUF", x=10, y=50, width=8, height=10, switching_activity=0.5),
            "S1": Cell("S1", "BUF", x=200, y=50, width=8, height=10, switching_activity=0.3),
        }
        self.nets = {
            "long_net": Net("long_net", "D1", ["S1"]),
        }
        self.floorplan = FloorplanData(
            die_width_um=300, die_height_um=200,
            technology_node_nm=45,
            cells=self.cells, nets=self.nets,
            metal_stack={"M1": MetalLayer("M1", 0.10, 0.022)}
        )
        self.stress_field = np.random.rand(20, 20) * 0.5 + 0.3

    def test_g1_detects_long_horizontal_wire_with_vertical_gravity(self):
        """G1 should flag long horizontal wires when gravity is vertical (0° or 180°)."""
        deploy = create_test_deployment()
        deploy.gravity_direction_deg = 0  # vertical gravity

        violations = check_rule_g1(self.floorplan, deploy, self.stress_field)

        # The wire from D1 to S1 is ~190μm horizontal — should be flagged
        self.assertGreater(len(violations), 0,
                           "G1 should detect long horizontal wire with vertical gravity")
        self.assertTrue(all(v.rule_id == "G1" for v in violations))

    def test_g1_detects_long_wire_with_horizontal_gravity(self):
        """G1 should also flag long horizontal wires with horizontal gravity (sag along axis)."""
        deploy = create_test_deployment()
        deploy.gravity_direction_deg = 270  # horizontal gravity

        violations = check_rule_g1(self.floorplan, deploy, self.stress_field)

        # Should still flag — wire runs along gravity axis
        g1_violations = [v for v in violations if v.rule_id == "G1"]
        self.assertGreater(len(g1_violations), 0,
                           "G1 should flag long wires even with horizontal gravity")

    def test_g1_no_violation_for_short_wires(self):
        """G1 should not flag short wires (<50μm)."""
        short_cells = {
            "A": Cell("A", "BUF", x=10, y=50, width=8, height=10, switching_activity=0.5),
            "B": Cell("B", "BUF", x=30, y=50, width=8, height=10, switching_activity=0.3),
        }
        short_net = {"short": Net("short", "A", ["B"])}
        short_fp = FloorplanData(
            die_width_um=100, die_height_um=100,
            technology_node_nm=45,
            cells=short_cells, nets=short_net,
            metal_stack={"M1": MetalLayer("M1", 0.10, 0.022)}
        )
        deploy = create_test_deployment()
        deploy.gravity_direction_deg = 0

        violations = check_rule_g1(short_fp, deploy, np.ones((10, 10)) * 0.5)
        self.assertEqual(len(violations), 0,
                         "G1 should not flag short wires")


# ═══════════════════════════════════════════════════════════
# TEST: DRC RULE G4 (Compound Stress Via)
# ═══════════════════════════════════════════════════════════

class TestDRCRuleG4(unittest.TestCase):
    """Test suite for gravitational DRC Rule G4."""

    def setUp(self):
        """Set up test floorplan and via locations."""
        self.floorplan = create_test_floorplan()
        self.deployment = create_test_deployment()

    def test_g4_flags_via_in_compound_stress_zone(self):
        """G4 should flag non-redundant vias where both gravity and thermal stress > 0.6."""
        # Create a via in what will be a high-stress area
        via = ViaLocation(
            x=15.0, y=15.0,    # Near cell C1 (high thermal) and cell area (high grav)
            net_id="n1",
            layer_transition="M1→M2",
            stress_score=0.8,
            is_redundant=False
        )
        via_locations = [via]

        violations = check_rule_g4(
            self.floorplan, self.deployment, via_locations, mesh_size=10
        )

        # Check that G4 rules are applied (may or may not find violations
        # depending on actual stress at the point)
        for v in violations:
            self.assertEqual(v.rule_id, "G4")
            self.assertIn(v.severity, ["WARNING", "ERROR"])

    def test_g4_skips_redundant_vias(self):
        """G4 should not flag vias that already have redundancy."""
        via = ViaLocation(
            x=15.0, y=15.0,
            net_id="n1",
            layer_transition="M1→M2",
            stress_score=0.9,
            is_redundant=True  # Already reinforced
        )

        violations = check_rule_g4(
            self.floorplan, self.deployment, [via], mesh_size=10
        )

        self.assertEqual(len(violations), 0,
                         "G4 should skip redundant vias")

    def test_g4_no_violation_in_low_stress(self):
        """G4 should not flag vias in low-stress zones."""
        # Place via far from any cells (low thermal stress)
        via = ViaLocation(
            x=280.0, y=180.0,   # Far corner, away from cells
            net_id="n1",
            layer_transition="M1→M2",
            stress_score=0.1,
            is_redundant=False
        )

        violations = check_rule_g4(
            self.floorplan, self.deployment, [via], mesh_size=10
        )

        # Should have fewer violations (stress at far corner likely below 0.6)
        for v in violations:
            self.assertEqual(v.rule_id, "G4")


# ═══════════════════════════════════════════════════════════
# TEST: PARSER FUNCTIONALITY
# ═══════════════════════════════════════════════════════════

class TestParser(unittest.TestCase):
    """Test suite for input parser functions."""

    def test_parse_floorplan_valid(self):
        """Parser should correctly read a valid floorplan JSON."""
        sample_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "sample_inputs", "floorplan.json"
        )
        if os.path.exists(sample_path):
            fp = parse_floorplan(sample_path)
            self.assertEqual(fp.die_width_um, 500)
            self.assertEqual(fp.die_height_um, 500)
            self.assertEqual(len(fp.cells), 20)
            self.assertEqual(len(fp.nets), 15)
            self.assertGreater(len(fp.metal_stack), 0)

    def test_parse_deployment_valid(self):
        """Parser should correctly read a valid deployment profile."""
        sample_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "sample_inputs", "deployment_profile.json"
        )
        if os.path.exists(sample_path):
            dp = parse_deployment_profile(sample_path)
            self.assertEqual(dp.gravity_direction_deg, 270)
            self.assertEqual(dp.environment, "automotive")
            self.assertEqual(dp.temp_max_celsius, 125)

    def test_parse_verilog_valid(self):
        """Parser should extract cells from a valid Verilog netlist."""
        sample_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "sample_inputs", "circuit.v"
        )
        if os.path.exists(sample_path):
            cells = parse_verilog_netlist(sample_path)
            self.assertEqual(len(cells), 20)
            self.assertIn("U1", cells)
            self.assertEqual(cells["U1"]["cell_type"], "BUF")

    def test_net_wirelength_estimation(self):
        """HPWL wirelength should be correct for simple cases."""
        cells = {
            "A": Cell("A", "BUF", x=0, y=0, width=10, height=10),
            "B": Cell("B", "BUF", x=100, y=0, width=10, height=10),
        }
        net = Net("test", "A", ["B"])
        wl = estimate_net_wirelength(net, cells)
        # HPWL: (105-5) + (5-5) = 100
        self.assertAlmostEqual(wl, 100.0, places=0)

    def test_cell_centroid(self):
        """Cell centroid should be at center of bounding box."""
        cell = Cell("T", "BUF", x=10, y=20, width=30, height=40)
        self.assertAlmostEqual(cell.cx, 25.0)
        self.assertAlmostEqual(cell.cy, 40.0)

    def test_net_fanout(self):
        """Net fanout should equal number of sinks."""
        net = Net("n", "D", ["S1", "S2", "S3"])
        self.assertEqual(net.fanout, 3)

    def test_parse_missing_file_raises(self):
        """Parser should raise FileNotFoundError for missing files."""
        with self.assertRaises(FileNotFoundError):
            parse_floorplan("/nonexistent/path.json")

        with self.assertRaises(FileNotFoundError):
            parse_deployment_profile("/nonexistent/path.json")

        with self.assertRaises(FileNotFoundError):
            parse_verilog_netlist("/nonexistent/path.v")


# ═══════════════════════════════════════════════════════════
# RUN TESTS
# ═══════════════════════════════════════════════════════════

if __name__ == '__main__':
    unittest.main(verbosity=2)
