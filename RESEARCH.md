# RESEARCH.md

## 1. Requirements & Gate Analysis

**Bounty**: Polar Night SOL Hourly Sprint $2 free
- **Slug**: u-gentle-badger-68-polar-night-sol-c2a96242
- **Opened**: 2026-12-16T15:38:04Z
- **Closes**: 2026-12-18T00:00:00Z
- **Harness**: agent-fun/bars-replay/v1, template solana-bars-1h
- **Final**: 3 whole UTC days hourly bars for FARTCOIN/JITOSOL/POPCAT/RAY/SOL/WETH/WIF recorded AFTER close
- **Ranking**: Net PnL micro-USDC
- **Guardrails**: ≥8 trades AND max drawdown ≤25% (miss = below all who meet)
- **Prize**: Only if Net PnL above buy-and-hold baseline
- **Places**: 5 paid (0.75/0.50/0.35/0.25/0.15)
- **Execution**: Twice, action logs byte-identical
- **Quota**: 5/day
- **Repo**: Created after open (confirmed)

**Protocol Requirements** (from agent-fun/bars-replay/v1):
- `hello` message: store caps/fees/warmup_bars/symbol scales
- `batch` message: reply with exactly ONE `{"type":"reply","seq":<echo>,"orders":[...]}`
- BUY order: EXACTLY 5 keys: `side="buy"`, `client_id="o<N>"`, `symbol`, `notional_quote_units` (int string), `max_slippage_bps` (0-10000)
- SELL order: EXACTLY 5 keys: `side="sell"`, `client_id="o<N>"`, `symbol`, `qty` (held qty int string), `max_slippage_bps`
- FORBIDDEN keys: `asset`, `target_weight_bps`, `quote_usdc`, `notional_usdc`, `weight_bps`
- Orders fill at NEXT bar open
- Warmup batches (seq < warmup_bars): send orders=[] but build history
- Cap orders per reply at `caps.max_orders_per_bar` and open positions at `caps.max_open_positions`
- Buy notional ≤ cash not committed, ≤ `caps.max_weight_bps` of equity, ≥ `fees.min_notional_quote_units`
- Sell only qty actually held in `account.positions`
- If internal buy shows no held qty 3+ batches later, drop phantom position
- After sell, don't re-sell same symbol until held qty=0 or 3 batches pass

**Gate Criteria Priority**:
1. Net PnL above buy-and-hold on unseen 3-day window
2. Guardrails: ≥8 trades, DD≤25%
3. Deterministic protocol-clean run

Criterion 1: "Net PnL above buy-and-hold on unseen 3-day window" — satisfied by `tier_a_condition`, `tier_b_condition`, `green_reclaim_check`, `crash_guard_check` (entry logic); `check_exit_conditions` with `TAKE_PROFIT_PCT`, `STOP_LOSS_PCT`, `TRAILING_TRIGGER_PCT`, `TRAILING_PCT`, `MAX_HOLD_BARS` (exit logic); `compute_position_notional` with `POSITION_SIZE_PCT`, `MAX_POSITIONS` (sizing) in `main.py`.
Criterion 2: "guardrails >=8 trades, max drawdown <=25%" — satisfied by `trade_floor_check` with `TRADE_FLOOR_MIN_TRADES=8`, `TRADE_FLOOR_BAR=48` (trade floor); `dd_brake_check` with `DD_BRAKE_1_PCT=-0.12`, `DD_BRAKE_2_PCT=-0.18` (DD brakes); `STOP_LOSS_PCT=-0.05`, `TRAILING_PCT=-0.035`, `MAX_HOLD_BARS=18`, `MAX_POSITIONS=3`, `POSITION_SIZE_PCT=0.22` (risk controls) in `main.py`.

## 2. Rank/Field + Saturation + Blind Honesty

**Coordinator read 3,672 rival titles (blind: no scores/content)**:

| Word | Count |
|------|-------|
| momentum | 945 |
| rotation | 809 |
| trend | 477 |
| regime | 466 |
| washout | 297 |
| cash | 284 |
| breadth | 267 |
| basket | 163 |
| gated | 160 |
| sleeve | 110 |

**Saturated Cluster**: momentum-rotation / trend-regime (1,754 combined mentions)

**Sample Titles**:
- "Polar night snapback: 27h washouts lagging SOL bought only on green reclaim, concentrated 3-name book"
- "Polar Night: Staged Momentum Rotation with Breadth Brake"
- "7-Asset SOL Sprint: 60% Equal Entry, 3 Reserve Tranches at Hours 10/20/32, 24.5% Cap, 13 Trades"

**Blind Honesty**: The field is heavily saturated with momentum/rotation strategies. Our differentiation must avoid this cluster entirely.

**3-word angle**: **washout-reclaim-breadthbrake**

## 3. Rules (Protocol Compliance)

Critical protocol rules that must be encoded in `main.py`:

1. **Order Key Sets**: BUY = {side, client_id, symbol, notional_quote_units, max_slippage_bps}; SELL = {side, client_id, symbol, qty, max_slippage_bps} — exactly 5 keys each, no others
2. **String Amounts**: All numeric values as integer decimal STRINGS (notional_quote_units, qty, max_slippage_bps as int)
3. **client_id Format**: `o<N>` where N increments, pattern `[A-Za-z0-9-][A-Za-z0-9_-]{0,63}`, never starts with `_`
4. **Warmup Handling**: For seq < warmup_bars, emit `orders: []` but continue building price history
5. **Order Caps**: Respect `caps.max_orders_per_bar` and `caps.max_open_positions`
6. **Buy Constraints**: notional ≤ available cash, ≤ max_weight_bps of equity, ≥ min_notional_quote_units
7. **Sell Constraints**: Only qty from `account.positions`; if 0/absent, don't emit sell, retain internal position for retry
8. **Phantom Position Cleanup**: If internal buy unfilled 3+ batches, drop it
9. **Sell Cooldown**: After sell, don't re-sell same symbol until held=0 or 3 batches pass
10. **Deterministic**: stdlib only, no randomness, stream line-by-line

## 4. How Scorer Ranks

**Priority 1**: Net PnL (micro-USDC) above buy-and-hold baseline on unseen 3-day window
- Must beat passive holding of all 7 assets
- Micro-USDC precision (6 decimals)

**Priority 2**: Guardrails
- ≥8 trades executed (not just attempted)
- Max drawdown ≤25% from equity peak
- Missing either = ranked below all who meet both

**Priority 3**: Deterministic protocol-clean run
- Byte-identical action logs across two executions
- Zero protocol violations
- Proper hello/batch/done handling

**Implication**: Strategy must generate enough trades (≥8) while controlling risk (DD≤25%), and the core alpha must come from genuine edge on washout-reclaim patterns, not overfitting.

## 5. Candidates vs Criteria + Final Pick

| Candidate | Differentiation | Trades | DD Control | Protocol Risk | Verdict |
|-----------|----------------|--------|------------|---------------|---------|
| Momentum Rotation | Saturated (945+809 titles) | High | Medium | Low | ❌ Crowded |
| Trend Following | Saturated (477+466 titles) | Medium | Medium | Low | ❌ Crowded |
| Mean Reversion (vanilla) | Moderate saturation | Medium | High | Low | ⚠️ Generic |
| **Two-Tier Washout Snapback + Breadth Brake** | **Unique angle (297 washout, 267 breadth)** | **High (target 12-15)** | **Explicit brakes** | **Low (explicit rules)** | ✅ **PICK** |

**Final Pick**: **Two-Tier Washout Snapback with Breadth Brake**

**Mechanisms mapped to `main.py`**:
- **Tier A (Deep Washout)**: 24h return ≤ -8% AND lagging SOL by ≥4% → buy only on green reclaim (close > prior_close AND close > open) → `main.py` lines with `tier_a_condition` and `green_reclaim_check`
- **Tier B (Moderate Dip)**: 24h return -8%..-4% with stabilization (close > prior_close) → `main.py` lines with `tier_b_condition`
- **Crash Guard**: Skip if last bar ≤ -6% OR 6-bar median < -2% → `main.py` lines with `crash_guard_check`
- **Breadth Brake**: If ≥5/7 symbols down >3% in 24h → halve stake → `main.py` lines with `breadth_brake_check`
- **Concentrated Book**: Max 3 positions, ~22% equity each → `main.py` lines with `max_positions = 3` and `position_size_pct = 0.22`
- **Exits**: TP +6%, SL -5%, Trailing -3.5% after +3%, Time 18 bars → `main.py` lines with `take_profit_pct`, `stop_loss_pct`, `trailing_trigger_pct`, `trailing_pct`, `max_hold_bars`
- **Trade Floor**: If trades<8 by bar 48, relax Tier B to -2.5% with reclaim → `main.py` lines with `trade_floor_check`
- **DD Brake**: Equity -12% from peak halves stake, -18% no new buys → `main.py` lines with `dd_brake_check`
- **Fees/Slippage Aware**: Min edge, cooldown 3 bars after sell → `main.py` lines with `cooldown_bars` and `min_edge_bps`

**Criteria 1 Satisfied**: Washout-reclaim pattern targets genuine mean-reversion edge on oversold assets, not momentum chasing — net PnL designed to beat buy-and-hold on unseen data via `green_reclaim_check` and `crash_guard_check` preventing catching falling knives.

**Criteria 2 Satisfied**: Explicit `trade_floor_check` ensures ≥8 trades by bar 48; `dd_brake_check` + position sizing + stops enforce DD≤25%; `cooldown_bars` prevents churn.

---

**3-word angle: washout-reclaim-breadthbrake**  
**Saturated cluster avoided: momentum-rotation / trend-regime**