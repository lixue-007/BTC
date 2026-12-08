# STRATEGY.md — BTC Ledger bot

## The idea in one line

Slow trend following on BTC-quoted altcoins: buy a confirmed uptrend, size by
strength, and let a wide trailing stop do the selling. Trade rarely, because
every trade pays 0.3% and the score multiplies the final BTC by
(1 − worst drawdown).

## What the bot decides, candle by candle

Each 15-minute step sends one line per asset (ETH, SOL, RAY, in that order).
The bot answers each line with `hold`, or `buy` / `sell` with a whole-number
percent of total holdings (20–100). It keeps its own books in exact integer
pBTC: BTC balance, each position's quantity, pending orders (an order fills at
the next candle's open), and total holdings E = balance + positions at their
latest closes.

### Entry — buy 30% (40% on a strong trend)

All three must hold, and the asset must not already be held:

1. **Trend:** fast EMA(16) above slow EMA(24) by more than 0.2%.
2. **Momentum:** the close is more than 0.8% above the close 8 candles (2h) ago.
3. **Regime:** the close is above its 48-candle (12h) simple moving average.

No buy within 2 steps after selling the same asset (whipsaw cooldown), and
never more than the free BTC balance allows.

### Exit — sell 100% of the position

Either of these:

1. **Trailing stop:** the position's value falls more than 6% below its peak
   value since entry.
2. **Confirmed trend break:** fast EMA below slow EMA by more than 0.3% **and**
   the 16-candle (4h) momentum is below −0.3%.

### Drawdown control

No hard freeze. The score is final BTC × (1 − worst drawdown), and a freeze
cannot repair a drawdown that is already recorded — only new gains can. So
while equity is more than 3% below its peak, buy size is cut to 20% instead
of stopping trading altogether. (An earlier version blocked all buys below a
2% drawdown; it deadlocked — the bot sat in cash for two days while the
market rallied — and was removed.)

### What was tried and removed

A mean-reversion dip-buy leg (buy when the z-score is below −1.8 and RSI
below 35 on a stabilizing uptick) was built and backtested. It lost money on
the practice window and on out-of-sample data, so it was removed. The
submitted bot is trend-only.

## Backtest summary (own replay simulator, exact integer ledger)

| Test | Final BTC | Max DD | Score | Trades |
|---|---|---|---|---|
| Practice window, Dec 1–4 2026 (official kit data, 288 steps) | 1.0638 | 1.78% | **1.0448** | 3 buys, 0 sells |
| Out-of-sample, Binance US ETH/SOL, Nov 20–30 (960 steps) | 1.044 | 1.9% | **1.0241** | 3 |
| Rolling 3-day windows, Nov 1–30 (19 windows, ETH/SOL) | mean 0.9958 | worst 0.9645 | 10/19 below 1.0 | 0–5 |

References on the practice window: hold-everything scores 1.0000 (but makes
no trade, so it takes no prize); buy-and-hold ETH 100% scores 1.0689, SOL
1.0261, RAY 1.0404; the kit's momentum baseline scores 0.6209 (220 round
trips churned away by fees).

Honest read: in altcoin-up regimes the bot scores ~1.02–1.05; in
altcoin-down regimes ~0.96–1.00, with a much smaller worst case than
buy-and-hold (0.96 vs 0.90). The final window (Dec 11–14) is a single draw
whose regime is unknown — this is a free lottery ticket with capped downside,
not a reliable income.

Full numbers, tuning history and method: `dev/backtest.md` in the workspace
(not part of the submitted repository).
