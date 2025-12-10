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

   // states
   parameter IDLE        = 3'd0;
   parameter DELAY_START = 3'd1;
   parameter RAMP_UP     = 3'd2;
   parameter HOLD        = 3'd3;
   parameter RAMP_DOWN   = 3'd4;
   parameter DELAY_READY = 3'd5;

   reg [8:0] ctr; // wide enough for largest threshold (<= 354)
   reg start_pulse;

   wire ramp_up_done;
   wire hold_done;
   wire ramp_down_done;
   wire delayed_start;
   wire delayed_ready;
   wire counter_finished;

   // constant pins
   assign hi = 1'b1;
   assign lo = 1'b0;

   // detect rising-edge style start pulse:
   // we latch start_pulse when start goes high while state==IDLE and device enabled
   // clear when por asserted, hv_enable lost, or delayed_start completes
   always @(posedge start or posedge por or negedge hv_enable or posedge delayed_start) begin
      if (por || ~hv_enable || delayed_start)
        start_pulse <= 1'b0;
      else if (state == IDLE)
        start_pulse <= 1'b1;
      else
        start_pulse <= 1'b0;
   end

   // counter: active in all states except IDLE and reset conditions
   always @(posedge clk) begin
      if (por || ~hv_enable || state == IDLE)
         ctr <= 0;
      else if (counter_finished)
         ctr <= 1; // next cycle count begins at 1 (match reference behavior)
      else
         ctr <= ctr + 1;
   end

   // map thresholds per state
   assign counter_finished = (state == DELAY_START) ? (ctr >= (`Delay_Start - 1)) :
                             (state == RAMP_UP)     ? ((timing_mode) ? (ctr >= `Ramp_Up_Fast) : (ctr >= `Ramp_Up_Slow)) :
                             (state == HOLD)        ? ((timing_mode) ? (ctr >= `Hold_Fast)    : (ctr >= `Hold_Slow)) :
                             (state == RAMP_DOWN)   ? (ctr >= `Ramp_Down) :
                             (state == DELAY_READY) ? (ctr >= `Delay_Ready) :
                             1'b0;

   assign delayed_start  = (state == DELAY_START)  && counter_finished;
   assign ramp_up_done   = (state == RAMP_UP)      && counter_finished;
   assign hold_done      = (state == HOLD)         && counter_finished;
   assign ramp_down_done = (state == RAMP_DOWN)    && counter_finished;
   assign delayed_ready  = (state == DELAY_READY)  && counter_finished;

   // state transitions (synchronous to clk; POR/hv_enable overrides)
   always @(posedge clk or posedge por or negedge hv_enable) begin
      if (por || ~hv_enable) begin
         state <= IDLE;
      end else begin
         case (state)
           IDLE:        state <= (start_pulse) ? DELAY_START : IDLE;
           DELAY_START: state <= (delayed_start) ? RAMP_UP : DELAY_START;
           RAMP_UP:     state <= (ramp_up_done) ? HOLD : RAMP_UP;
           HOLD:        state <= (hold_done) ? RAMP_DOWN : HOLD;
           RAMP_DOWN:   state <= (ramp_down_done) ? DELAY_READY : RAMP_DOWN;
           DELAY_READY: state <= (delayed_ready) ? IDLE : DELAY_READY;
           default:     state <= IDLE;
         endcase
      end
   end

   // ready pin: ready when IDLE or POR or hv_enable not asserted
   always @(posedge clk) begin
      if (por || ~hv_enable || state == IDLE)
         ready <= 1'b1;
      else if (start_pulse)
         ready <= 1'b0;
      else
         ready <= ready;
   end

   // onehot waveform behavior
   // During RAMP_UP:  (1 << ctr)
   // HOLD:            (1 << 31)
   // RAMP_DOWN:       (1 << (31 - ctr))
   // DELAY_START/READY/IDLE: (1 << 0)
   // If read asserted and none of the above, encode in low bits (1<<8)
   assign onehot = (state == RAMP_UP)     ? (32'h1 << ctr) :
                   (state == HOLD)        ? (32'h1 << 31)  :
                   (state == RAMP_DOWN)   ? (32'h1 << (31 - ctr)) :
                   (state == DELAY_START) ? (32'h1 << 0) :
                   (state == DELAY_READY) ? (32'h1 << 0) :
                   (read == 1'b1)         ? (32'h1 << 8) :
                   (state == IDLE)        ? (32'h1 << 0) :
                   32'h0;

endmodule
