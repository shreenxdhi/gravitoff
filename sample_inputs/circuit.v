// ═══════════════════════════════════════════════════════════
// GravitOff Sample Netlist — Automotive ECU Controller
// Synthesized gate-level netlist (~20 cells, ~15 nets)
// Technology: Generic 45nm standard cell library
// ═══════════════════════════════════════════════════════════

module automotive_ecu_controller (
    input  wire clk,
    input  wire rst_n,
    input  wire sensor_a,
    input  wire sensor_b,
    input  wire enable,
    output wire actuator_out,
    output wire status_flag
);

// Internal wires (nets)
wire n1, n2, n3, n4, n5, n6, n7, n8, n9, n10;
wire n11, n12, n13, n14, n15;

// ── Input Buffering Stage ──
BUF  U1  (.A(sensor_a),   .Y(n1));        // Buffer sensor_a
BUF  U2  (.A(sensor_b),   .Y(n2));        // Buffer sensor_b
INV  U3  (.A(rst_n),      .Y(n3));        // Invert reset

// ── Combinational Logic Stage ──
AND2 U4  (.A(n1),  .B(n2),     .Y(n4));   // AND sensor inputs
OR2  U5  (.A(n1),  .B(n3),     .Y(n5));   // OR sensor_a with reset
AND2 U6  (.A(n4),  .B(enable), .Y(n6));   // Gate with enable
INV  U7  (.A(n4),              .Y(n7));   // Invert AND result
OR2  U8  (.A(n5),  .B(n6),     .Y(n8));   // Combine paths
AND2 U9  (.A(n7),  .B(n5),     .Y(n9));   // Cross-coupled AND
OR2  U10 (.A(n8),  .B(n9),     .Y(n10));  // Final OR stage

// ── Sequential Elements ──
DFF  U11 (.D(n10), .CLK(clk),  .Q(n11));  // Pipeline register 1
DFF  U12 (.D(n6),  .CLK(clk),  .Q(n12));  // Pipeline register 2
DFF  U13 (.D(n8),  .CLK(clk),  .Q(n13));  // Status capture

// ── Output Logic Stage ──
AND2 U14 (.A(n11), .B(n12),    .Y(n14));  // Output AND
BUF  U15 (.A(n14),             .Y(n15));  // Output buffer
OR2  U16 (.A(n13), .B(n11),    .Y(status_flag)); // Status OR

// ── Output Drivers ──
BUF  U17 (.A(n15),             .Y(actuator_out)); // Drive actuator
INV  U18 (.A(n12),             .Y(n9));    // Feedback inverter
BUF  U19 (.A(n3),              .Y(n5));    // Reset buffer
AND2 U20 (.A(n14), .B(enable), .Y(n10));   // Enable gating

endmodule
