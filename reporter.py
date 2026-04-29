"""
reporter.py — HTML Report Generator for GravitOff.

Generates a comprehensive HTML report ("gravitoff_report.html") containing:
  - Executive Summary
  - Stress Heatmap comparison (before/after)
  - EM Violation Table (before/after)
  - Placement Optimization Summary
  - Redundant Via Insertion Summary
  - Gravitational DRC Violation Table
  - MTTF Improvement Bar Chart

Also generates the MTTF comparison chart as a separate PNG.
"""

import os
import math
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from typing import List, Dict, Optional
from datetime import datetime

from parser import FloorplanData, DeploymentProfile
from em_model import EMResult
from placement_engine import PlacementResult
from via_inserter import ViaInsertionResult
from gravitational_drc import DRCViolation


# ═══════════════════════════════════════════════════════════
# MTTF COMPARISON CHART
# ═══════════════════════════════════════════════════════════

def generate_mttf_chart(
    em_before: List[EMResult],
    em_after: List[EMResult],
    output_path: str,
    top_n: int = 10
) -> str:
    """
    Generate a bar chart comparing per-net MTF before vs after optimization.

    Args:
        em_before: EM results before optimization.
        em_after: EM results after optimization.
        output_path: Path to save the PNG chart.
        top_n: Number of most critical nets to show.

    Returns:
        Path to the saved chart image.

    Algorithm:
        - Select top N most critical nets (lowest MTF before optimization).
        - Create grouped bar chart with before/after comparison.
        - Add threshold line and annotations.
    """
    # Get top N critical nets from before results
    before_sorted = sorted(em_before, key=lambda r: r.mtf_years)[:top_n]
    net_ids = [r.net_id for r in before_sorted]

    # Build after lookup
    after_lookup = {r.net_id: r.mtf_years for r in em_after}

    before_mtf = [r.mtf_years for r in before_sorted]
    after_mtf = [after_lookup.get(nid, 0) for nid in net_ids]

    # Create chart
    fig, ax = plt.subplots(figsize=(12, 6))
    x = np.arange(len(net_ids))
    bar_width = 0.35

    bars_before = ax.bar(x - bar_width/2, before_mtf, bar_width,
                          label='Before Optimization', color='#e63946',
                          edgecolor='#1a1a2e', linewidth=0.5, alpha=0.9)
    bars_after = ax.bar(x + bar_width/2, after_mtf, bar_width,
                         label='After Optimization', color='#2a9d8f',
                         edgecolor='#1a1a2e', linewidth=0.5, alpha=0.9)

    # Threshold line
    if before_sorted:
        threshold = before_sorted[0].threshold_years
        ax.axhline(y=threshold, color='#f4845f', linestyle='--',
                    linewidth=2, label=f'Threshold ({threshold} years)', alpha=0.8)

    # Styling
    fig.patch.set_facecolor('#0a0a0a')
    ax.set_facecolor('#111122')
    ax.set_xlabel('Net ID', fontsize=11, color='white')
    ax.set_ylabel('Mean Time to Failure (years)', fontsize=11, color='white')
    ax.set_title('MTTF Comparison — Top Critical Nets', fontsize=14,
                  fontweight='bold', color='white', pad=15)
    ax.set_xticks(x)
    ax.set_xticklabels(net_ids, fontsize=9, rotation=45, ha='right')
    ax.tick_params(colors='white')
    ax.legend(facecolor='#1a1a2e', edgecolor='#333', labelcolor='white', fontsize=9)

    for spine in ax.spines.values():
        spine.set_color('#333333')

    # Value labels on bars
    for bar in bars_before:
        height = bar.get_height()
        if height < 1000:
            ax.text(bar.get_x() + bar.get_width()/2., height,
                    f'{height:.1f}', ha='center', va='bottom',
                    fontsize=7, color='#e63946', fontweight='bold')

    for bar in bars_after:
        height = bar.get_height()
        if height < 1000:
            ax.text(bar.get_x() + bar.get_width()/2., height,
                    f'{height:.1f}', ha='center', va='bottom',
                    fontsize=7, color='#2a9d8f', fontweight='bold')

    plt.tight_layout()
    plt.savefig(output_path, dpi=150, bbox_inches='tight',
                facecolor=fig.get_facecolor(), edgecolor='none')
    plt.close(fig)

    print(f"  [Reporter] Saved MTTF chart: {output_path}")
    return output_path


# ═══════════════════════════════════════════════════════════
# HTML REPORT GENERATION
# ═══════════════════════════════════════════════════════════

def generate_html_report(
    floorplan_before: FloorplanData,
    floorplan_after: FloorplanData,
    deployment: DeploymentProfile,
    em_before: List[EMResult],
    em_after: List[EMResult],
    placement_result: PlacementResult,
    via_result: ViaInsertionResult,
    drc_violations: List[DRCViolation],
    heatmap_before_path: str,
    heatmap_after_path: str,
    mttf_chart_path: str,
    output_path: str
) -> str:
    """
    Generate the full GravitOff HTML report.

    Args:
        floorplan_before: Original floorplan data.
        floorplan_after: Optimized floorplan data.
        deployment: Deployment profile.
        em_before: EM results before optimization.
        em_after: EM results after optimization.
        placement_result: Placement optimization results.
        via_result: Via insertion results.
        drc_violations: Gravitational DRC violations.
        heatmap_before_path: Path to before heatmap image.
        heatmap_after_path: Path to after heatmap image.
        mttf_chart_path: Path to MTTF comparison chart.
        output_path: Path for the output HTML file.

    Returns:
        Path to the generated HTML report.
    """
    # Use relative paths for images
    output_dir = os.path.dirname(output_path)
    heatmap_before_rel = os.path.relpath(heatmap_before_path, output_dir)
    heatmap_after_rel = os.path.relpath(heatmap_after_path, output_dir)
    mttf_chart_rel = os.path.relpath(mttf_chart_path, output_dir)

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    em_violations_before = sum(1 for r in em_before if r.is_violation)
    em_violations_after = sum(1 for r in em_after if r.is_violation)
    drc_errors = sum(1 for v in drc_violations if v.severity == "ERROR")
    drc_warnings = sum(1 for v in drc_violations if v.severity == "WARNING")

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>GravitOff Report — Gravitational Stress-Aware Layout Analysis</title>
    <style>
        :root {{
            --bg-primary: #0a0a0f;
            --bg-secondary: #111122;
            --bg-card: #1a1a2e;
            --text-primary: #e0e0e0;
            --text-secondary: #8888aa;
            --accent-cyan: #2a9d8f;
            --accent-red: #e63946;
            --accent-orange: #f4845f;
            --accent-yellow: #e9c46a;
            --accent-blue: #1b4965;
            --border-color: #2a2a4a;
        }}

        * {{ margin: 0; padding: 0; box-sizing: border-box; }}

        body {{
            font-family: 'Segoe UI', 'Inter', -apple-system, sans-serif;
            background: var(--bg-primary);
            color: var(--text-primary);
            line-height: 1.6;
            padding: 2rem;
        }}

        .container {{ max-width: 1200px; margin: 0 auto; }}

        .header {{
            text-align: center;
            padding: 2rem;
            margin-bottom: 2rem;
            background: linear-gradient(135deg, var(--bg-secondary), var(--bg-card));
            border: 1px solid var(--border-color);
            border-radius: 12px;
        }}

        .header h1 {{
            font-size: 2.2rem;
            background: linear-gradient(135deg, var(--accent-cyan), var(--accent-yellow));
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            margin-bottom: 0.5rem;
        }}

        .header .subtitle {{
            color: var(--text-secondary);
            font-size: 1rem;
        }}

        .header .timestamp {{
            color: var(--text-secondary);
            font-size: 0.85rem;
            margin-top: 0.5rem;
        }}

        .section {{
            background: var(--bg-card);
            border: 1px solid var(--border-color);
            border-radius: 10px;
            padding: 1.5rem;
            margin-bottom: 1.5rem;
        }}

        .section h2 {{
            font-size: 1.4rem;
            color: var(--accent-cyan);
            border-bottom: 2px solid var(--border-color);
            padding-bottom: 0.5rem;
            margin-bottom: 1rem;
        }}

        .summary-grid {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 1rem;
            margin-top: 1rem;
        }}

        .stat-card {{
            background: var(--bg-secondary);
            border: 1px solid var(--border-color);
            border-radius: 8px;
            padding: 1rem;
            text-align: center;
        }}

        .stat-card .value {{
            font-size: 1.8rem;
            font-weight: bold;
            color: var(--accent-cyan);
        }}

        .stat-card .label {{
            font-size: 0.85rem;
            color: var(--text-secondary);
            margin-top: 0.25rem;
        }}

        .stat-card.danger .value {{ color: var(--accent-red); }}
        .stat-card.warning .value {{ color: var(--accent-orange); }}
        .stat-card.success .value {{ color: var(--accent-cyan); }}

        .heatmap-grid {{
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 1rem;
        }}

        .heatmap-grid img {{
            width: 100%;
            border-radius: 8px;
            border: 1px solid var(--border-color);
        }}

        .heatmap-grid .caption {{
            text-align: center;
            color: var(--text-secondary);
            font-size: 0.9rem;
            margin-top: 0.5rem;
        }}

        table {{
            width: 100%;
            border-collapse: collapse;
            font-size: 0.85rem;
            margin-top: 0.5rem;
        }}

        th, td {{
            padding: 0.6rem 0.8rem;
            text-align: left;
            border-bottom: 1px solid var(--border-color);
        }}

        th {{
            background: var(--bg-secondary);
            color: var(--accent-cyan);
            font-weight: 600;
            position: sticky;
            top: 0;
        }}

        tr:hover {{ background: rgba(42, 157, 143, 0.05); }}

        .badge {{
            display: inline-block;
            padding: 0.2rem 0.6rem;
            border-radius: 4px;
            font-size: 0.75rem;
            font-weight: bold;
        }}

        .badge.error {{
            background: rgba(230, 57, 70, 0.2);
            color: var(--accent-red);
            border: 1px solid var(--accent-red);
        }}

        .badge.warning {{
            background: rgba(244, 132, 95, 0.2);
            color: var(--accent-orange);
            border: 1px solid var(--accent-orange);
        }}

        .badge.pass {{
            background: rgba(42, 157, 143, 0.2);
            color: var(--accent-cyan);
            border: 1px solid var(--accent-cyan);
        }}

        .mttf-chart img {{
            width: 100%;
            max-width: 900px;
            display: block;
            margin: 1rem auto;
            border-radius: 8px;
            border: 1px solid var(--border-color);
        }}

        .improvement-bar {{
            background: var(--bg-secondary);
            border-radius: 6px;
            height: 24px;
            overflow: hidden;
            margin: 0.5rem 0;
        }}

        .improvement-bar .fill {{
            height: 100%;
            background: linear-gradient(90deg, var(--accent-cyan), var(--accent-yellow));
            border-radius: 6px;
            transition: width 0.5s ease;
        }}

        .footer {{
            text-align: center;
            color: var(--text-secondary);
            font-size: 0.8rem;
            margin-top: 2rem;
            padding: 1rem;
            border-top: 1px solid var(--border-color);
        }}

        @media (max-width: 768px) {{
            .heatmap-grid {{ grid-template-columns: 1fr; }}
            .summary-grid {{ grid-template-columns: 1fr 1fr; }}
            body {{ padding: 1rem; }}
        }}
    </style>
</head>
<body>
<div class="container">

    <!-- HEADER -->
    <div class="header">
        <h1>⚡ GravitOff Analysis Report</h1>
        <div class="subtitle">Gravitational & Mechanical Stress-Aware VLSI Layout Optimization</div>
        <div class="timestamp">Generated: {timestamp}</div>
    </div>

    <!-- EXECUTIVE SUMMARY -->
    <div class="section">
        <h2>📋 Executive Summary</h2>
        <div class="summary-grid">
            <div class="stat-card">
                <div class="value">{floorplan_before.die_width_um}×{floorplan_before.die_height_um}</div>
                <div class="label">Die Size (μm)</div>
            </div>
            <div class="stat-card">
                <div class="value">{len(floorplan_before.cells)}</div>
                <div class="label">Total Cells</div>
            </div>
            <div class="stat-card">
                <div class="value">{len(floorplan_before.nets)}</div>
                <div class="label">Total Nets</div>
            </div>
            <div class="stat-card">
                <div class="value">{deployment.environment.title()}</div>
                <div class="label">Environment</div>
            </div>
            <div class="stat-card">
                <div class="value">{deployment.gravity_direction_deg}°</div>
                <div class="label">Gravity Direction</div>
            </div>
            <div class="stat-card">
                <div class="value">{deployment.temp_min_celsius}–{deployment.temp_max_celsius}°C</div>
                <div class="label">Temperature Range</div>
            </div>
            <div class="stat-card">
                <div class="value">{deployment.vibration_freq_min_hz}–{deployment.vibration_freq_max_hz}</div>
                <div class="label">Vibration (Hz)</div>
            </div>
            <div class="stat-card">
                <div class="value">{len(floorplan_before.metal_stack)}</div>
                <div class="label">Metal Layers</div>
            </div>
        </div>
    </div>

    <!-- STRESS HEATMAP -->
    <div class="section">
        <h2>🔥 Stress Heatmap (Before vs After Optimization)</h2>
        <div class="heatmap-grid">
            <div>
                <img src="{heatmap_before_rel}" alt="Stress heatmap before optimization">
                <div class="caption">Before Optimization</div>
            </div>
            <div>
                <img src="{heatmap_after_rel}" alt="Stress heatmap after optimization">
                <div class="caption">After Optimization</div>
            </div>
        </div>
    </div>

    <!-- EM VIOLATIONS -->
    <div class="section">
        <h2>⚠️ Electromigration Violations</h2>
        <div class="summary-grid">
            <div class="stat-card {'danger' if em_violations_before > 0 else 'success'}">
                <div class="value">{em_violations_before}</div>
                <div class="label">EM Violations (Before)</div>
            </div>
            <div class="stat-card {'warning' if em_violations_after > 0 else 'success'}">
                <div class="value">{em_violations_after}</div>
                <div class="label">EM Violations (After)</div>
            </div>
        </div>
        <h3 style="color: var(--accent-orange); margin: 1rem 0 0.5rem;">Before Optimization</h3>
        {_em_table_html(em_before)}
        <h3 style="color: var(--accent-cyan); margin: 1rem 0 0.5rem;">After Optimization</h3>
        {_em_table_html(em_after)}
    </div>

    <!-- PLACEMENT OPTIMIZATION -->
    <div class="section">
        <h2>🔧 Placement Optimization Summary</h2>
        <div class="summary-grid">
            <div class="stat-card success">
                <div class="value">{placement_result.cells_moved}</div>
                <div class="label">Cells Moved</div>
            </div>
            <div class="stat-card">
                <div class="value">{placement_result.total_moves_attempted}</div>
                <div class="label">Moves Attempted</div>
            </div>
            <div class="stat-card success">
                <div class="value">{placement_result.stress_reduction_pct:.1f}%</div>
                <div class="label">Stress Reduction</div>
            </div>
            <div class="stat-card">
                <div class="value">{placement_result.iterations_run}</div>
                <div class="label">Iterations</div>
            </div>
        </div>
        <div style="margin-top: 1rem;">
            <p style="color: var(--text-secondary); margin-bottom: 0.5rem;">
                Stress Score: {placement_result.stress_before:.4f} → {placement_result.stress_after:.4f}
            </p>
            <div class="improvement-bar">
                <div class="fill" style="width: {min(100, max(5, placement_result.stress_reduction_pct))}%;"></div>
            </div>
        </div>
    </div>

    <!-- VIA INSERTION -->
    <div class="section">
        <h2>🔩 Redundant Via Insertion Summary</h2>
        <div class="summary-grid">
            <div class="stat-card">
                <div class="value">{via_result.total_vias_identified}</div>
                <div class="label">Total Vias</div>
            </div>
            <div class="stat-card warning">
                <div class="value">{via_result.vias_in_high_stress}</div>
                <div class="label">High-Stress Vias</div>
            </div>
            <div class="stat-card success">
                <div class="value">{via_result.redundant_vias_inserted}</div>
                <div class="label">Redundant Vias Inserted</div>
            </div>
            <div class="stat-card success">
                <div class="value">{via_result.estimated_mttf_improvement_pct:.1f}%</div>
                <div class="label">Est. MTTF Improvement</div>
            </div>
        </div>
    </div>

    <!-- GRAVITATIONAL DRC -->
    <div class="section">
        <h2>🛡️ Gravitational DRC Violations</h2>
        <div class="summary-grid">
            <div class="stat-card danger">
                <div class="value">{drc_errors}</div>
                <div class="label">Errors</div>
            </div>
            <div class="stat-card warning">
                <div class="value">{drc_warnings}</div>
                <div class="label">Warnings</div>
            </div>
            <div class="stat-card">
                <div class="value">{len(drc_violations)}</div>
                <div class="label">Total Violations</div>
            </div>
        </div>
        {_drc_table_html(drc_violations)}
    </div>

    <!-- MTTF COMPARISON -->
    <div class="section">
        <h2>📊 MTTF Improvement — Top Critical Nets</h2>
        <div class="mttf-chart">
            <img src="{mttf_chart_rel}" alt="MTTF comparison chart">
        </div>
    </div>

    <!-- FOOTER -->
    <div class="footer">
        <p>GravitOff — Gravitational & Mechanical Stress-Aware VLSI Layout Optimizer</p>
        <p>Report generated by GravitOff v1.0 | {timestamp}</p>
    </div>

</div>
</body>
</html>"""

    with open(output_path, 'w') as f:
        f.write(html)

    print(f"  [Reporter] Generated HTML report: {output_path}")
    return output_path


# ═══════════════════════════════════════════════════════════
# HTML TABLE HELPERS
# ═══════════════════════════════════════════════════════════

def _em_table_html(results: List[EMResult]) -> str:
    """Generate HTML table for EM results."""
    rows = ""
    for r in results:
        badge = 'error' if r.is_violation else 'pass'
        label = 'VIOLATION' if r.is_violation else 'PASS'
        rows += f"""<tr>
            <td>{r.net_id}</td>
            <td>{r.fanout}</td>
            <td>{r.wirelength_um:.1f}</td>
            <td>{r.current_density_A_per_um2:.2e}</td>
            <td>{r.stress_multiplier:.3f}</td>
            <td>{r.mtf_years:.2f}</td>
            <td><span class="badge {badge}">{label}</span></td>
        </tr>"""

    return f"""<div style="overflow-x: auto;">
    <table>
        <thead>
            <tr>
                <th>Net ID</th><th>Fanout</th><th>HPWL (μm)</th>
                <th>J (A/μm²)</th><th>Stress Mult.</th>
                <th>MTF (years)</th><th>Status</th>
            </tr>
        </thead>
        <tbody>{rows}</tbody>
    </table>
    </div>"""


def _drc_table_html(violations: List[DRCViolation]) -> str:
    """Generate HTML table for DRC violations."""
    if not violations:
        return '<p style="color: var(--accent-cyan); margin-top: 1rem;">✅ No gravitational DRC violations detected.</p>'

    rows = ""
    for v in violations:
        badge_class = 'error' if v.severity == 'ERROR' else 'warning'
        rows += f"""<tr>
            <td><strong>{v.rule_id}</strong></td>
            <td>{v.rule_name}</td>
            <td>({v.location_x:.1f}, {v.location_y:.1f})</td>
            <td><span class="badge {badge_class}">{v.severity}</span></td>
            <td style="font-size: 0.8rem;">{v.description}</td>
            <td style="font-size: 0.8rem;">{v.recommended_fix}</td>
        </tr>"""

    return f"""<div style="overflow-x: auto;">
    <table>
        <thead>
            <tr>
                <th>Rule</th><th>Name</th><th>Location</th>
                <th>Severity</th><th>Description</th><th>Fix</th>
            </tr>
        </thead>
        <tbody>{rows}</tbody>
    </table>
    </div>"""
