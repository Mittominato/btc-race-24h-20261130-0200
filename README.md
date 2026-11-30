# Drift Rider 24h — BTC trading bot

[![make.fun · btc-race-24h-20261130-0200](https://make.fun/badge/btc-race-24h-20261130-0200.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)
[![rank](https://make.fun/badge/btc-race-24h-20261130-0200/Mittominato/btc-race-24h-20261130-0200/rank.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)
[![reward](https://make.fun/badge/btc-race-24h-20261130-0200/Mittominato/btc-race-24h-20261130-0200/reward.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)

Entry for [Race a BTC trading bot live for 24 hours](https://make.fun/c/btc-race-24h-20261130-0200)
(`btc-race-24h-20261130-0200`): a bot that trades Coinbase Wrapped BTC
(cbBTC) against USDC on 1-minute Orca Whirlpool bars, starting with $1,000
of paper money. It races only if its dev grade made money, and it ranks by
net PnL on the 24-hour race window, needing at least 1 trade and a maximum
drawdown of 25% or less.

## Strategy: half drift, one patient swing

A round trip costs about 26 bps on a full-size ticket (4 bps fee + 2 bps
modelled slippage + ~7 bps of pool impact per leg), while 1-minute returns
move only ~7 bps in a standard deviation. Every mean-reversion and momentum
scalp backtested on the frozen dev window lost money — there is no >26 bps
edge per round trip at 1-minute horizons in this data. The dev window is
nearly flat overall (+0.15%, buy-and-hold nets -$2.77 after fees) but swings
hard inside: -1.68% over hours 8-12, then +1.56% over hours 12-16. So:

- **Core (50%):** bought on the first tradable bar and held to the end,
  riding whatever drift the window has.
- **Sleeve (50%):** buys only when the close has fallen 0.80% below the
  trailing 4-hour high — a real multi-hour dip, not 1-minute noise — then
  sells half at +2.00% over its entry close and lets the other half run
  behind a 1.20% trailing stop under its post-entry high (hard stop 1.50%
  under entry). After a sleeve exit it re-arms only once the close has
  recovered halfway back toward the trailing high, so it cannot buy the
  same falling knife twice. No new sleeve buys in the last hour.

## Local grade (dev window, 1,440 bars)

Backtested with a local replica of the engine's fill model, validated
against the kit's own `grade-local` on buy-and-hold and momentum to the
last quote unit. Verified with the kit's own `grade-local --driver process`
on the worktree,
three runs, byte-identical action logs
(`04a8090ac7ba083000ce3b39610578e27cd9aa77571c6631e1e9060ea5c50496`) and
identical result hashes — deterministic. (Only note: the local grader's
own Node is v24.22.1 vs the server's v26.13.1; that moves `result_sha256`,
not the entry's score — the entry runs in the pinned python3.13 image on
the server.)

| | dev window |
|---|---|
| Net PnL | **+$8.406324** |
| Trades | 4 |
| Max drawdown | 1.7641530% |
| Fees | $0.803524 |
| Win rate | 1.000000000 |

Baselines on the same dev window (kit `grade-local`): buy-and-hold
-$2.77 (1 trade, maxDD 2.78%), momentum -$3.26, ema-cross -$86.30,
rsi-bollinger -$48.08, adx-momentum -$22.29, hold-cash $0.00 (0 trades).

## How it runs

- `main.py` — the bot (Python 3.13, standard library only; the kit's SDK
  shim is vendored unchanged under `vendor/`). Every decision is integer
  math in basis points over the bars the harness sent: no clock, no
  network, no randomness, no files outside the repository — two runs on
  the same data answer byte for byte the same.
- One position, long only, at most one order per reply, max slippage
  10,000 bps on every order (fills land ~7-9 bps from the close at these
  sizes, so the cap never binds).

## License

MIT — see [LICENSE](LICENSE).
