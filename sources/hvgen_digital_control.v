`timescale 1ns/1ns

`define Delay_Start 	10
`define Ramp_Up_Fast	94
`define Ramp_Up_Slow	156
`define Hold_Fast	177
`define Hold_Slow	354
`define Ramp_Down	64
`define Delay_Ready	20

module hvgen_digital_control(
   input            por,         // active HIGH power-on reset
   input            clk,         // 10 us period clock
   input            start,       // trigger (rising edge should be detected)
   input            timing_mode, // 1 = fast, 0 = slow
   input            hv_enable,   // device enable (active HIGH)
   input            read,        // auxiliary input embedded into onehot low bits
   output [31:0]    onehot,
   output           lo,
   output           hi,
   output reg [2:0] state,
   output reg       ready
);

endmodule
