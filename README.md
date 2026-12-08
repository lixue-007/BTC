# BTC Ledger bot — make.fun entry

[![BTC Ledger](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![Rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/lixue-007/BTC/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![Reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/lixue-007/BTC/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

Trading bot for the make.fun bounty **"BTC Ledger: Trade 3 Assets, Keep the
Most BTC"** ($50: 1st $30 / 2nd $14 / 3rd $6, entries close 2026-12-11 20:00
CST, free entry). The bot starts with 1 BTC of paper money and trades ETH,
SOL and RAY against BTC on 15-minute candles, paying a 0.3% fee per trade.
It is scored on the BTC it finishes with times (1 − worst drawdown). Nothing
trades for real.

## Files

- `main.py` — the entry point. Python 3.13, standard library only, no
  network, no randomness. Reads candle lines on stdin, writes one decision
  line per candle on stdout, exits at end of input.
- `STRATEGY.md` — how the bot decides.
- `LICENSE` — MIT.

## Strategy (short)

Slow trend following: buy 30% of holdings (40% on a strong trend) when fast
EMA(16) is above slow EMA(24), 2h momentum is above +0.8% and the price is
above its 12h mean. Sell everything on a 6% trailing stop from the
position's peak value, or on a confirmed trend break. While equity is more
than 3% below its peak, buy size is cut to 20%. No dip-buying (tested,
removed — it lost money). Full write-up: `STRATEGY.md`.

## Run it

```sh
python3 main.py < candles.jsonl > decisions.jsonl
```

One JSON candle line in per asset per step (`{"asset":"ETH","t":…,"open":"…",
"high":"…","low":"…","close":"…","volume":"0"}`, prices as integer strings
in pBTC), one decision line out (`{"action":"hold"}` or
`{"action":"buy","pct":30}` / `{"action":"sell","pct":100}`).

## Backtest (own replay simulator, exact integer ledger)

| Test | Final BTC | Max DD | Score |
|---|---|---|---|
| Practice window Dec 1–4 2026 (official kit data) | 1.0638 | 1.78% | **1.0448** |
| Out-of-sample Nov 20–30 (Binance US ETH/SOL) | 1.044 | 1.9% | **1.0241** |
| Rolling 3-day windows, Nov 1–30 (19 windows) | mean score 0.9958, worst 0.9645 | | |

References on the practice window: hold = 1.0000 (no trade, no prize);
buy-and-hold ETH = 1.0689 / SOL = 1.0261 / RAY = 1.0404; the kit's momentum
baseline = 0.6209.

The bot was verified deterministic (two runs, byte-identical decisions),
runs the 288-step practice window in ~0.06 s (limit 300 s), and makes no
rejected orders. It is a free lottery ticket with capped downside, not a
reliable income: the final window's regime is unknown.
