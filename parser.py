"""
parser.py — Input Parser Module for GravitOff.

Parses three input sources:
  1. Simplified Verilog netlist (.v) — extracts cell instantiations and connectivity
  2. Floorplan definition (.json) — die dimensions, cell placements, nets, metal stack
  3. Deployment profile (.json) — gravitational vector, vibration, temperature, environment

Returns structured Python dictionaries/dataclasses for downstream processing.
"""

import json
import re
import os
import random
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Tuple


# ═══════════════════════════════════════════════════════════
# DATA CLASSES
# ═══════════════════════════════════════════════════════════

@dataclass
class Cell:
    """Represents a standard cell placement on the die."""
    cell_id: str
    cell_type: str
    x: float            # μm — lower-left x coordinate
    y: float            # μm — lower-left y coordinate
    width: float         # μm
    height: float        # μm
    switching_activity: float = 0.0  # normalized [0, 1]

    @property
    def cx(self) -> float:
        """Centroid x-coordinate."""
        return self.x + self.width / 2.0

    @property
    def cy(self) -> float:
        """Centroid y-coordinate."""
        return self.y + self.height / 2.0

    def area(self) -> float:
        """Cell area in μm²."""
        return self.width * self.height


@dataclass
class Net:
    """Represents a signal net connecting a driver cell to one or more sinks."""
    net_id: str
    driver_cell: str
    sink_cells: List[str]

    @property
    def fanout(self) -> int:
        """Number of sink pins on this net."""
        return len(self.sink_cells)

    @property
    def all_cells(self) -> List[str]:
        """All cells connected to this net (driver + sinks)."""
        return [self.driver_cell] + self.sink_cells


@dataclass
class MetalLayer:
    """Represents a metal routing layer in the BEOL stack."""
    name: str
    thickness_um: float
    resistivity_ohm_um: float
    min_width_um: float = 0.065
    min_spacing_um: float = 0.065


@dataclass
class DeploymentProfile:
    """Real-world deployment conditions for the chip."""
    gravity_direction_deg: float     # 0=top, 90=right, 180=bottom, 270=left
    vibration_freq_min_hz: float
    vibration_freq_max_hz: float
    vibration_dominant_axis_deg: float
    vibration_amplitude_g: float
    temp_min_celsius: float
    temp_max_celsius: float
    temp_typical_celsius: float
    environment: str                 # automotive, aerospace, satellite, consumer, industrial
    reliability_target_years: float


@dataclass
class FloorplanData:
    """Complete parsed floorplan data."""
    die_width_um: float
    die_height_um: float
    technology_node_nm: int
    cells: Dict[str, Cell]
    nets: Dict[str, Net]
    metal_stack: Dict[str, MetalLayer]


# ═══════════════════════════════════════════════════════════
# VERILOG NETLIST PARSER
# ═══════════════════════════════════════════════════════════

def parse_verilog_netlist(filepath: str) -> Dict[str, Dict]:
    """
    Parse a simplified gate-level Verilog netlist.

    Extracts cell instantiations of the form:
        CELL_TYPE  INSTANCE_NAME  (.PIN(net), ...);

    Args:
        filepath: Path to the .v file.

    Returns:
        Dictionary mapping instance name -> {
            'cell_type': str,
            'connections': {pin_name: net_name}
        }

    Algorithm:
        - Read the file, strip comments.
        - Use regex to match cell instantiation patterns.
        - Extract cell type, instance name, and pin-to-net mappings.
    """
    if not os.path.exists(filepath):
        raise FileNotFoundError(f"Verilog netlist not found: {filepath}")

    with open(filepath, 'r') as f:
        content = f.read()

    # Remove single-line comments
    content = re.sub(r'//.*$', '', content, flags=re.MULTILINE)
    # Remove multi-line comments
    content = re.sub(r'/\*.*?\*/', '', content, flags=re.DOTALL)

    # Pattern for cell instantiation: TYPE NAME (.PIN(NET), ...);
    cell_pattern = re.compile(
        r'(\w+)\s+(\w+)\s*\(\s*((?:\.\w+\s*\(\s*\w+\s*\)\s*,?\s*)+)\)\s*;',
        re.MULTILINE
    )
    # Pattern for individual pin connections: .PIN(NET)
    pin_pattern = re.compile(r'\.(\w+)\s*\(\s*(\w+)\s*\)')

    # Known gate types (exclude module/wire/input/output keywords)
    gate_types = {'AND2', 'OR2', 'INV', 'BUF', 'DFF', 'NAND2', 'NOR2',
                  'XOR2', 'MUX2', 'AOI21', 'OAI21'}

    cells = {}
    for match in cell_pattern.finditer(content):
        cell_type = match.group(1)
        instance_name = match.group(2)
        pins_str = match.group(3)

        # Only include known gate types
        if cell_type not in gate_types:
            continue

        connections = {}
        for pin_match in pin_pattern.finditer(pins_str):
            pin_name = pin_match.group(1)
            net_name = pin_match.group(2)
            connections[pin_name] = net_name

        cells[instance_name] = {
            'cell_type': cell_type,
            'connections': connections
        }

    if not cells:
        raise ValueError(f"No cell instantiations found in {filepath}")

    print(f"  [Parser] Parsed Verilog netlist: {len(cells)} cells extracted")
    return cells


# ═══════════════════════════════════════════════════════════
# FLOORPLAN PARSER
# ═══════════════════════════════════════════════════════════

def parse_floorplan(filepath: str) -> FloorplanData:
    """
    Parse the floorplan JSON file.

    Args:
        filepath: Path to the floorplan .json file.

    Returns:
        FloorplanData object with die dimensions, cells, nets, and metal stack.

    Algorithm:
        - Load JSON and validate required fields.
        - Construct Cell, Net, and MetalLayer objects.
        - Assign random switching activity to cells (if not provided).
    """
    if not os.path.exists(filepath):
        raise FileNotFoundError(f"Floorplan file not found: {filepath}")

    with open(filepath, 'r') as f:
        data = json.load(f)

    # Parse die dimensions
    die = data['die']
    die_width = die['width_um']
    die_height = die['height_um']
    tech_node = die.get('technology_node_nm', 45)

    # Parse cells
    cells = {}
    for c in data['cells']:
        cell = Cell(
            cell_id=c['cell_id'],
            cell_type=c['cell_type'],
            x=float(c['x']),
            y=float(c['y']),
            width=float(c['width']),
            height=float(c['height']),
            switching_activity=c.get('switching_activity', random.uniform(0.1, 0.9))
        )
        cells[cell.cell_id] = cell

    # Parse nets
    nets = {}
    for n in data['nets']:
        net = Net(
            net_id=n['net_id'],
            driver_cell=n['driver_cell'],
            sink_cells=list(n['sink_cells'])
        )
        nets[net.net_id] = net

    # Parse metal stack
    metal_stack = {}
    for layer_name, layer_data in data.get('metal_stack', {}).items():
        metal_stack[layer_name] = MetalLayer(
            name=layer_name,
            thickness_um=layer_data['thickness_um'],
            resistivity_ohm_um=layer_data['resistivity_ohm_um'],
            min_width_um=layer_data.get('min_width_um', 0.065),
            min_spacing_um=layer_data.get('min_spacing_um', 0.065)
        )

    print(f"  [Parser] Parsed floorplan: {die_width}×{die_height} μm die, "
          f"{len(cells)} cells, {len(nets)} nets, {len(metal_stack)} metal layers")

    return FloorplanData(
        die_width_um=die_width,
        die_height_um=die_height,
        technology_node_nm=tech_node,
        cells=cells,
        nets=nets,
        metal_stack=metal_stack
    )


# ═══════════════════════════════════════════════════════════
# DEPLOYMENT PROFILE PARSER
# ═══════════════════════════════════════════════════════════

def parse_deployment_profile(filepath: str) -> DeploymentProfile:
    """
    Parse the deployment profile JSON file.

    Args:
        filepath: Path to the deployment profile .json file.

    Returns:
        DeploymentProfile object with gravitational, vibration, thermal,
        and environment parameters.

    Algorithm:
        - Load JSON and extract nested fields.
        - Apply defaults for optional parameters.
    """
    if not os.path.exists(filepath):
        raise FileNotFoundError(f"Deployment profile not found: {filepath}")

    with open(filepath, 'r') as f:
        data = json.load(f)

    grav = data.get('gravitational_vector', {})
    vib = data.get('vibration', {})
    temp = data.get('temperature', {})

    profile = DeploymentProfile(
        gravity_direction_deg=float(grav.get('direction_degrees', 180)),
        vibration_freq_min_hz=float(vib.get('frequency_min_hz', 0)),
        vibration_freq_max_hz=float(vib.get('frequency_max_hz', 0)),
        vibration_dominant_axis_deg=float(vib.get('dominant_axis_degrees', 0)),
        vibration_amplitude_g=float(vib.get('amplitude_g', 1.0)),
        temp_min_celsius=float(temp.get('min_celsius', 0)),
        temp_max_celsius=float(temp.get('max_celsius', 85)),
        temp_typical_celsius=float(temp.get('typical_celsius', 25)),
        environment=data.get('environment', 'consumer'),
        reliability_target_years=float(data.get('reliability_target_years', 10))
    )

    print(f"  [Parser] Parsed deployment profile: {profile.environment} environment, "
          f"gravity={profile.gravity_direction_deg}°, "
          f"temp=[{profile.temp_min_celsius}, {profile.temp_max_celsius}]°C, "
          f"vibration=[{profile.vibration_freq_min_hz}, {profile.vibration_freq_max_hz}] Hz")

    return profile


# ═══════════════════════════════════════════════════════════
# UTILITY: Estimate net wire length
# ═══════════════════════════════════════════════════════════

def estimate_net_wirelength(net: Net, cells: Dict[str, Cell]) -> float:
    """
    Estimate total half-perimeter wirelength (HPWL) for a net.

    Args:
        net: Net object.
        cells: Dictionary of all cells keyed by cell_id.

    Returns:
        Estimated wirelength in μm using HPWL bounding box method.

    Algorithm:
        - Compute bounding box of all cell centroids on the net.
        - HPWL = (max_x - min_x) + (max_y - min_y).
    """
    xs = []
    ys = []
    for cid in net.all_cells:
        if cid in cells:
            xs.append(cells[cid].cx)
            ys.append(cells[cid].cy)

    if len(xs) < 2:
        return 0.0

    return (max(xs) - min(xs)) + (max(ys) - min(ys))


def estimate_net_segments(net: Net, cells: Dict[str, Cell]) -> List[Tuple[float, float, float, float]]:
    """
    Estimate rectilinear wire segments for a net (star topology from driver).

    Args:
        net: Net object.
        cells: Dictionary of all cells.

    Returns:
        List of (x1, y1, x2, y2) segments from driver centroid to each sink centroid
        using L-shaped rectilinear routing.

    Algorithm:
        - For each sink, create a two-segment L-route from driver centroid.
        - First segment goes horizontal, second goes vertical.
    """
    segments = []
    if net.driver_cell not in cells:
        return segments

    driver = cells[net.driver_cell]
    dx, dy = driver.cx, driver.cy

    for sink_id in net.sink_cells:
        if sink_id not in cells:
            continue
        sink = cells[sink_id]
        sx, sy = sink.cx, sink.cy

        # L-shaped route: horizontal then vertical
        segments.append((dx, dy, sx, dy))    # horizontal segment
        segments.append((sx, dy, sx, sy))    # vertical segment

    return segments
