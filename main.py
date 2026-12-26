"""Washout dip-rider for the Solana 1H paper sprint (bars-replay/v1).

Paper trading only. Causal: every decision uses closes seen so far.
Mechanism: stay mostly in cash while the tape falls, buy deep washouts
(price far below its 24h high, RSI washed out, short-term bounce or an
extreme washout), size by washout depth under the 25% weight cap, and
harvest on a volatility-scaled take-profit, an RSI recovery, a reclaim
of the 24h high, a stop, or a maximum hold. Breadth (share of symbols
up over 24h) scales gross exposure; an equity drawdown brake halves
new risk. A late forced basket guarantees the minimum trade count if
no washout ever appears. Deterministic: no clock, no randomness.
"""

import os
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

HIST = {}
ENTRY = {}
COOLDOWN = {}
STATE = {"age": -1, "peak": 0, "orders": 0}


def features(symbol):
    hist = HIST[symbol]
    close = hist[-1]

    def ret(k):
        return close / hist[-1 - k] - 1.0 if len(hist) > k else 0.0

    rets = [hist[j] / hist[j - 1] - 1.0 for j in range(max(1, len(hist) - 24), len(hist))]
    vol = statistics.pstdev(rets) if len(rets) > 2 else 0.008
    vol = max(vol, 0.002)
    drawdown = close / max(hist[-24:]) - 1.0
    moves = [hist[j] / hist[j - 1] - 1.0 for j in range(max(1, len(hist) - 14), len(hist))]
    gain = sum(x for x in moves if x > 0)
    loss = -sum(x for x in moves if x < 0)
    if gain + loss == 0:
        rsi = 50.0
    elif loss == 0:
        rsi = 100.0
    else:
        rsi = 100.0 - 100.0 / (1.0 + gain / loss)
    return {
        "close": close,
        "ret3": ret(3),
        "ret6": ret(6),
        "ret12": ret(12),
        "ret24": ret(24),
        "vol": vol,
        "dd": drawdown,
        "rsi": rsi,
    }


def on_batch(state, batch):
    symbols = [s["symbol"] for s in state.hello["symbols"]]
    for bar in batch["bars"]:
        HIST.setdefault(bar["symbol"], []).append(int(bar["c"]))
    if state.warming_up:
        return []
    STATE["age"] += 1
    age = STATE["age"]
    equity = state.equity
    STATE["peak"] = max(STATE["peak"], equity)
    feat = {s: features(s) for s in symbols if s in HIST and HIST[s]}
    if not feat:
        return []
    lookback = "ret24" if age >= 24 else "ret6"
    breadth = sum(1 for s in feat if feat[s][lookback] > 0) / len(feat)
    if breadth >= 0.65:
        gross_cap = 0.95
    elif breadth >= 0.40:
        gross_cap = 0.85
    else:
        gross_cap = 0.70
    market24 = sum(feat[s]["ret24"] for s in feat) / len(feat)
    if STATE["peak"] and equity < STATE["peak"] * 0.93:
        gross_cap *= 0.6

    orders = []
    selling = set()
    for symbol in symbols:
        held = state.positions.get(symbol)
        if not held or symbol not in feat:
            continue
        value = state.value(symbol, held.qty)
        if value < 10_000_000:
            continue
        f = feat[symbol]
        entry = ENTRY.get(symbol, {"px": f["close"], "age": age, "kind": "dip"})
        pnl = f["close"] / entry["px"] - 1.0
        held_bars = age - entry["age"]
        if entry.get("kind") == "core":
            # Momentum core: let it run, leave on regime break or stop.
            exit_now = pnl <= -0.035 or held_bars >= 36 or (breadth < 0.40 and pnl > 0)
        else:
            take_profit = 0.030 + 1.0 * f["vol"]
            exit_now = (
                pnl >= take_profit
                or pnl <= -0.040
                or held_bars >= 20
                or (f["rsi"] > 62 and pnl > 0.003)
                or (f["dd"] > -0.004 and pnl > 0.005)
            )
        if exit_now:
            orders.append(
                {"side": "sell", "symbol": symbol, "qty": held.qty, "max_slippage_bps": 400}
            )
            selling.add(symbol)
            COOLDOWN[symbol] = age + 5

    invested = sum(
        state.value(s, state.positions[s].qty)
        for s in state.positions
        if s not in selling
    )
    candidates = []
    for symbol in symbols:
        if symbol not in feat or symbol in selling:
            continue
        held = state.positions.get(symbol)
        if held and state.value(symbol, held.qty) >= 10_000_000:
            continue
        if age < COOLDOWN.get(symbol, -1):
            continue
        f = feat[symbol]
        wash = -f["dd"]
        if wash < 0.07 and f["rsi"] > 32:
            continue
        if f["ret3"] <= 0 and wash < 0.085:
            continue
        if f["ret6"] < -0.04:
            continue
        score = wash / max(f["vol"], 0.004) + max(0.0, 40.0 - f["rsi"]) / 20.0 + f["ret3"] * 30.0
        candidates.append((-score, symbol, wash))
    candidates.sort()

    cash = state.cash
    # Second slice: a held dip that washed out much deeper gets one
    # smaller add under the weight cap instead of a fresh correlated buy.
    for symbol in symbols:
        held = state.positions.get(symbol)
        entry = ENTRY.get(symbol)
        if not held or not entry or entry.get("kind") != "dip" or entry.get("added"):
            continue
        if symbol in selling or symbol not in feat:
            continue
        f = feat[symbol]
        if f["close"] / entry["px"] - 1.0 <= -0.03 and -f["dd"] >= 0.085 and f["ret6"] > -0.03:
            amount = int(min(0.10 * equity, cash * 0.9, state.weight_room(symbol)))
            if amount >= 100_000_000:
                orders.append(
                    {
                        "side": "buy",
                        "symbol": symbol,
                        "notional_quote_units": amount,
                        "max_slippage_bps": 250,
                    }
                )
                entry["added"] = True
                invested += amount
                cash -= amount
    for _, symbol, wash in candidates[:2]:
        size_frac = 0.25 if wash >= 0.085 else 0.20
        room = gross_cap * equity - invested
        amount = int(min(size_frac * equity, room, cash * 0.98, state.weight_room(symbol)))
        if amount < 300_000_000:
            continue
        impact = state.impact_bps(symbol, amount)
        if impact is not None and impact > 60:
            amount = amount * 60 // max(impact, 1)
        if amount < 100_000_000:
            continue
        orders.append(
            {
                "side": "buy",
                "symbol": symbol,
                "notional_quote_units": amount,
                "max_slippage_bps": 250,
            }
        )
        ENTRY[symbol] = {"px": feat[symbol]["close"], "age": age, "kind": "dip"}
        invested += amount
        cash -= amount

    # Bull core: only on a confirmed broad advance (breadth and market
    # 24h return both strong), buy momentum leaders so a rising unseen
    # window is not missed while waiting for washouts that never come.
    if breadth >= 5 / 7 and market24 > 0.015 and invested < 0.40 * equity:
        leaders = sorted(
            feat, key=lambda s: -(feat[s]["ret12"] + feat[s]["ret24"])
        )[:3]
        for symbol in leaders:
            if symbol in selling or feat[symbol]["ret24"] <= 0:
                continue
            held = state.positions.get(symbol)
            if held and state.value(symbol, held.qty) >= 10_000_000:
                continue
            amount = int(min(0.20 * equity, cash * 0.9, state.weight_room(symbol)))
            if amount < 100_000_000:
                continue
            orders.append(
                {
                    "side": "buy",
                    "symbol": symbol,
                    "notional_quote_units": amount,
                    "max_slippage_bps": 250,
                }
            )
            ENTRY[symbol] = {"px": feat[symbol]["close"], "age": age, "kind": "core"}
            invested += amount
            cash -= amount

    # Minimum-trade insurance: if washouts never came, buy a small
    # momentum basket once; the normal exit rules then rotate it out.
    if age == 30 and STATE["orders"] + len(orders) < 8:
        leaders = sorted(feat, key=lambda s: -(feat[s]["ret6"] + feat[s]["ret12"]))[:4]
        for symbol in leaders:
            if symbol in selling:
                continue
            held = state.positions.get(symbol)
            if held and state.value(symbol, held.qty) >= 10_000_000:
                continue
            amount = int(min(0.10 * equity, cash * 0.9, state.weight_room(symbol)))
            if amount < 100_000_000:
                continue
            orders.append(
                {
                    "side": "buy",
                    "symbol": symbol,
                    "notional_quote_units": amount,
                    "max_slippage_bps": 250,
                }
            )
            ENTRY[symbol] = {"px": feat[symbol]["close"], "age": age}
            cash -= amount

    STATE["orders"] += len(orders)
    return orders[:16]


makefun_bars.run(on_batch)
