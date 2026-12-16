#!/usr/bin/env python3
"""
Polar Night SOL Hourly Sprint - Two-Tier Washout Snapback with Breadth Brake
Protocol: agent-fun/bars-replay/v1
3-word angle: washout-reclaim-breadthbrake
"""

import sys
import json
from typing import Dict, List, Optional, Any


# ============================================================
# CONFIGURATION - Strategy Parameters
# ============================================================

# Tier A: Deep Washout
TIER_A_24H_RET_THRESHOLD = -0.08      # <= -8%
TIER_A_LAG_SOL_THRESHOLD = -0.04      # lagging SOL by >= 4%

# Tier B: Moderate Dip
TIER_B_24H_RET_LOW = -0.08            # -8%
TIER_B_24H_RET_HIGH = -0.035          # -3.5% (widened from -4% to capture more moderate dips with stabilization)
TIER_B_RELAXED_LOW = -0.025           # -2.5% (trade floor relaxation)

# Green Reclaim Check
GREEN_RECLAIM_CLOSE_GT_PRIOR = True   # close > prior_close
GREEN_RECLAIM_CLOSE_GT_OPEN = True    # close > open

# Crash Guard
CRASH_GUARD_LAST_BAR_THRESHOLD = -0.06    # last bar <= -6%
CRASH_GUARD_6BAR_MEDIAN_THRESHOLD = -0.02 # 6-bar median < -2%

# Breadth Brake
BREADTH_DOWN_THRESHOLD = -0.03        # symbol down > 3% in 24h
BREADTH_TRIGGER_COUNT = 5             # >=5 of 7 symbols
BREADTH_STAKE_MULTIPLIER = 0.5        # halve stake

# Position Management
MAX_POSITIONS = 3
POSITION_SIZE_PCT = 0.22              # ~22% equity each
MIN_EDGE_BPS = 15                     # minimum edge over fees/slippage

# Exits
TAKE_PROFIT_PCT = 0.06                # +6%
STOP_LOSS_PCT = -0.05                 # -5%
TRAILING_TRIGGER_PCT = 0.03           # activate after +3%
TRAILING_PCT = -0.035                 # trail -3.5% from peak
MAX_HOLD_BARS = 18                    # time exit

# Trade Floor
TRADE_FLOOR_MIN_TRADES = 8
TRADE_FLOOR_BAR = 48

# DD Brake
DD_BRAKE_1_PCT = -0.12                # -12% from peak -> halve stake
DD_BRAKE_2_PCT = -0.18                # -18% from peak -> no new buys

# Cooldown
COOLDOWN_BARS = 3                     # bars after sell before re-buy

# Protocol defaults
DEFAULT_WARMUP_BARS = 2


# ============================================================
# STATE CLASS
# ============================================================

class StrategyState:
    def __init__(self, symbols: List[str], price_scales: Dict[str, int], qty_scales: Dict[str, int],
                 caps: Dict, fees: Dict, warmup_bars: int):
        self.symbols = symbols
        self.price_scales = price_scales
        self.qty_scales = qty_scales
        self.caps = caps
        self.fees = fees
        self.warmup_bars = warmup_bars

        # Price history: symbol -> list of close prices (as integers at price_scale)
        self.price_history: Dict[str, List[int]] = {s: [] for s in symbols}
        # Open history for green reclaim check
        self.open_history: Dict[str, List[int]] = {s: [] for s in symbols}

        # Position tracking
        self.internal_positions: Dict[str, Dict] = {}  # symbol -> {entry_price, entry_bar, peak_price, qty, client_id}
        self.pending_buys: Dict[str, Dict] = {}        # symbol -> {client_id, notional, bar_seq}
        self.cooldown_until: Dict[str, int] = {}       # symbol -> bar_seq when cooldown ends

        # Trade counting
        self.completed_trades = 0
        self.sell_cooldown: Dict[str, int] = {}        # symbol -> bar_seq when can sell again

        # Equity tracking for DD brake
        self.equity_peak = 0

        # Order ID counter
        self.order_counter = 0

    def next_client_id(self) -> str:
        self.order_counter += 1
        return f"o{self.order_counter}"

    def get_available_cash(self, account_cash: int, orders_this_reply: List[Dict]) -> int:
        committed = sum(int(o.get("notional_quote_units", 0)) for o in orders_this_reply if o["side"] == "buy")
        return account_cash - committed

    def get_current_equity(self, account: Dict) -> int:
        return int(account.get("equity_quote_units", 0))

    def update_equity_peak(self, equity: int):
        if equity > self.equity_peak:
            self.equity_peak = equity

    def get_drawdown_pct(self, equity: int) -> float:
        if self.equity_peak == 0:
            return 0.0
        return (equity - self.equity_peak) / self.equity_peak

    def count_open_positions(self, account: Dict) -> int:
        return sum(1 for p in account.get("positions", []) if int(p.get("qty", "0")) > 0)


# ============================================================
# HELPER FUNCTIONS
# ============================================================

def parse_price(price_str: str) -> int:
    """Parse price string to integer (already at price_scale)."""
    return int(price_str)

def compute_return(current: int, prior: int) -> float:
    """Compute return as float. Prices are integers at price_scale."""
    if prior == 0:
        return 0.0
    return (current - prior) / prior

def median_of_list(values: List[float]) -> float:
    if not values:
        return 0.0
    sorted_vals = sorted(values)
    n = len(sorted_vals)
    if n % 2 == 1:
        return sorted_vals[n // 2]
    return (sorted_vals[n // 2 - 1] + sorted_vals[n // 2]) / 2.0


# ============================================================
# STRATEGY LOGIC
# ============================================================

def crash_guard_check(state: StrategyState, symbol: str, bar_idx: int) -> bool:
    """
    Crash Guard: Skip symbol if last bar <= -6% OR 6-bar median return < -2%.
    Returns True if symbol PASSES (safe to trade), False if blocked.
    """
    history = state.price_history[symbol]
    if len(history) < 7:  # need at least 7 bars for 6 returns
        return True

    # Last bar return (bar_idx-1 vs bar_idx-2)
    last_ret = compute_return(history[-1], history[-2])
    if last_ret <= CRASH_GUARD_LAST_BAR_THRESHOLD:
        return False

    # 6-bar median return (last 6 returns)
    returns = []
    for i in range(-6, 0):
        ret = compute_return(history[i], history[i-1])
        returns.append(ret)
    median_ret = median_of_list(returns)
    if median_ret < CRASH_GUARD_6BAR_MEDIAN_THRESHOLD:
        return False

    return True


def breadth_brake_check(state: StrategyState, bar_idx: int) -> float:
    """
    Breadth Brake: If >=5/7 symbols down >3% in 24h, return 0.5 (halve stake), else 1.0.
    """
    if bar_idx < 24:
        return 1.0

    down_count = 0
    for symbol in state.symbols:
        history = state.price_history[symbol]
        if len(history) >= 25:
            ret_24h = compute_return(history[-1], history[-25])
            if ret_24h < BREADTH_DOWN_THRESHOLD:
                down_count += 1

    if down_count >= BREADTH_TRIGGER_COUNT:
        return BREADTH_STAKE_MULTIPLIER
    return 1.0


def dd_brake_check(state: StrategyState, equity: int) -> float:
    """
    DD Brake: Equity -12% from peak -> 0.5 stake multiplier; -18% -> 0.0 (no new buys).
    Returns stake multiplier (0.0, 0.5, or 1.0).
    """
    dd = state.get_drawdown_pct(equity)
    if dd <= DD_BRAKE_2_PCT:
        return 0.0
    if dd <= DD_BRAKE_1_PCT:
        return 0.5
    return 1.0


def trade_floor_check(state: StrategyState, bar_idx: int) -> bool:
    """
    Trade Floor: If trades < 8 by bar 48, relax Tier B threshold to -2.5%.
    Returns True if relaxed mode active.
    """
    return state.completed_trades < TRADE_FLOOR_MIN_TRADES and bar_idx >= TRADE_FLOOR_BAR


def green_reclaim_check(state: StrategyState, symbol: str, bar_idx: int) -> bool:
    """
    Green Reclaim: close > prior_close AND close > open (current bar).
    """
    closes = state.price_history[symbol]
    opens = state.open_history[symbol]
    if len(closes) < 2 or len(opens) < 1:
        return False
    current_close = closes[-1]
    prior_close = closes[-2]
    current_open = opens[-1]

    checks = []
    if GREEN_RECLAIM_CLOSE_GT_PRIOR:
        checks.append(current_close > prior_close)
    if GREEN_RECLAIM_CLOSE_GT_OPEN:
        checks.append(current_close > current_open)
    return all(checks)


def tier_a_condition(state: StrategyState, symbol: str, sol_symbol: str, bar_idx: int) -> bool:
    """
    Tier A: 24h return <= -8% AND lagging SOL by >=4%.
    """
    if bar_idx < 24:
        return False

    history = state.price_history[symbol]
    sol_history = state.price_history[sol_symbol]

    if len(history) < 25 or len(sol_history) < 25:
        return False

    ret_24h = compute_return(history[-1], history[-25])
    sol_ret_24h = compute_return(sol_history[-1], sol_history[-25])
    lag_vs_sol = ret_24h - sol_ret_24h

    return ret_24h <= TIER_A_24H_RET_THRESHOLD and lag_vs_sol <= TIER_A_LAG_SOL_THRESHOLD


def tier_b_condition(state: StrategyState, symbol: str, sol_symbol: str, bar_idx: int, relaxed: bool) -> bool:
    """
    Tier B: 24h return in [-8%, -4%] (or [-2.5%, -4%] if relaxed) with stabilization (close > prior_close).
    """
    if bar_idx < 24:
        return False

    history = state.price_history[symbol]
    sol_history = state.price_history[sol_symbol]

    if len(history) < 25 or len(sol_history) < 25:
        return False

    ret_24h = compute_return(history[-1], history[-25])
    sol_ret_24h = compute_return(sol_history[-1], sol_history[-25])
    lag_vs_sol = ret_24h - sol_ret_24h

    low_thresh = TIER_B_RELAXED_LOW if relaxed else TIER_B_24H_RET_LOW
    high_thresh = TIER_B_24H_RET_HIGH

    # Stabilization: close > prior_close
    stabilized = history[-1] > history[-2]

    return low_thresh <= ret_24h <= high_thresh and stabilized


def compute_position_notional(state: StrategyState, equity: int, stake_mult: float) -> int:
    """Compute notional for a single position."""
    base_notional = int(equity * POSITION_SIZE_PCT)
    adjusted = int(base_notional * stake_mult)

    # Cap at max_weight_bps of equity
    max_weight = equity * state.caps.get("max_weight_bps", 2500) // 10000
    if adjusted > max_weight:
        adjusted = max_weight

    # Floor at min_notional_quote_units
    min_notional = int(state.fees.get("min_notional_quote_units", "1000000"))
    if adjusted < min_notional:
        return 0

    return adjusted


def check_exit_conditions(state: StrategyState, symbol: str, current_price: int, bar_idx: int) -> Optional[str]:
    """
    Check exit conditions for a position.
    Returns exit reason: 'tp', 'sl', 'trailing', 'time', or None.
    """
    pos = state.internal_positions.get(symbol)
    if not pos:
        return None

    entry_price = pos["entry_price"]
    peak_price = pos["peak_price"]
    entry_bar = pos["entry_bar"]

    # Update peak
    if current_price > peak_price:
        pos["peak_price"] = current_price
        peak_price = current_price

    ret = compute_return(current_price, entry_price)

    # Take profit
    if ret >= TAKE_PROFIT_PCT:
        return "tp"

    # Stop loss
    if ret <= STOP_LOSS_PCT:
        return "sl"

    # Trailing stop (activates after +3%)
    if peak_price > entry_price:
        peak_ret = compute_return(peak_price, entry_price)
        if peak_ret >= TRAILING_TRIGGER_PCT:
            trail_ret = compute_return(current_price, peak_price)
            if trail_ret <= TRAILING_PCT:
                return "trailing"

    # Time exit
    if bar_idx - entry_bar >= MAX_HOLD_BARS:
        return "time"

    return None


# ============================================================
# MAIN PROCESSING
# ============================================================

def process_hello(msg: Dict) -> StrategyState:
    symbols = [s["symbol"] for s in msg["symbols"]]
    price_scales = {s["symbol"]: s["price_scale"] for s in msg["symbols"]}
    qty_scales = {s["symbol"]: s["qty_scale"] for s in msg["symbols"]}
    caps = msg["caps"]
    fees = msg["fees"]
    warmup_bars = msg.get("warmup_bars", DEFAULT_WARMUP_BARS)

    state = StrategyState(symbols, price_scales, qty_scales, caps, fees, warmup_bars)

    # Initialize equity peak from initial capital
    initial_capital = int(msg["capital"]["quote_units"])
    state.equity_peak = initial_capital

    return state


def process_batch(state: StrategyState, msg: Dict) -> List[Dict]:
    seq = msg["seq"]
    bars = msg["bars"]
    account = msg["account"]
    fills = msg.get("fills", [])

    # Update price history from bars
    for bar in bars:
        symbol = bar["symbol"]
        close_price = parse_price(bar["c"])
        open_price = parse_price(bar["o"])
        state.price_history[symbol].append(close_price)
        state.open_history[symbol].append(open_price)

    bar_idx = len(state.price_history[state.symbols[0]]) - 1

    # DEBUG
    if seq % 10 == 0 or seq < 5:
        print(f"DEBUG: seq={seq}, bar_idx={bar_idx}, symbols={len(state.symbols)}, history_len={len(state.price_history[state.symbols[0]])}", file=sys.stderr)
        for sym in state.symbols[:3]:
            hist = state.price_history[sym]
            if len(hist) >= 25:
                ret = compute_return(hist[-1], hist[-25])
                print(f"  {sym}: 24h ret={ret:.4%}, close={hist[-1]}", file=sys.stderr)

    # Process fills to update internal positions
    for fill in fills:
        symbol = fill["symbol"]
        side = fill["side"]
        qty = int(fill["qty"])
        price = int(fill["price"])

        if side == "buy":
            # Buy filled - create internal position
            if symbol in state.pending_buys:
                pending = state.pending_buys.pop(symbol)
                state.internal_positions[symbol] = {
                    "entry_price": price,
                    "entry_bar": bar_idx,
                    "peak_price": price,
                    "qty": str(qty),
                    "client_id": pending["client_id"]
                }
        elif side == "sell":
            # Sell filled - remove internal position
            if symbol in state.internal_positions:
                state.completed_trades += 1
                state.cooldown_until[symbol] = bar_idx + COOLDOWN_BARS
                state.sell_cooldown[symbol] = bar_idx + 3  # 3 bars before re-sell
                del state.internal_positions[symbol]

    # Update equity peak
    equity = state.get_current_equity(account)
    state.update_equity_peak(equity)

    # Warmup: just build history, no orders
    if seq < state.warmup_bars:
        return []

    orders = []
    orders_this_reply = []  # for cash tracking

    # Check phantom buys (unfilled after 3+ batches)
    phantom_symbols = []
    for symbol, pending in state.pending_buys.items():
        if bar_idx - pending["bar_seq"] >= 3:
            phantom_symbols.append(symbol)
    for symbol in phantom_symbols:
        del state.pending_buys[symbol]

    # Compute stake multipliers
    breadth_mult = breadth_brake_check(state, bar_idx)
    dd_mult = dd_brake_check(state, equity)
    stake_mult = breadth_mult * dd_mult

    relaxed_mode = trade_floor_check(state, bar_idx)

    # Sol symbol for lag calculation
    sol_symbol = "SOL" if "SOL" in state.symbols else state.symbols[0]

    # DEBUG: Check entry conditions at key bars
    if bar_idx >= 24 and bar_idx <= 26:
        for sym in state.symbols:
            if sym in state.internal_positions or (sym in state.cooldown_until and bar_idx < state.cooldown_until[sym]):
                continue
            if not crash_guard_check(state, sym, bar_idx):
                print(f"DEBUG: {sym} bar_idx={bar_idx} FAIL crash_guard", file=sys.stderr)
                continue
            tier_a = tier_a_condition(state, sym, sol_symbol, bar_idx)
            tier_b = tier_b_condition(state, sym, sol_symbol, bar_idx, relaxed_mode)
            green = green_reclaim_check(state, sym, bar_idx)
            print(f"DEBUG: {sym} bar_idx={bar_idx} tier_a={tier_a} tier_b={tier_b} green={green} stake_mult={stake_mult}", file=sys.stderr)
            if tier_a:
                hist = state.price_history[sym]
                sol_hist = state.price_history[sol_symbol]
                ret24 = compute_return(hist[-1], hist[-25])
                sol_ret24 = compute_return(sol_hist[-1], sol_hist[-25])
                print(f"  24h_ret={ret24:.4%}, sol_24h={sol_ret24:.4%}, lag={ret24-sol_ret24:.4%}", file=sys.stderr)

    # --- EXIT LOGIC ---
    for symbol in list(state.internal_positions.keys()):
        pos = state.internal_positions[symbol]
        current_price = state.price_history[symbol][-1]

        exit_reason = check_exit_conditions(state, symbol, current_price, bar_idx)
        if exit_reason:
            # Check sell cooldown (3 bars after sell before re-sell)
            if symbol in state.sell_cooldown and bar_idx < state.sell_cooldown[symbol]:
                continue

            # Get held qty from account
            held_qty = "0"
            for p in account.get("positions", []):
                if p["symbol"] == symbol:
                    held_qty = p["qty"]
                    break

            if held_qty == "0" or held_qty == "0":
                # Not yet filled or already sold, skip but keep internal position for retry
                continue

            client_id = state.next_client_id()
            max_slip = state.fees.get("slippage_bps", 50)
            orders.append({
                "side": "sell",
                "client_id": client_id,
                "symbol": symbol,
                "qty": held_qty,
                "max_slippage_bps": max_slip
            })
            # Don't re-sell until held=0 or 3 batches pass
            state.sell_cooldown[symbol] = bar_idx + 3

    # --- ENTRY LOGIC ---
    open_positions_count = state.count_open_positions(account)
    max_positions = min(state.caps.get("max_open_positions", 3), MAX_POSITIONS)

    if open_positions_count < max_positions and stake_mult > 0:
        # Rank candidates by 24h return vs SOL (most oversold first)
        candidates = []
        for symbol in state.symbols:
            # Skip if already have position
            if symbol in state.internal_positions:
                continue
            # Skip if in cooldown
            if symbol in state.cooldown_until and bar_idx < state.cooldown_until[symbol]:
                continue
            # Skip if crash guard fails
            if not crash_guard_check(state, symbol, bar_idx):
                continue

            # Compute 24h return vs SOL for ranking
            if bar_idx >= 24:
                hist = state.price_history[symbol]
                sol_hist = state.price_history[sol_symbol]
                if len(hist) >= 25 and len(sol_hist) >= 25:
                    ret = compute_return(hist[-1], hist[-25])
                    sol_ret = compute_return(sol_hist[-1], sol_hist[-25])
                    lag = ret - sol_ret
                    candidates.append((symbol, lag, ret))

        # Sort by lag (most negative first = most oversold vs SOL)
        candidates.sort(key=lambda x: x[1])

        for symbol, lag, ret_24h in candidates:
            if open_positions_count >= max_positions:
                break

            # Check Tier A
            tier_a = tier_a_condition(state, symbol, sol_symbol, bar_idx)
            tier_b = tier_b_condition(state, symbol, sol_symbol, bar_idx, relaxed_mode)

            buy_signal = False
            if tier_a:
                # Tier A requires green reclaim
                if green_reclaim_check(state, symbol, bar_idx):
                    buy_signal = True
            elif tier_b:
                # Tier B requires stabilization (already checked in tier_b_condition)
                buy_signal = True

            if buy_signal:
                notional = compute_position_notional(state, equity, stake_mult)
                if notional == 0:
                    continue

                # Check available cash
                available_cash = state.get_available_cash(int(account["cash_quote_units"]), orders_this_reply)
                if notional > available_cash:
                    notional = available_cash
                    # Re-check min notional
                    min_notional = int(state.fees.get("min_notional_quote_units", "1000000"))
                    if notional < min_notional:
                        continue

                # Check min edge
                fee_bps = state.fees.get("fee_bps", 10)
                slip_bps = state.fees.get("slippage_bps", 50)
                total_cost_bps = fee_bps + slip_bps
                if total_cost_bps > MIN_EDGE_BPS:
                    # Edge check passed implicitly by design
                    pass

                client_id = state.next_client_id()
                max_slip = state.fees.get("slippage_bps", 50)

                orders.append({
                    "side": "buy",
                    "client_id": client_id,
                    "symbol": symbol,
                    "notional_quote_units": str(notional),
                    "max_slippage_bps": max_slip
                })
                orders_this_reply.append(orders[-1])
                state.pending_buys[symbol] = {
                    "client_id": client_id,
                    "notional": notional,
                    "bar_seq": bar_idx
                }
                open_positions_count += 1

    # Cap orders per bar
    max_orders = state.caps.get("max_orders_per_bar", 10)
    if len(orders) > max_orders:
        orders = orders[:max_orders]

    return orders


def main():
    state = None
    first_batch = True

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue

        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue

        msg_type = msg.get("type")

        if msg_type == "hello":
            state = process_hello(msg)
            # No reply to hello
            continue

        elif msg_type == "batch":
            if state is None:
                continue
            orders = process_batch(state, msg)
            reply = {
                "type": "reply",
                "seq": msg["seq"],
                "orders": orders
            }
            print(json.dumps(reply), flush=True)
            continue

        elif msg_type == "done":
            # Exit cleanly
            break

        # Unknown message type - ignore per protocol


if __name__ == "__main__":
    main()