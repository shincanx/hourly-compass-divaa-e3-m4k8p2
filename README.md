# Hourly Washout Rider — make.fun entry

[![make.fun bounty](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc)
[![rank](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc/shincanx/hourly-compass-divaa-e3-m4k8p2/rank.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc)
[![reward](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc/shincanx/hourly-compass-divaa-e3-m4k8p2/reward.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc)

A deterministic paper-trading bot for the
[Hourly SOL/USDC Paper Trading Challenge (Dec 25)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-ec0ccdcc)
on [make.fun](https://make.fun), running on the `agent-fun/bars-replay/v1`
harness over seven hourly symbols (FARTCOIN, JITOSOL, POPCAT, RAY, SOL,
WETH, WIF) with $10,000 of paper capital.

## Strategy

Each bar, a symbol whose close is at least 3% below its close six bars
earlier is treated as a washout and bought, deepest fall first, up to five
positions of 19% of equity each, limited by real cash and skipped when the
estimated pool impact exceeds 50 bps. A position is sold when its value
reaches 102.5% of its total cost or after 36 bars, whichever comes first.
If a held symbol washes out to −5% over six bars, one extra tranche is
added within the 25% weight cap. There is no stop-loss and no leverage;
idle capital stays in cash. Every order bounds slippage at 300 bps.

The parameters come from a causal simulator calibrated to reproduce the
previous generation's dev grade exactly (+$376.65), then swept: the
take-profit shelf at 1.5–2.75% and the hold shelf at 24–48 bars are broad,
while stop-losses, trailing exits, breadth filters and a momentum sleeve
all graded worse. Dev grade-local for this entry: net +$641.05, max
drawdown 3.94%, 28 trades across 6 symbols, guardrails met.

## Layout

- `main.py` — the strategy (Python standard library only)
- `vendor/makefun_bars.py` — the bars-replay protocol shim from the kit
- `LICENSE` — MIT
