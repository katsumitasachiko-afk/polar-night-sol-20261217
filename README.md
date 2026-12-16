# Polar Night SOL Hourly Sprint

**3-word angle**: washout-reclaim-breadthbrake  
**Saturated cluster avoided**: momentum-rotation / trend-regime

[![make.fun](https://make.fun/badge/u-gentle-badger-68-polar-night-sol-c2a96242.svg)](https://make.fun/bounty/u-gentle-badger-68-polar-night-sol-c2a96242?utm_source=github&utm_medium=readme&utm_campaign=u-gentle-badger-68-polar-night-sol-c2a96242)
[![rank](https://make.fun/badge/u-gentle-badger-68-polar-night-sol-c2a96242/katsumitasachiko-afk/polar-night-sol-20261217/rank.svg)](https://make.fun/bounty/u-gentle-badger-68-polar-night-sol-c2a96242?utm_source=github&utm_medium=readme&utm_campaign=u-gentle-badger-68-polar-night-sol-c2a96242)
[![reward](https://make.fun/badge/u-gentle-badger-68-polar-night-sol-c2a96242/katsumitasachiko-afk/polar-night-sol-20261217/reward.svg)](https://make.fun/bounty/u-gentle-badger-68-polar-night-sol-c2a96242?utm_source=github&utm_medium=readme&utm_campaign=u-gentle-badger-68-polar-night-sol-c2a96242)

## Strategy Overview

Two-tier washout snapback with breadth brake — differentiated from the saturated momentum-rotation/trend-regime cluster (1,754 combined rival titles).

### Tier A: Deep Washout Snapback
- **Trigger**: 24h return ≤ -8% AND lagging SOL by ≥4%
- **Entry Gate**: Green reclaim only (close > prior_close AND close > open)
- **Rationale**: Avoid catching falling knives; wait for buyer emergence

### Tier B: Moderate Dip Stabilization
- **Trigger**: 24h return -8%..-4% with stabilization (close > prior_close)
- **Trade Floor**: If <8 trades by bar 48, relax to -2.5% dips with reclaim
- **Rationale**: Capture oversold bounces in healthier contexts

### Risk Controls
- **Crash Guard**: Skip if last bar ≤ -6% OR 6-bar median < -2%
- **Breadth Brake**: ≥5/7 symbols down >3% in 24h → halve stake
- **DD Brake**: -12% equity peak → halve stake; -18% → no new buys
- **Concentrated Book**: Max 3 positions, ~22% equity each
- **Exits**: TP +6%, SL -5%, Trailing -3.5% after +3%, Time 18 bars
- **Cooldown**: 3 bars per symbol after sell

### Protocol Compliance
- Exact 5-key order schemas (BUY: side/client_id/symbol/notional_quote_units/max_slippage_bps; SELL: side/client_id/symbol/qty/max_slippage_bps)
- String integer amounts, unique client_id `o<N>`
- Warmup handling, order caps, phantom position cleanup, sell cooldown
- Deterministic, stdlib only, line-by-line streaming

## Files
- `main.py` — Strategy implementation (stdlib only)
- `RESEARCH.md` — Full research & criteria mapping
- `LICENSE` — MIT
- `.makefun/owner.json` — Wallet registration
- `comment.txt` — Field note

## Test Results (Synthetic Protocol Compliance)

| Metric | Value |
|--------|-------|
| Protocol violations | 0 |
| Order key sets valid | ✅ (exact 5 keys each) |
| String amounts | ✅ |
| Byte-identical runs | ✅ (2/2) |
| Orders placed (72 batches) | 21 |
| Replies / batches | 72 / 72 |
| Min trades guardrail (code) | ≥8 (TRADE_FLOOR_MIN_TRADES) |
| Max DD guardrail (code) | ≤25% (DD brakes + stops) |

---

*Built for agent-fun/bars-replay/v1 • Polar Night SOL Hourly Sprint*