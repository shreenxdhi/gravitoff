#!/usr/bin/env python3
"""
gravitoff.py — Main Orchestrator for GravitOff.

GravitOff: Gravitational & Mechanical Stress-Aware VLSI Layout Optimizer.

This is the entry point that orchestrates the full analysis pipeline:
  1. Parse inputs (netlist, floorplan, deployment profile)
  2. Compute initial stress field and heatmap
  3. Run electromigration analysis (before optimization)
  4. Optimize cell placement to reduce mechanical stress
  5. Recompute stress field and EM analysis (after optimization)
  6. Insert redundant vias in high-stress regions
  7. Run gravitational DRC checks
  8. Generate all output files and HTML report

Usage:
    python gravitoff.py \\
        --netlist circuit.v \\
        --floorplan floorplan.json \\
        --deployment deployment_profile.json \\
        --output ./output/ \\
        --iterations 100 \\
        --em_threshold_years 10 \\
        --fanout_threshold 4
"""

import argparse
import os
import sys
import time
import random
import numpy as np

from constants import DEFAULT_ITERATIONS, EM_DEFAULT_THRESHOLD_YEARS, DEFAULT_FANOUT_THRESHOLD, DEFAULT_MESH_SIZE
from parser import parse_verilog_netlist, parse_floorplan, parse_deployment_profile
from stress_simulator import compute_stress_field, visualize_stress_heatmap
from em_model import run_em_analysis, write_em_report_csv
from placement_engine import optimize_placement, export_optimized_floorplan
from via_inserter import insert_redundant_vias
from gravitational_drc import run_gravitational_drc, write_drc_report_csv
from reporter import generate_mttf_chart, generate_html_report


# ═══════════════════════════════════════════════════════════
# BANNER
# ═══════════════════════════════════════════════════════════

BANNER = r"""
╔══════════════════════════════════════════════════════════════════╗
║                                                                  ║
║    ██████╗ ██████╗  █████╗ ██╗   ██╗██╗████████╗ ██████╗ ███████╗███████╗  ║
║   ██╔════╝ ██╔══██╗██╔══██╗██║   ██║██║╚══██╔══╝██╔═══██╗██╔════╝██╔════╝  ║
║   ██║  ███╗██████╔╝███████║██║   ██║██║   ██║   ██║   ██║█████╗  █████╗    ║
║   ██║   ██║██╔══██╗██╔══██║╚██╗ ██╔╝██║   ██║   ██║   ██║██╔══╝  ██╔══╝    ║
║   ╚██████╔╝██║  ██║██║  ██║ ╚████╔╝ ██║   ██║   ╚██████╔╝██║     ██║       ║
║    ╚═════╝ ╚═╝  ╚═╝╚═╝  ╚═╝  ╚═══╝  ╚═╝   ╚═╝    ╚═════╝ ╚═╝     ╚═╝       ║
║                                                                  ║
║   Gravitational & Mechanical Stress-Aware VLSI Layout Optimizer  ║
║   Version 1.0                                                    ║
╚══════════════════════════════════════════════════════════════════╝
"""


def parse_arguments():
    """
    Parse command-line arguments.

    Returns:
        Namespace with parsed arguments.
    """
    parser = argparse.ArgumentParser(
        description="GravitOff — Gravitational & Mechanical Stress-Aware VLSI Layout Optimizer",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Example:
    python gravitoff.py \\
        --netlist sample_inputs/circuit.v \\
        --floorplan sample_inputs/floorplan.json \\
        --deployment sample_inputs/deployment_profile.json \\
        --output ./output/ \\
        --iterations 100 \\
        --em_threshold_years 10 \\
        --fanout_threshold 4
        """
    )

    parser.add_argument('--netlist', required=True,
                        help='Path to Verilog netlist file (.v)')
    parser.add_argument('--floorplan', required=True,
                        help='Path to floorplan definition file (.json)')
    parser.add_argument('--deployment', required=True,
                        help='Path to deployment profile file (.json)')
    parser.add_argument('--output', required=True,
                        help='Output directory for results')
    parser.add_argument('--iterations', type=int, default=DEFAULT_ITERATIONS,
                        help=f'Placement optimizer iterations (default: {DEFAULT_ITERATIONS})')
    parser.add_argument('--em_threshold_years', type=float,
                        default=EM_DEFAULT_THRESHOLD_YEARS,
                        help=f'EM violation threshold in years (default: {EM_DEFAULT_THRESHOLD_YEARS})')
    parser.add_argument('--fanout_threshold', type=int,
                        default=DEFAULT_FANOUT_THRESHOLD,
                        help=f'Fanout threshold for critical cells (default: {DEFAULT_FANOUT_THRESHOLD})')
    parser.add_argument('--mesh_size', type=int, default=DEFAULT_MESH_SIZE,
                        help=f'Stress field mesh resolution (default: {DEFAULT_MESH_SIZE})')
    parser.add_argument('--seed', type=int, default=42,
                        help='Random seed for reproducibility (default: 42)')

    return parser.parse_args()


def main():
    """
    Main orchestration pipeline for GravitOff.

    Executes the full analysis in sequence:
    1. Input parsing
    2. Initial stress field computation
    3. Pre-optimization EM analysis
    4. Placement optimization
    5. Post-optimization stress and EM analysis
    6. Redundant via insertion
    7. Gravitational DRC
    8. Report generation
    """
    args = parse_arguments()

    # Set random seed for reproducibility
    random.seed(args.seed)
    np.random.seed(args.seed)

    print(BANNER)
    start_time = time.time()

    # Create output directory
    os.makedirs(args.output, exist_ok=True)

    # ─────────────────────────────────────────────────────
    # PHASE 1: INPUT PARSING
    # ─────────────────────────────────────────────────────
    print("\n" + "═" * 60)
    print("  PHASE 1: INPUT PARSING")
    print("═" * 60)

    netlist_data = parse_verilog_netlist(args.netlist)
    floorplan = parse_floorplan(args.floorplan)
    deployment = parse_deployment_profile(args.deployment)

    # ─────────────────────────────────────────────────────
    # PHASE 2: INITIAL STRESS FIELD
    # ─────────────────────────────────────────────────────
    print("\n" + "═" * 60)
    print("  PHASE 2: STRESS FIELD SIMULATION (BEFORE)")
    print("═" * 60)

    stress_before = compute_stress_field(floorplan, deployment, args.mesh_size)

    heatmap_before_path = os.path.join(args.output, "stress_heatmap_before.png")
    visualize_stress_heatmap(
        stress_before, floorplan, heatmap_before_path,
        title="Stress Heatmap — Before Optimization"
    )

    # ─────────────────────────────────────────────────────
    # PHASE 3: EM ANALYSIS (BEFORE)
    # ─────────────────────────────────────────────────────
    print("\n" + "═" * 60)
    print("  PHASE 3: ELECTROMIGRATION ANALYSIS (BEFORE)")
    print("═" * 60)

    em_results_before = run_em_analysis(
        floorplan, deployment, stress_before, args.em_threshold_years
    )

    # ─────────────────────────────────────────────────────
    # PHASE 4: PLACEMENT OPTIMIZATION
    # ─────────────────────────────────────────────────────
    print("\n" + "═" * 60)
    print("  PHASE 4: ANTI-STRESS PLACEMENT OPTIMIZATION")
    print("═" * 60)

    optimized_floorplan, placement_result = optimize_placement(
        floorplan, deployment, stress_before,
        iterations=args.iterations,
        fanout_threshold=args.fanout_threshold,
        mesh_size=args.mesh_size
    )

    # Export optimized floorplan
    opt_floorplan_path = os.path.join(args.output, "optimized_floorplan.json")
    export_optimized_floorplan(optimized_floorplan, opt_floorplan_path)

    # ─────────────────────────────────────────────────────
    # PHASE 5: POST-OPTIMIZATION ANALYSIS
    # ─────────────────────────────────────────────────────
    print("\n" + "═" * 60)
    print("  PHASE 5: STRESS FIELD & EM ANALYSIS (AFTER)")
    print("═" * 60)

    stress_after = compute_stress_field(optimized_floorplan, deployment, args.mesh_size)

    heatmap_after_path = os.path.join(args.output, "stress_heatmap_after.png")
    visualize_stress_heatmap(
        stress_after, optimized_floorplan, heatmap_after_path,
        title="Stress Heatmap — After Optimization"
    )

    em_results_after = run_em_analysis(
        optimized_floorplan, deployment, stress_after, args.em_threshold_years
    )

    em_csv_path = os.path.join(args.output, "em_violations.csv")
    write_em_report_csv(em_results_after, em_csv_path)

    # ─────────────────────────────────────────────────────
    # PHASE 6: REDUNDANT VIA INSERTION
    # ─────────────────────────────────────────────────────
    print("\n" + "═" * 60)
    print("  PHASE 6: REDUNDANT VIA INSERTION")
    print("═" * 60)

    via_result = insert_redundant_vias(
        optimized_floorplan, deployment, stress_after, args.mesh_size
    )

    # ─────────────────────────────────────────────────────
    # PHASE 7: GRAVITATIONAL DRC
    # ─────────────────────────────────────────────────────
    print("\n" + "═" * 60)
    print("  PHASE 7: GRAVITATIONAL DRC CHECK")
    print("═" * 60)

    drc_violations = run_gravitational_drc(
        optimized_floorplan, deployment, stress_after,
        via_result.via_locations, args.mesh_size
    )

    drc_csv_path = os.path.join(args.output, "gravitational_drc.csv")
    write_drc_report_csv(drc_violations, drc_csv_path)

    # ─────────────────────────────────────────────────────
    # PHASE 8: REPORT GENERATION
    # ─────────────────────────────────────────────────────
    print("\n" + "═" * 60)
    print("  PHASE 8: REPORT GENERATION")
    print("═" * 60)

    mttf_chart_path = os.path.join(args.output, "mttf_comparison.png")
    generate_mttf_chart(em_results_before, em_results_after, mttf_chart_path)

    report_path = os.path.join(args.output, "gravitoff_report.html")
    generate_html_report(
        floorplan_before=floorplan,
        floorplan_after=optimized_floorplan,
        deployment=deployment,
        em_before=em_results_before,
        em_after=em_results_after,
        placement_result=placement_result,
        via_result=via_result,
        drc_violations=drc_violations,
        heatmap_before_path=heatmap_before_path,
        heatmap_after_path=heatmap_after_path,
        mttf_chart_path=mttf_chart_path,
        output_path=report_path
    )

    # ─────────────────────────────────────────────────────
    # FINAL SUMMARY
    # ─────────────────────────────────────────────────────
    elapsed = time.time() - start_time

    print("\n" + "═" * 60)
    print("  GravitOff ANALYSIS COMPLETE")
    print("═" * 60)
    print(f"\n  ⏱  Total runtime: {elapsed:.2f} seconds")
    print(f"\n  📂 Output files generated in: {os.path.abspath(args.output)}")
    print(f"     ├── gravitoff_report.html")
    print(f"     ├── optimized_floorplan.json")
    print(f"     ├── em_violations.csv")
    print(f"     ├── gravitational_drc.csv")
    print(f"     ├── stress_heatmap_before.png")
    print(f"     ├── stress_heatmap_after.png")
    print(f"     └── mttf_comparison.png")
    print(f"\n  📊 Key Results:")
    print(f"     • Cells moved:          {placement_result.cells_moved}")
    print(f"     • Stress reduction:      {placement_result.stress_reduction_pct:.1f}%")
    print(f"     • EM violations before:  {sum(1 for r in em_results_before if r.is_violation)}")
    print(f"     • EM violations after:   {sum(1 for r in em_results_after if r.is_violation)}")
    print(f"     • Redundant vias added:  {via_result.redundant_vias_inserted}")
    print(f"     • MTTF improvement:      {via_result.estimated_mttf_improvement_pct:.1f}%")
    print(f"     • DRC violations:        {len(drc_violations)} "
          f"({sum(1 for v in drc_violations if v.severity == 'ERROR')} errors, "
          f"{sum(1 for v in drc_violations if v.severity == 'WARNING')} warnings)")
    print()


if __name__ == '__main__':
    main()
