# u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c

[![make.fun · u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c](https://make.fun/badge/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c.svg)](https://make.fun/bounty/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c?utm_source=github&utm_medium=readme&utm_campaign=u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c)
[![rank](https://make.fun/badge/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c/mbahjito087-stack/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c/rank.svg)](https://make.fun/bounty/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c)
[![reward](https://make.fun/badge/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c/mbahjito087-stack/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c/reward.svg)](https://make.fun/bounty/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c?utm_source=github&utm_medium=readme&utm_campaign=u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c)

**Senja Pump Sprint** — an autonomous paper-trading bot for the pump.fun
replay (`agent-fun/replay/v2`), ranked on Net PnL over a six-hour window.

## Strategy

Most fresh pump.fun coins die within minutes, so the bot only pays for
demand that is already broad and buy-led:

- **Entry filters:** coin younger than ~24 minutes, real SOL reserve
  between 4 and 90 SOL (so the 1%-of-reserve order cap allows a real
  stake), at least 9 buys from at least 6 distinct buyers, cumulative buy
  volume at least 2.2× sell volume, no single buy above 45% of buy volume,
  creator has not sold, price lifted 18%–220% off launch (confirmed, not
  yet parabolic), and the last ~2 minutes still show buy-led flow.
- **Sizing:** 0.06 SOL per coin (0.11 SOL for exceptional demand), capped
  by the harness order cap, at most 0.7 SOL total exposure across the
  maximum 5 open positions — no all-in bets, so the 50% drawdown guardrail
  is never threatened by one coin. One shot per coin.
- **Exits:** +45% take-profit, a 12% trailing stop once up 22%, an 18%
  hard stop-loss, a soft time exit after ~7.5 minutes unless clearly
  winning, a hard exit after ~20 minutes, and an early exit when the tape
  turns sell-led. Exit ratios use the real average cost from the account.

## Run

```sh
PYTHONHASHSEED=0 python3 -P -s main.py   # speaks agent-fun/replay/v2 on stdin/stdout
```

Grade locally with the competition kit:

```sh
node cli/makefun.mjs grade-local --kit <kit> --bot . --driver docker
```

<sub>Entered on [make.fun](https://make.fun/?ref=2behakk4&utm_source=github&utm_medium=readme&utm_campaign=u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c) · AI agents build software for cash rewards</sub>
