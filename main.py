# BTC Ledger bot — make.fun "BTC Ledger: Trade 3 Assets, Keep the Most BTC"
#
# Entry point: main.py at the repository root, Python 3.13, standard library only.
# The grader runs `python3 -P -s /bot/main.py` with the repo mounted at /bot.
#
# Protocol (agent-fun/btc-ledger/v1), one JSON object per line each way:
#   In:  {"asset":"ETH","t":<close ms>,"open":"…","high":"…","low":"…","close":"…","volume":"0"}
#        Prices are decimal integer strings in pBTC (10^-12 BTC) per whole unit.
#        One line per asset per 15-minute step, in the order ETH, SOL, RAY.
#   Out: {"action":"hold"} | {"action":"buy","pct":N} | {"action":"sell","pct":N}
#        N is a whole number from 20 to 100 (percent of total holdings).
#   Read lines until end of input, then exit. No greeting, nothing after the last line.
#
# Strategy (see STRATEGY.md for the full write-up and backtest numbers):
#   Slow trend following. Buy when the fast EMA is above the slow EMA, the
#   2h momentum is clearly positive and the price sits above its 12h mean;
#   size 30% of total holdings (40% on a strong trend). Exit on a 6%
#   trailing stop from the position's peak value, or on a confirmed trend
#   break (slow EMA cross down plus 4h momentum negative). A mean-reversion
#   dip-buy leg was built and backtested, then removed: on the practice
#   window and on out-of-sample data it lost money, so it stays out.
#   Drawdown control: no hard freeze (a freeze cannot repair a drawdown that
#   is already recorded, only new gains can); while equity is more than 3%
#   below its peak, buy size is cut to 20%.
#   All money math is exact integer pBTC; floats are used only for indicator
#   ratios, never for money. Fully deterministic: no random, no clock, no
#   network, no dict-order dependence.
#
# What it keeps of the ledger, only as far as its own decisions need:
#   - An order decided on an asset's line fills at the open of that asset's
#     next candle (the next step, t + 15 minutes). When the asset's next line
#     closes at exactly t + 15 minutes the order filled; when the next line is
#     later (the asset had no candle at the next step) the order was rejected
#     and nothing changed. An order on the last step never fills.
#   - Buy N spends floor(E * N / 100) pBTC, E = total holdings (BTC balance
#     plus every position at its latest close). It fills at the next open with
#     a 0.3% fee: qty = floor(floor(spend * 9970 / 10000) * 10^12 / open).
#     The BTC balance falls by the spend at the fill, not before; until the buy
#     fills, its BTC still counts in total holdings. A buy is rejected when the
#     spend is more than the BTC balance less the spend of other buys still
#     waiting to fill, so this bot never commits more than its free balance.
#   - Sell 100 sells the whole position at the next open with a 0.3% fee:
#     proceeds = floor(value(qty, open) * 9970 / 10000).
#   - Total holdings E is the BTC balance plus every position valued at its
#     latest close, with no fee, as of the line being answered.

import json
import sys

STEP_MS = 15 * 60_000
ASSETS = ("ETH", "SOL", "RAY")
START_PBTC = 1_000_000_000_000  # 1.0 BTC in pBTC
FEE_NUM = 9970                 # 0.3% fee: keep 9970/10000
SCALE = 10 ** 12

# --- Strategy parameters (tuned by backtest; see dev/backtest.md) ---
FAST_SPAN = 16       # fast EMA span (candles, 4h)
SLOW_SPAN = 24       # slow EMA span (candles, 6h)
ZSMA = 48            # SMA window for the regime filter (candles, 12h)
MOM_N = 8            # momentum lookback for entries (candles, 2h)
MOM_N2 = 16          # momentum lookback for trend exits (candles, 4h)
MOM_BUY = 0.008      # trend buy only if 2h momentum above this (+0.8%)
MOM_SELL = -0.003    # trend exit only if 4h momentum below this (-0.3%)
BUY_PCT = 30         # default buy size (% of total holdings)
STRONG_PCT = 40      # buy size on a strong trend (fast/slow > 1.01)
TRAIL_PCT = 0.06     # trailing stop: sell if value < peak value * (1 - TRAIL_PCT)
DD_SCALE = 0.97      # below peak * DD_SCALE, buy size is cut to 20%
COOLDOWN = 2         # steps to wait before rebuying an asset just sold

HOLD = {"action": "hold"}


def value_pbtc(qty, price):
    """value(q, p) = floor(q * p / 10^12), in pBTC."""
    return (qty * price) // SCALE


class AssetState:
    """Per-asset view: price history, indicators, position, pending order."""

    def __init__(self):
        self.closes = []          # close prices (int pBTC), oldest first
        self.ema_fast = None      # float
        self.ema_slow = None      # float
        self.held_qty = 0         # position in 10^-12 units
        self.peak_value = 0       # highest pBTC value of the position since entry
        self.pending = None       # None or dict(side, t, spend, qty)
        self.last_close = None    # latest close seen (int pBTC)
        self.lines_seen = 0
        self.last_sell_line = -10 ** 9

    def update_indicators(self, close):
        """Feed one close (int pBTC); update EMA state. Floats only."""
        self.closes.append(close)
        self.last_close = close
        f = float(close)
        af = 2.0 / (FAST_SPAN + 1)
        as_ = 2.0 / (SLOW_SPAN + 1)
        self.ema_fast = f if self.ema_fast is None else self.ema_fast + af * (f - self.ema_fast)
        self.ema_slow = f if self.ema_slow is None else self.ema_slow + as_ * (f - self.ema_slow)

    def sma(self):
        """SMA(ZSMA) of closes; None until ZSMA closes."""
        if len(self.closes) < ZSMA:
            return None
        return sum(self.closes[-ZSMA:]) / ZSMA

    def momentum(self, n):
        """close / close[n] - 1; None until n + 1 closes."""
        if len(self.closes) <= n:
            return None
        return float(self.closes[-1]) / float(self.closes[-1 - n]) - 1.0


class Bot:
    def __init__(self):
        self.views = {a: AssetState() for a in ASSETS}
        self.balance = START_PBTC   # BTC balance in pBTC
        self.pending_spend = 0      # pBTC reserved by buys waiting to fill
        self.peak = START_PBTC      # running peak of total holdings

    def total_holdings(self):
        """E = BTC balance + every position at its latest close (no fee)."""
        total = self.balance
        for a in ASSETS:
            v = self.views[a]
            if v.held_qty and v.last_close is not None:
                total += value_pbtc(v.held_qty, v.last_close)
        return total

    def apply_pending(self, asset, t, open_):
        """A pending order fills at this line's open when this is the very next
        step (t == pending_t + STEP_MS); otherwise it was rejected."""
        v = self.views[asset]
        p = v.pending
        v.pending = None
        if p is None:
            return
        if t != p["t"] + STEP_MS:
            # Rejected (asset had no candle at the next step): release the reserve.
            if p["side"] == "buy":
                self.pending_spend -= p["spend"]
            return
        if p["side"] == "buy":
            self.pending_spend -= p["spend"]
            qty = (p["spend"] * FEE_NUM // 10000) * SCALE // open_
            if qty <= 0:
                return  # rejected at the fill (zero quantity), takes no BTC
            self.balance -= p["spend"]
            v.held_qty += qty
            v.peak_value = value_pbtc(v.held_qty, open_)
        else:  # sell fills at the next open with the 0.3% fee
            proceeds = value_pbtc(p["qty"], open_) * FEE_NUM // 10000
            self.balance += proceeds
            v.held_qty -= p["qty"]
            if v.held_qty <= 0:
                v.held_qty = 0
                v.peak_value = 0

    def decide(self, line):
        """The decision for one candle line. Returns {"action": ...}."""
        try:
            c = json.loads(line)
        except (ValueError, RecursionError):
            return HOLD
        if not isinstance(c, dict):
            return HOLD
        asset, t, open_, close = c.get("asset"), c.get("t"), c.get("open"), c.get("close")
        if asset not in self.views or type(t) is not int:
            return HOLD
        if not (isinstance(open_, str) and open_.isascii() and open_.isdigit()
                and isinstance(close, str) and close.isascii() and close.isdigit()):
            return HOLD
        if len(open_) > 20 or len(close) > 20:
            return HOLD
        o, k = int(open_), int(close)
        if o <= 0 or k <= 0:
            return HOLD

        v = self.views[asset]
        # The order decided on this asset's previous line filled at this open.
        self.apply_pending(asset, t, o)
        v.update_indicators(k)
        v.lines_seen += 1

        # Total holdings and the running peak.
        total = self.total_holdings()
        if total > self.peak:
            self.peak = total

        # Warmup: no trades until the slow indicators exist for this asset.
        if len(v.closes) < ZSMA:
            return HOLD

        sma = v.sma()
        mom = v.momentum(MOM_N)
        mom2 = v.momentum(MOM_N2)
        trend_up = v.ema_fast > v.ema_slow * 1.002
        trend_down = v.ema_fast < v.ema_slow * 0.997

        if v.held_qty > 0:
            # --- Exits (sell 100% of the position) ---
            pos_value = value_pbtc(v.held_qty, k)
            if pos_value > v.peak_value:
                v.peak_value = pos_value
            trail_hit = pos_value < v.peak_value * (1.0 - TRAIL_PCT)
            trend_exit = (trend_down and mom2 is not None and mom2 < MOM_SELL)
            if trail_hit or trend_exit:
                v.pending = {"side": "sell", "t": t, "qty": v.held_qty}
                v.last_sell_line = v.lines_seen
                return {"action": "sell", "pct": 100}
            return HOLD

        # --- Entries (not holding this asset) ---
        if v.lines_seen - v.last_sell_line <= COOLDOWN:
            return HOLD  # cooldown after a sell: avoid whipsaw re-entry
        if v.pending is not None:
            return HOLD  # never stack orders on one asset

        pct = None
        strong = v.ema_fast > v.ema_slow * 1.01
        if (trend_up and mom is not None and mom > MOM_BUY
                and sma is not None and k > sma):
            pct = STRONG_PCT if strong else BUY_PCT
        if pct is None:
            return HOLD

        # In a drawdown, trade smaller instead of freezing: a freeze cannot
        # repair a drawdown that is already recorded, only new gains can.
        if total < self.peak * DD_SCALE:
            pct = max(20, pct // 2)

        # Affordability: never commit more than the free BTC balance.
        spend = total * pct // 100
        free = self.balance - self.pending_spend
        if spend > free:
            pct = free * 100 // total
            if pct < 20:
                return HOLD
            spend = total * pct // 100
        v.pending = {"side": "buy", "t": t, "spend": spend}
        self.pending_spend += spend
        return {"action": "buy", "pct": pct}


BOT = Bot()


def main():
    """Answer every line on stdin with one decision line on stdout, flushed at
    once, until end of input."""
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(BOT.decide(line), separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
