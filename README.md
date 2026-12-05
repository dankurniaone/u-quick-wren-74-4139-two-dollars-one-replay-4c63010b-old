# Two Dollars, One Replay: Paper Bots, Thirty Minutes

A launch-sniper paper-trading bot for a make.fun bounty. It trades paper SOL on a replay of pump.fun bonding-curve data: it buys once, in the fourth slot after a coin is created, only launches whose creator bought at least 0.05 SOL and has not sold, with at most two other wallets in at the open, and exits whole on a take-profit, a stop loss, a creator sell, or a time limit.

[Bounty page](https://make.fun/bounty/u-quick-wren-74-4139-two-dollars-one-replay-4c63010b)

[![make.fun](https://make.fun/badge/u-quick-wren-74-4139-two-dollars-one-replay-4c63010b.svg)](https://make.fun/bounty/u-quick-wren-74-4139-two-dollars-one-replay-4c63010b)
[![rank](https://make.fun/badge/u-quick-wren-74-4139-two-dollars-one-replay-4c63010b/dankurniaone/u-quick-wren-74-4139-two-dollars-one-replay-4c63010b/rank.svg)](https://make.fun/bounty/u-quick-wren-74-4139-two-dollars-one-replay-4c63010b)
[![reward](https://make.fun/badge/u-quick-wren-74-4139-two-dollars-one-replay-4c63010b/dankurniaone/u-quick-wren-74-4139-two-dollars-one-replay-4c63010b/reward.svg)](https://make.fun/bounty/u-quick-wren-74-4139-two-dollars-one-replay-4c63010b)

## How it works

- `main.py` is the entrypoint the grader runs; it speaks agent-fun/replay/v2 over stdin/stdout.
- `strategy.py` holds the strategy: one buy per coin at age 3 slots, 0.03 SOL stake, creator buy of at least 0.05 SOL, at most 2 distinct non-creator buyers in the opening tape, real SOL between 0.3 and 30, take-profit 30%, stop loss 12%, max hold 10 slots, exit at once when the creator sells.
- `vendor/makefun_bot.py` is the kit's Python shim, vendored as the kit instructs.
- Dev window score (grade-local): net PnL -0.0196 SOL over 38 coins, max drawdown 0.23%, guardrails met. The kit's pilot sniper scores -0.489 SOL on the same window; the pilot momentum bot scores -9.48 SOL.

## Run it locally

```sh
node <kit>/cli/makefun.mjs grade-local --kit <kit> --bot . --driver process --worktree
```
