# ⚡ GravitOff

### Gravitational & Mechanical Stress-Aware VLSI Layout Optimizer

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green?style=flat-square)](LICENSE)
[![Tests](https://img.shields.io/badge/tests-29%20passed-2a9d8f?style=flat-square)](#running-tests)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen?style=flat-square)](CONTRIBUTING.md)

> **A novel EDA tool that pre-compensates for gravitational vector stress, thermal-mechanical compound stress, and vibration-induced electromigration in VLSI layouts — making the chip behave as if gravity and mechanical stress do not exist.**

---

## 🔥 Sample Output

<p align="center">
  <img src="docs/images/stress_heatmap_before.png" width="48%" alt="Stress heatmap before optimization">
  <img src="docs/images/stress_heatmap_after.png" width="48%" alt="Stress heatmap after optimization">
</p>
<p align="center"><em>Composite stress field — Before vs After placement optimization (automotive ECU, 270° gravity)</em></p>

<p align="center">
  <img src="docs/images/mttf_comparison.png" width="80%" alt="MTTF comparison chart">
</p>
<p align="center"><em>Per-net Mean Time to Failure comparison for the 10 most critical nets</em></p>

---

## 📋 Table of Contents

- [Why GravitOff?](#-why-gravitoff)
- [Features](#-features)
- [Quick Start](#-quick-start)
- [Architecture](#-architecture)
- [Input File Formats](#-input-file-formats)
- [Output Files](#-output-files)
- [The Science](#-the-science-behind-each-module)
- [Configuration](#-configuration--tuning)
- [Running Tests](#-running-tests)
- [Contributing](#-contributing)
- [Roadmap](#-roadmap)

---

## 🤔 Why GravitOff?

Current EDA tools treat chips as if they exist in a **stress-free vacuum**. In reality, deployed chips face real mechanical forces:

| Environment | What happens |
|-------------|-------------|
| 🚗 **Automotive** | 125°C + sustained engine vibration + vertical PCB mounting |
| ✈️ **Aerospace** | Extreme thermal cycling + high-G maneuvers + altitude pressure |
| 🛰️ **Satellite** | Zero-G (no sag, but thermal stress dominates) + radiation |
| 🏭 **Industrial** | Motor vibration + dust + wide temperature swings |

These mechanical stresses **accelerate electromigration**, cause **wire sag/delamination**, and **reduce chip lifetime** — but no existing EDA tool accounts for them during physical design.

**GravitOff bridges the gap between electrical signoff and mechanical reliability signoff.**

---

## ✨ Features

| Module | What it does |
|--------|-------------|
| **Stress Field Simulator** | 2D FEA-lite model computing gravitational + thermal + vibration stress over an N×N mesh |
| **EM Lifetime Model** | Black's Equation with stress-adjusted current density — flags nets with MTF below threshold |
| **Placement Optimizer** | Greedy iterative engine that moves high-fanout cells out of stress hotspots |
| **Via Inserter** | Inserts redundant (double) vias at high-stress locations for ~40% MTTF improvement |
| **Gravitational DRC** | 4 novel design rules (G1–G4) catching sag, hotspot, vibration, and compound stress violations |
| **HTML Reporter** | Dark-themed report with heatmaps, EM tables, DRC violations, and MTTF charts |

---

## 🚀 Quick Start

### 1. Clone & Install

```bash
git clone https://github.com/YOUR_USERNAME/gravitoff.git
cd gravitoff
pip install -r requirements.txt
```

### 2. Run with sample inputs

```bash
python3 gravitoff.py \
    --netlist sample_inputs/circuit.v \
    --floorplan sample_inputs/floorplan.json \
    --deployment sample_inputs/deployment_profile.json \
    --output ./output/
```

### 3. View results

```bash
open output/gravitoff_report.html    # macOS
xdg-open output/gravitoff_report.html  # Linux
```

### Full CLI Options

```bash
python3 gravitoff.py \
    --netlist circuit.v \
    --floorplan floorplan.json \
    --deployment deployment_profile.json \
    --output ./output/ \
    --iterations 100 \          # Placement optimizer iterations
    --em_threshold_years 10 \   # EM violation threshold
    --fanout_threshold 4 \      # Critical cell fanout threshold
    --mesh_size 50 \            # Stress field resolution (N×N)
    --seed 42                   # Random seed for reproducibility
```

---

## 🏗️ Architecture

```
gravitoff.py (Orchestrator — 8-phase pipeline)
│
├── parser.py              → Verilog netlist + JSON floorplan/deployment parsing
├── stress_simulator.py    → 2D FEA-lite stress field (gravity + thermal + vibration)
├── em_model.py            → Black's Equation with stress-adjusted current density
├── placement_engine.py    → Greedy anti-stress cell placement optimizer
├── via_inserter.py        → Redundant via insertion at high-stress locations
├── gravitational_drc.py   → 4 novel gravitational design rule checks (G1–G4)
├── reporter.py            → HTML report + Matplotlib chart generation
└── constants.py           → All tunable physical & algorithmic constants
```

---

## 📁 Input File Formats

### 1. Verilog Netlist (`.v`)

Standard gate-level netlist with cell instantiations:

```verilog
module my_design (...);
    wire n1, n2, n3;
    AND2 U1 (.A(n1), .B(n2), .Y(n3));
    BUF  U2 (.A(n3), .Y(out));
endmodule
```

**Supported cell types:** `AND2`, `OR2`, `INV`, `BUF`, `DFF`, `NAND2`, `NOR2`, `XOR2`, `MUX2`, `AOI21`, `OAI21`

### 2. Floorplan Definition (`.json`)

```json
{
  "die": { "width_um": 500, "height_um": 500, "technology_node_nm": 45 },
  "cells": [
    { "cell_id": "U1", "cell_type": "AND2", "x": 10, "y": 20, "width": 10, "height": 12 }
  ],
  "nets": [
    { "net_id": "n1", "driver_cell": "U1", "sink_cells": ["U2", "U3"] }
  ],
  "metal_stack": {
    "M1": { "thickness_um": 0.10, "resistivity_ohm_um": 0.022, "min_width_um": 0.065, "min_spacing_um": 0.065 }
  }
}
```

### 3. Deployment Profile (`.json`)

```json
{
  "gravitational_vector": { "direction_degrees": 270 },
  "vibration": { "frequency_min_hz": 20, "frequency_max_hz": 2000, "dominant_axis_degrees": 0, "amplitude_g": 5.0 },
  "temperature": { "min_celsius": -40, "max_celsius": 125, "typical_celsius": 85 },
  "environment": "automotive",
  "reliability_target_years": 15
}
```

**Gravity direction:** `0°`=top, `90°`=right, `180°`=bottom, `270°`=left

**Environments:** `consumer`, `industrial`, `automotive`, `aerospace`, `satellite`

---

## 📤 Output Files

| File | Description |
|------|-------------|
| `gravitoff_report.html` | Full HTML analysis report with all visualizations |
| `optimized_floorplan.json` | Updated cell coordinates after optimization |
| `em_violations.csv` | Per-net electromigration analysis with MTF values |
| `gravitational_drc.csv` | DRC violations with rule ID, severity, and fix recommendations |
| `stress_heatmap_before.png` | Stress field visualization (original layout) |
| `stress_heatmap_after.png` | Stress field visualization (optimized layout) |
| `mttf_comparison.png` | Bar chart of per-net MTF before vs after |

---

## 🔬 The Science Behind Each Module

### Stress Field Simulator

Implements a **2D FEA-lite model** dividing the die into an N×N mesh. Three stress components:

- **Gravitational** (35% weight): Dot product of gravity vector with wire perpendicular direction. Longer wires perpendicular to gravity = maximum sag risk.
- **Thermal** (40% weight): Inverse-distance-weighted cell switching activities scaled by CTE mismatch between copper (16.5×10⁻⁶/K) and silicon (2.6×10⁻⁶/K).
- **Vibration** (25% weight): Wire length × Gaussian resonance factor (peaks when wire natural frequency ∝ 1/L² falls within deployment vibration band).

### Electromigration Model

**Black's Equation** for copper interconnects:

```
MTF = A × J⁻ⁿ × exp(Ea / kT)
```

| Parameter | Value | Meaning |
|-----------|-------|---------|
| A | 10¹² | Material constant (copper) |
| n | 2 | Current density exponent |
| Ea | 0.9 eV | Activation energy |
| k | 8.617×10⁻⁵ eV/K | Boltzmann constant |

Current density is **multiplied by a stress factor (1.0×–2.5×)** from the stress field — capturing how mechanical stress accelerates electromigration.

### Gravitational DRC Rules

| Rule | Name | Condition |
|------|------|-----------|
| **G1** | Long Wire Sag | Wire >50μm perpendicular to gravity vector |
| **G2** | Hotspot Driver | Cell with fanout >6 in top 10% stress zone |
| **G3** | Vibration Fatigue | Unbuffered net >100μm parallel to vibration axis |
| **G4** | Compound Via Stress | Single via where gravity AND thermal stress >0.6 |

---

## ⚙️ Configuration & Tuning

All physical constants live in [`constants.py`](constants.py) for easy tuning:

```python
# Stress component weights (must sum to 1.0)
GRAVITY_STRESS_WEIGHT = 0.35
THERMAL_STRESS_WEIGHT = 0.40
VIBRATION_STRESS_WEIGHT = 0.25

# Environment multipliers
ENVIRONMENT_STRESS_MULTIPLIER = {
    "consumer":   1.0,
    "automotive": 1.6,
    "aerospace":  1.8,
    "satellite":  2.0,
}

# DRC thresholds
DRC_G1_MAX_WIRE_LENGTH_UM = 50.0
DRC_G2_FANOUT_THRESHOLD = 6
DRC_G4_THERMAL_STRESS_THRESHOLD = 0.6
```

---

## 🧪 Running Tests

```bash
# All 29 tests
python3 -m pytest tests/ -v

# Specific test class
python3 -m pytest tests/test_gravitoff.py::TestBlacksEquation -v
python3 -m pytest tests/test_gravitoff.py::TestStressField -v
python3 -m pytest tests/test_gravitoff.py::TestDRCRuleG1 -v
python3 -m pytest tests/test_gravitoff.py::TestDRCRuleG4 -v
```

---

## 🤝 Contributing

Contributions are welcome! See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines.

**Areas where help is especially needed:**
- DEF/LEF industry-standard input support
- Simulated annealing placement algorithm
- 3D stress modeling with TSV support
- Correlation with commercial FEA tools
- Web-based interactive dashboard

---

## 🗺️ Roadmap

- [ ] 3D stress visualization (Matplotlib surface plots)
- [ ] DEF/LEF and OpenDB input format support
- [ ] Simulated annealing placement (replace greedy optimizer)
- [ ] Clock tree stress analysis
- [ ] Streamlit dashboard for interactive exploration
- [ ] Multi-die / chiplet stress analysis
- [ ] Correlation study with ANSYS/COMSOL FEA results
- [ ] Support for advanced nodes (FinFET stress models)

---

## 📄 License

[MIT License](LICENSE) — use freely, modify, distribute. Attribution appreciated.

---

<p align="center">
  <strong>Built for reliability engineers who know gravity doesn't stop at the package edge.</strong>
</p>
