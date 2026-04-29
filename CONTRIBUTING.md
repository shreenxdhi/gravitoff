# Contributing to GravitOff

Thanks for your interest in contributing! GravitOff is an open-source tool aimed at bridging the gap between electrical signoff and mechanical reliability in VLSI physical design.

## How to Contribute

### 🐛 Reporting Bugs

1. Check if the issue already exists in [Issues](../../issues)
2. Open a new issue with:
   - Python version and OS
   - Input files used (or a minimal reproduction)
   - Full error traceback
   - Expected vs actual behavior

### 💡 Feature Requests

We welcome ideas! Some areas where help is needed:

- **Input format support** — DEF/LEF, OpenDB, GDSII parsing
- **Advanced placement** — Simulated annealing, force-directed placement
- **3D stress modeling** — Extending the FEA to 3D with through-silicon vias (TSVs)
- **Technology PDK integration** — Real process design kit parameters
- **GUI/Dashboard** — Web-based interactive visualization
- **Validation** — Correlation with commercial FEA tools (ANSYS, COMSOL)

### 🔧 Pull Requests

1. Fork the repository
2. Create a feature branch: `git checkout -b feature/your-feature`
3. Follow the code style:
   - Every function must have a **docstring** (inputs, outputs, algorithm)
   - New constants go in `constants.py`
   - New modules follow the existing pattern (separate `.py` file)
4. Add unit tests for new functionality in `tests/`
5. Run all tests before submitting: `python3 -m pytest tests/ -v`
6. Submit a PR with a clear description of what changed and why

### 📐 Code Style

- **Docstrings**: Google-style, documenting Args, Returns, Algorithm
- **Constants**: All in `constants.py` — never hardcode physical values inline
- **Naming**: `snake_case` for functions/variables, `PascalCase` for classes
- **Modularity**: Each feature area = one Python module

### 🧪 Testing

```bash
# Run all tests
python3 -m pytest tests/ -v

# Run specific test class
python3 -m pytest tests/test_gravitoff.py::TestBlacksEquation -v

# Run end-to-end
python3 gravitoff.py \
    --netlist sample_inputs/circuit.v \
    --floorplan sample_inputs/floorplan.json \
    --deployment sample_inputs/deployment_profile.json \
    --output ./output/
```

## Project Structure

```
gravitoff/
├── gravitoff.py              ← Main entry point (orchestrator)
├── constants.py              ← All tunable constants
├── parser.py                 ← Input parsing
├── stress_simulator.py       ← 2D FEA-lite stress model
├── em_model.py               ← Black's Equation EM analysis
├── placement_engine.py       ← Anti-stress placement optimizer
├── via_inserter.py           ← Redundant via insertion
├── gravitational_drc.py      ← Novel DRC rules (G1–G4)
├── reporter.py               ← HTML report generation
├── sample_inputs/            ← Example input files
├── tests/                    ← Unit test suite
├── requirements.txt          ← Python dependencies
└── README.md                 ← Documentation
```

## Questions?

Open a [Discussion](../../discussions) or reach out via Issues. We're happy to help!
