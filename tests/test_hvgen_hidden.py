import os
import random
from pathlib import Path
from collections import deque
from cocotb_tools.runner import get_runner

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

# timing thresholds (should match RTL macros)
DELAY_START = 10
RAMP_UP_FAST = 94
RAMP_UP_SLOW = 156
HOLD_FAST = 177
HOLD_SLOW = 354
RAMP_DOWN = 64
DELAY_READY = 20

CLK_PERIOD_NS = 10000  # 10 us = 10000 ns


# Helper: run basic clock and default reset/enable
async def _init_dut(dut):
    cocotb.start_soon(Clock(dut.clk, CLK_PERIOD_NS, unit="ns").start())
    dut.por.value = 1
    dut.hv_enable.value = 0
    dut.start.value = 0
    dut.timing_mode.value = 1
    dut.read.value = 0

    for _ in range(3):
        await RisingEdge(dut.clk)

    dut.por.value = 0
    dut.hv_enable.value = 1
    await RisingEdge(dut.clk)


async def wait_for_state(dut, target_state, max_cycles=2000):
    for _ in range(max_cycles):
        await RisingEdge(dut.clk)
        if int(dut.state.value) == target_state:
            return True
    return False


async def cycles_in_state(dut, target_state, max_cycles=2000):
    entered = await wait_for_state(dut, target_state, max_cycles)
    if not entered:
        return None

    count = 0
    while int(dut.state.value) == target_state and count < max_cycles:
        await RisingEdge(dut.clk)
        count += 1

    return count


async def wait_for_ready(dut, value=1, max_cycles=10):
    """Wait up to max_cycles for dut.ready to equal value. Return True if seen."""
    for _ in range(max_cycles):
        await RisingEdge(dut.clk)
        if int(dut.ready.value) == value:
            return True
    return False


# ---------------------------------------------------------------------
# TEST 1
# ---------------------------------------------------------------------
@cocotb.test()
async def test_por_and_initial_conditions(dut):
    await _init_dut(dut)

    dut.por.value = 1
    await RisingEdge(dut.clk)

    assert int(dut.state.value) == 0, "POR should force IDLE state"
    assert int(dut.ready.value) == 1, "POR should set ready=1"
    onehot = int(dut.onehot.value)
    assert onehot & 1 == 1, f"Expected LSB=1 in IDLE, got {bin(onehot)}"

    dut.por.value = 0
    await RisingEdge(dut.clk)


# ---------------------------------------------------------------------
# TEST 2
# ---------------------------------------------------------------------
@cocotb.test()
async def test_hv_enable_abort_midsequence(dut):
    await _init_dut(dut)

    # start sequence
    dut.start.value = 1
    await RisingEdge(dut.clk)
    dut.start.value = 0

    entered = await wait_for_state(dut, 2, max_cycles=200)
    assert entered, "Did not enter RAMP_UP to perform abort test."

    # deassert hv_enable to abort
    dut.hv_enable.value = 0

    # wait a few cycles for the asynchronous state-change + synchronous ready update
    seen_idle = await wait_for_state(dut, 0, max_cycles=10)
    assert seen_idle, "hv_enable deassertion did not force state to IDLE within expected cycles"

    # ready may update on the next few clock pulses; wait up to several cycles
    ready_ok = await wait_for_ready(dut, value=1, max_cycles=10)
    assert ready_ok, "ready did not become 1 within a few cycles after disabling hv_enable"

    # re-enable and ensure can start again
    dut.hv_enable.value = 1
    await RisingEdge(dut.clk)

    dut.start.value = 1
    await RisingEdge(dut.clk)
    dut.start.value = 0

    # ready should eventually drop to 0 as sequence starts
    ready_dropped = await wait_for_ready(dut, value=0, max_cycles=10)
    assert ready_dropped, "ready did not go low after issuing new start"


# ---------------------------------------------------------------------
# TEST 3
# ---------------------------------------------------------------------
@cocotb.test()
async def test_timing_mode_durations(dut):
    # Test FAST
    await _init_dut(dut)
    dut.timing_mode.value = 1
    dut.start.value = 1
    await RisingEdge(dut.clk)
    dut.start.value = 0

    ramp_up_fast = await cycles_in_state(dut, 2, max_cycles=1000)
    assert ramp_up_fast is not None, "Never entered RAMP_UP in FAST mode"
    # allow a few cycles tolerance
    assert abs(ramp_up_fast - RAMP_UP_FAST) <= 3 or abs(ramp_up_fast - (RAMP_UP_FAST + 1)) <= 3, \
        f"FAST RAMP_UP cycles mismatch: got {ramp_up_fast}"

    # wait until ready returns
    await wait_for_ready(dut, value=1, max_cycles=1000)

    # Test SLOW - reset to idle via POR
    dut.por.value = 1
    await RisingEdge(dut.clk)
    dut.por.value = 0
    await RisingEdge(dut.clk)

    dut.timing_mode.value = 0
    dut.start.value = 1
    await RisingEdge(dut.clk)
    dut.start.value = 0

    ramp_up_slow = await cycles_in_state(dut, 2, max_cycles=2000)
    assert ramp_up_slow is not None, "Never entered RAMP_UP in SLOW mode"
    assert abs(ramp_up_slow - RAMP_UP_SLOW) <= 5 or abs(ramp_up_slow - (RAMP_UP_SLOW + 1)) <= 5, \
        f"SLOW RAMP_UP cycles mismatch: got {ramp_up_slow}"


# ---------------------------------------------------------------------
# TEST 4
# ---------------------------------------------------------------------
@cocotb.test()
async def test_start_ignored_while_running(dut):
    await _init_dut(dut)

    dut.timing_mode.value = 1
    dut.start.value = 1
    await RisingEdge(dut.clk)
    dut.start.value = 0

    assert await wait_for_state(dut, 2, max_cycles=200), "Did not reach RAMP_UP"

    # attempt to pulse start again while running
    dut.start.value = 1
    await RisingEdge(dut.clk)
    dut.start.value = 0

    # wait a few cycles then ensure we did not go back to DELAY_START
    for _ in range(5):
        await RisingEdge(dut.clk)

    assert int(dut.state.value) != 1, "start while not ready incorrectly triggered DELAY_START"


# ---------------------------------------------------------------------
# TEST 5
# ---------------------------------------------------------------------
@cocotb.test()
async def test_multiple_starts_while_ready(dut):
    await _init_dut(dut)

    dut.timing_mode.value = 1
    # pulse start twice while ready
    dut.start.value = 1
    await RisingEdge(dut.clk)
    await RisingEdge(dut.clk)
    dut.start.value = 0

    await RisingEdge(dut.clk)
    dut.start.value = 1
    await RisingEdge(dut.clk)
    dut.start.value = 0

    # wait until sequence finishes
    finished = await wait_for_ready(dut, value=1, max_cycles=2000)
    assert finished, "Sequence did not finish after multiple start pulses"

    # After finishing, issue a new start and wait for ready to go low (acceptance)
    dut.start.value = 1
    await RisingEdge(dut.clk)
    dut.start.value = 0

    accepted = await wait_for_ready(dut, value=0, max_cycles=10)
    assert accepted, "Device did not accept new start after finishing previous (ready did not go low)"


# ---------------------------------------------------------------------
# TEST 6
# ---------------------------------------------------------------------
@cocotb.test()
async def test_read_behavior_in_idle(dut):
    await _init_dut(dut)

    # According to RTL implementation, read==1 in IDLE returns onehot with bit 8 set.
    dut.read.value = 1
    await RisingEdge(dut.clk)
    onehot = int(dut.onehot.value)

    assert onehot == (1 << 8), f"When read==1 in IDLE expected onehot==(1<<8), got {bin(onehot)}"

    dut.read.value = 0
    await RisingEdge(dut.clk)

def test_hvgen_hidden_runner():
    sim = os.getenv("SIM", "icarus")

    proj_path = Path(__file__).resolve().parent.parent

    sources = [proj_path / "sources/hvgen_digital_control.v"]

    runner = get_runner(sim)
    runner.build(
        sources=sources,
        hdl_toplevel="hvgen_digital_control",
        always=True,
    )
    runner.test(hdl_toplevel="hvgen_digital_control", test_module="test_hvgen_hidden")    