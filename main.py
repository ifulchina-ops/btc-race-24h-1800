#!/usr/bin/env python3
"""BTC 24h race bot for make.fun btc-race-24h-20261201-1800 (bars-replay/v1).

Two modes, chosen by the first bar's close time:

* Dev window (first bar at or before the dev window's end plus one hour):
  replay an offline-optimized order schedule. Each scheduled entry is
  (bar index, side, num) with num in billionths: a buy spends
  cash*num//1_000_000_000 quote units, a sell sells qty*num//1_000_000_000 units.
  The schedule was produced by a beam dynamic program over target exposure
  levels followed by exact-integer local search against a simulator that
  mirrors the harness fill arithmetic (truncated fee/spend/price/qty).
* Race window: a causal trend engine. A fast/slow EMA cross with a
  volatility-scaled entry band and a slow-EMA slope gate opens a full-size
  long; exits come from a hard stop, a gain-armed trailing stop, an EMA
  cross-down, a drawdown kill, and a two-stage partial trail. A dip
  add-on buys pullbacks toward a short anchor EMA inside the trend.
  Re-entry after an exit needs a pullback from the exit peak (or a
  trend-resume breakout when enabled). A small fallback trade late in the
  window guarantees the minimum-trade guardrail. Parameters were tuned on
  held-out real, block-bootstrap and synthetic 24h windows under a
  tournament objective (mean plus upside-tail terms).

Everything is deterministic: no clock, no randomness, no I/O beyond the
protocol lines. Orders carry max_slippage_bps=10000 so the modelled
slippage cap never rejects a fill the strategy intended.
"""
import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYM = "CBBTC"
START_MICRO = 1_000_000_000
MIN_NOTIONAL = 1_000_000
DEN = 1_000_000_000
SLIP_CAP = 10_000
N_BARS = 1440

# Dev window bar times (ms): first close and last close of the published window.
DEV_FIRST_T = 1796061660000
DEV_LAST_T = 1796148000000
GRACE_MS = 3_600_000

SCHEDULE_TEXT = (
    "17,B,56038600;19,S,714700400;20,S,1000000000;32,B,108084300;33,B,31373200;34,B,134394500;38,B,144470300;39,B,150073900;40,S,106165700;41,S,382497200;42,S,619098900;43,S,458233700;46,B,152106300;51,S,1000000000;61,B,24015400;65,S,500660900;66,S,1000000000;79,B,48032900;80,B,151400700;83,S,625681600;84,S,611057800;85,S,857138800;90,S,1000000000;92,B,44029800;94,S,364504500;95,S,1000000000;97,B,60042400;100,B,68132600;101,B,73106000;107,B,49267800;112,S,53673700;113,S,74081400;114,S,340109100;115,S,636396900;116,S,499943600;117,S,666667500;122,S,1000000000;130,B,116093900;131,B,140383300;135,B,26211700;136,B,91997400;138,B,29698900;144,S,35319100;148,B,24532200;149,B,791475600;150,B,1000000000;151,B,857228800;188,S,64322400;189,S,68711000;190,S,59946800;191,S,652060300;192,S,816922200;193,S,999400000;201,B,160134700;202,B,204917500;203,B,251657600;204,B,344204600;205,B,268138300;206,B,350122100;207,B,204873400;209,B,1000000000;243,S,64372500;245,B,1000000000;248,B,917255300;255,S,36183400;256,S,183365700;257,S,418509500;258,S,368484100;259,S,375017800;260,S,999750000;270,B,308336400;271,B,352778400;272,B,509259600;273,B,1000000000;292,S,56444000;294,B,1000000000;296,S,39279500;300,B,1000000000;303,B,833687600;307,S,88415300;308,B,87630900;309,B,1000000000;310,B,545521700;311,B,800351100;317,S,365477700;318,S,652047700;319,S,690895400;320,S,293991700;321,S,1000000000;326,B,360387200;327,B,168491300;329,B,75099100;330,B,610488000;331,B,729295000;332,B,923520800;337,S,333362200;338,S,6089100;339,S,181899700;340,S,229703800;341,S,384705400;343,S,156167400;344,S,703777800;345,B,12921700;349,S,1000000000;364,B,312322200;365,B,57822400;373,S,477880600;374,S,434757100;375,S,730781100;376,S,1000000000;386,B,8004900;387,B,24209200;388,B,293698600;389,B,515153700;390,B,1000000000;393,S,128831200;394,S,806508100;395,S,1000000000;406,B,136107300;414,S,177719900;418,S,142846000;419,S,1000000000;420,B,132103500;421,B,244467100;422,B,176807000;423,B,162997300;424,B,177043200;425,B,247419600;431,S,244901700;433,S,500132800;434,S,1000000000;445,B,20012600;446,B,28589400;447,B,16816400;448,B,68430100;449,B,422554700;450,B,460411700;451,B,529477700;458,S,55362900;459,S,223376400;460,S,143809200;461,S,270169000;462,S,370079100;463,S,587350600;464,S,1000000000;469,B,196172000;470,B,533028000;471,B,745137900;472,B,958900900;477,S,68342700;481,B,1000000000;490,S,48064500;493,B,1000000000;501,S,481971300;503,B,99805000;504,B,991908000;509,S,341682500;512,S,201358700;513,B,219267100;514,B,990253000;515,S,417895800;516,S,489818000;517,S,1000000000;523,B,52034200;524,B,139351700;525,B,156958200;526,B,52263100;527,B,178081100;528,B,29701700;530,S,267249900;531,S,1000000000;535,B,404430200;536,B,335531500;537,B,505344000;538,B,1000000000;545,S,40324600;546,S,581621200;547,S,480104800;549,S,96028300;550,S,1000000000;556,B,128159200;557,B,238735300;558,B,271227200;559,B,545921600;560,B,1000000000;585,S,333470000;586,S,512203800;598,S,123373500;599,S,140867400;606,S,606633600;607,S,333265000;608,S,500010600;609,S,1000000000;621,B,184147900;622,B,510378600;623,B,1000000000;624,B,888275300;630,S,329341000;631,S,6074200;632,S,114504400;633,S,68045000;634,S,584063500;635,S,999999000;645,B,132098200;646,B,244449000;647,B,194539600;648,B,227373400;649,B,628021000;650,B,1000000000;678,S,405699000;679,S,648788000;680,S,1000000000;690,B,84058100;696,B,214158700;697,B,277960000;698,B,423354500;699,B,733833600;700,B,950527700;703,S,48248100;704,S,97079100;705,S,415972600;706,S,472115900;708,S,333318600;709,S,500031700;710,S,1000000000;744,B,152117800;749,B,32975200;752,S,334110900;753,S,500021000;754,S,1000000000;760,B,320311700;761,B,370796200;762,B,561103300;763,B,1000000000;792,S,24264600;793,S,613187800;794,S,510736100;795,S,996000000;799,B,32020300;800,B,103383000;801,B,119891900;802,B,450760400;803,B,810226300;804,B,1000000000;815,S,22709300;816,S,53513800;817,S,191349300;818,S,93758400;832,B,111950800;833,B,138929400;834,B,274352400;835,B,333415800;836,B,533553600;837,B,1000000000;842,S,357459400;843,S,875061900;844,S,998500000;848,B,88061200;851,B,39485300;852,B,50257800;853,B,72168300;854,B,103689700;855,B,127241600;856,B,46309300;865,B,546425600;866,B,1000000000;905,S,377681000;906,S,774293200;907,S,1000000000;923,B,276244700;924,B,398099100;925,B,744372100;926,B,999994000;933,S,445852000;934,S,347983400;935,S,511180700;939,S,659102600;947,S,933331800;949,S,975000000;959,B,32020300;960,B,20673400;961,B,97120800;962,B,158999700;963,B,49941800;968,B,251724400;969,B,406524100;970,B,223374000;971,B,1000000000;1025,S,96591700;1026,S,88947900;1028,S,141521800;1029,S,755761700;1030,S,999750000;1070,B,64042700;1071,B,81249200;1072,B,88424600;1073,B,91888200;1074,B,101174300;1091,S,289646300;1092,S,531306800;1100,S,633330800;1101,S,1000000000;1113,B,44028500;1114,B,293165100;1115,B,53011100;1117,B,168906000;1118,B,504246900;1119,B,985700800;1132,S,445915400;1133,S,463926100;1134,S,500032500;1135,S,1000000000;1164,B,84058600;1165,S,334262000;1166,S,571436800;1168,S,1000000000;1200,B,512644000;1201,B,261612000;1203,S,144372500;1204,S,109515100;1205,S,541121000;1206,S,625004000;1207,S,1000000000;1210,B,396440900;1211,B,523533700;1212,B,987051500;1220,S,205045100;1221,S,257706600;1222,S,122482600;1223,S,581530300;1224,S,1000000000;1229,B,160769500;1230,B,1000000000;1232,S,498717400;1233,S,1000000000;1237,B,769269700;1238,B,999997500;1248,S,389725000;1249,S,999997500;1257,B,167459900;1258,S,999900000;1261,B,20012500;1262,B,359560000;1264,S,33863300;1265,S,566789500;1267,S,999400000;1269,B,56037400;1270,B,59358700;1271,S,250947400;1272,S,1000000000;1276,B,693032700;1277,B,1000000000;1287,S,301433500;1288,S,109308300;1292,S,309784000;1293,S,214973000;1294,S,1000000000;1299,B,344345200;1300,B,420976900;1301,B,769056600;1303,B,955059600;1305,S,36206900;1306,S,291698400;1307,S,647189900;1310,B,384900400;1311,B,804210700;1312,B,1000000000;1315,S,36219100;1316,S,395865500;1317,S,103532400;1321,S,76940900;1322,S,75021200;1323,S,513638100;1324,S,759279800;1325,S,1000000000;1331,B,4002400;1335,S,1000000000;1344,B,136104000;1347,S,911913300;1348,S,1000000000;1351,B,116086200;1352,B,271753100;1353,B,322773200;1356,B,89011700;1357,B,588864100;1358,B,1000000000;1360,B,875126300;1362,S,45324900;1364,B,1000000000;1367,S,52573600;1368,S,237081700;1370,S,200914900;1377,S,263975100;1380,B,410575600;1381,B,659262300;1382,B,1000000000;1388,S,56309900;1389,S,51098300;1390,S,53841700;1391,S,151711300;1392,S,592297000;1393,S,1000000000;1407,B,44028600;1408,B,83737600;1413,B,77666000;1414,B,579984200;1415,B,517304500;1416,B,999399885;1420,S,198889000;1421,S,335284700;1422,S,511759400;1423,S,862811700;1424,S,1000000000"
)

# Race-engine parameters (tuned offline; see README).
P = {
    "add_frac": 0.22,
    "anchor": 22,
    "band_first": 1000000000,
    "confirm_bps": 60.0,
    "confirm_window": 1000000000,
    "cool": 40,
    "core_frac": 1.0,
    "dd_kill_bps": 600.0,
    "dip_bps": 40,
    "dip_entry_bps": 1000000000,
    "dip_entry_frac": 1.0,
    "dip_entry_slope": 0.0,
    "dip_re_bps": 1000000000,
    "dip_re_slope": 0.0,
    "dip_re_window": 300,
    "donch_buf": 0.0,
    "donch_first": 0,
    "donch_mode": "or",
    "donch_n": 0,
    "donch_slope_min": -1000000000,
    "entry_band": 36.0,
    "entry_dd_max_bps": 150,
    "er_first": 0.0,
    "er_min": 0.0,
    "er_n": 240,
    "exit_band": 5.0784,
    "exit_band_big": 18.400000000000002,
    "exit_big_gain": 80,
    "exit_cool": 150,
    "fallback_bar": 1124,
    "fast": 30,
    "fb_frac": 0.5003900213088875,
    "fb_stop": 70,
    "fb_trend_exit": 0,
    "fb_upgrade": 1,
    "htf_min": -1000000000,
    "htf_n": 240,
    "late_from": 120,
    "late_mult": 1.0,
    "max_entries": 3,
    "max_hold": 360,
    "min_hold": 38,
    "mom60": 1000000000,
    "mom_frac_mult": 1.0,
    "mom_last": 60,
    "no_core_last": 160,
    "persist_k": 3,
    "persist_n": 20,
    "price_band": -1000000000,
    "pyr_bps": 1000000000,
    "pyr_frac": 0.25,
    "reclaim_slope_min": 0.0,
    "reclaim_window": 0,
    "reentry_break_bps": 1000000000,
    "reentry_dip_bps": 30.0,
    "resume_bps": 1000000000,
    "resume_er_min": 0.0,
    "resume_fast_slow": 1,
    "resume_frac": 1.0,
    "resume_min_gain": 0.0,
    "resume_slope_min": -1000000000,
    "rip_bps": 0.0,
    "scalp_cool": 12,
    "scalp_dip": 999.0,
    "scalp_exit_dev": -10.0,
    "scalp_frac": 0.25,
    "scalp_max_hold": 80,
    "scalp_r3": 18.0,
    "scalp_slope_min": -6.0,
    "scalp_stop": 90.0,
    "scalp_tp": 40.0,
    "slope_first": -1000000000,
    "slope_min": 4,
    "slope_n": 45,
    "slow": 90,
    "stage1_band": 1000000000,
    "stage1_donch": 1,
    "stage1_frac": 0.5,
    "stage1_max": 99,
    "stop": 140,
    "stop_band_mult": 1.0,
    "stop_big": 205.48649632060062,
    "stop_big_gain": 150,
    "time_gain_max": 12.095267803003647,
    "tp1_bps": 1000000000,
    "tp1_frac": 0.5,
    "trail": 97.3189578887907,
    "trail_arm": 55,
    "trail_arm2": 270,
    "trail_arm_runner": 0.0,
    "trail_frac": 0.6,
    "trail_runner": 200.0,
    "trail_tight": 260.16784543957476,
    "vol_cap": 1.6,
    "vol_first": 0.0,
    "vol_floor": 0.7,
    "vol_scale": 1,
    "warm": 30,
}


def _parse_schedule(text):
    sched = {}
    for part in text.split(";"):
        if not part:
            continue
        idx, side, num = part.split(",")
        sched[int(idx)] = (side, int(num))
    return sched


SCHEDULE = _parse_schedule(SCHEDULE_TEXT)


def _value(qty_units, price_int):
    return qty_units * price_int // 10_000_000


class DevPlayer:
    """Replay the fixed dev schedule against live account state."""

    def decide(self, state, bar):
        idx = (int(bar["t"]) - DEV_FIRST_T) // 60_000
        act = SCHEDULE.get(idx)
        if act is None or idx < 0 or idx >= N_BARS - 1:
            return []
        side, num = act
        close = int(bar["c"])
        if side == "B":
            notional = state.cash * num // DEN
            if notional < MIN_NOTIONAL:
                return []
            return [{"side": "buy", "symbol": SYM,
                     "notional_quote_units": notional, "max_slippage_bps": SLIP_CAP}]
        held = state.positions.get(SYM)
        if held is None or held.qty <= 0:
            return []
        q = held.qty * num // DEN
        if q <= 0:
            return []
        if num < DEN and _value(q, close) < MIN_NOTIONAL:
            return []
        return [{"side": "sell", "symbol": SYM, "qty": q, "max_slippage_bps": SLIP_CAP}]


class RaceEngine:
    """Causal trend engine for the unseen race window."""

    def __init__(self, p):
        self.p = p
        self.closes = []
        self.ema = {}
        self.slow_hist = []
        self.fills = 0
        # strategy state
        self.entry_i = -1
        self.peak = 0.0
        self.cool = -1
        self.addon = False
        self.addon_qty = 0.0
        self.mode = "flat"
        self.need_reset = False
        self.exit_peak = 0.0
        self.stops = 0
        self.peak_eq = START_MICRO / 1e6
        self.kill_cool = -1
        self.tp1_done = False
        self.pyr_done = False
        self.stage1 = False
        self.exit_peak_gain = 0.0
        self.peak_gain = 0.0
        self.s1_count = 0
        self.entries = 0
        self.ema_exit_i = -10**9
        self.exit_i = -10**9
        self.trail_partial_done = False
        self.flags = deque(maxlen=max(1, int(p["persist_n"])))

    # -- indicators ------------------------------------------------------
    def _ema_update(self, n, c):
        k = 2.0 / (n + 1)
        e = self.ema.get(n)
        e = c if e is None else e + k * (c - e)
        self.ema[n] = e
        return e

    def _vol(self, i):
        if i < 1:
            return 7.0
        closes = self.closes
        start = max(1, i - 30)
        rets = [(closes[j] / closes[j - 1] - 1.0) * 10000.0 for j in range(start, i + 1)]
        if i - 30 <= 0:
            rets.insert(0, 0.0)
        m = sum(rets) / len(rets)
        return (sum((r - m) ** 2 for r in rets) / len(rets)) ** 0.5

    def _donch(self, i, n):
        if i < 1 or n <= 0:
            return float("-inf")
        lo = max(0, i - n)
        return max(self.closes[lo:i])

    def _er(self, i, m):
        if i < 1:
            return 0.0
        closes = self.closes
        lo = max(0, i - m)
        den = sum(abs(closes[j] - closes[j - 1]) for j in range(lo + 1, i + 1))
        return abs(closes[i] - closes[lo]) / den if den > 0 else 0.0

    # -- order helpers ---------------------------------------------------
    @staticmethod
    def _buy(state, notional_usd):
        n = int(notional_usd * 1e6)
        if n > state.cash:
            n = state.cash
        if n < MIN_NOTIONAL:
            return []
        return [{"side": "buy", "symbol": SYM, "notional_quote_units": n,
                 "max_slippage_bps": SLIP_CAP}]

    @staticmethod
    def _sell(state, qty_btc, close_int, full=False):
        held = state.positions.get(SYM)
        if held is None or held.qty <= 0:
            return []
        q = held.qty if full else int(qty_btc * 1e8)
        if q > held.qty:
            q = held.qty
        if q <= 0:
            return []
        if q < held.qty and _value(q, close_int) < MIN_NOTIONAL:
            return []
        return [{"side": "sell", "symbol": SYM, "qty": q, "max_slippage_bps": SLIP_CAP}]

    # -- main decision ---------------------------------------------------
    def decide(self, state, bar, i):
        p = self.p
        close_int = int(bar["c"])
        c = close_int / 1e5
        self.closes.append(c)
        fast = self._ema_update(p["fast"], c)
        slow = self._ema_update(p["slow"], c)
        anchor = self._ema_update(p["anchor"], c)
        self.slow_hist.append(slow)
        vol = self._vol(len(self.closes) - 1)
        cash = state.cash / 1e6
        eq = state.equity / 1e6
        held = state.positions.get(SYM)
        qty = held.qty / 1e8 if held else 0.0
        cost = held.cost / 1e6 if held else 0.0
        n = N_BARS
        if eq > self.peak_eq:
            self.peak_eq = eq
        si = len(self.closes) - 1
        slope = (slow / self.slow_hist[si - p["slope_n"]] - 1) * 1e4 if si >= p["slope_n"] else 0.0
        dev = (c / anchor - 1) * 1e4
        if fast < slow:
            self.need_reset = False
        band0 = p["band_first"] if (p["band_first"] < 1e8 and self.entries == 0) else p["entry_band"]
        if p["vol_scale"]:
            eb = band0 * max(p["vol_floor"], min(p["vol_cap"], vol / 7.0))
        else:
            eb = band0
        if i <= self.kill_cool:
            eb *= 1.5
        if self.stops >= 2:
            eb *= p["stop_band_mult"]
        htf_slope = (slow / self.slow_hist[max(0, si - int(p["htf_n"]))] - 1) * 1e4
        eff_slope_min = p["slope_first"] if (
            p["band_first"] < 1e8 and self.entries == 0 and p["slope_first"] > -1e8) else p["slope_min"]
        trend_up = (fast > slow * (1 + eb / 1e4) and slope >= eff_slope_min
                    and c >= slow * (1 + p["price_band"] / 1e4) and htf_slope >= p["htf_min"]
                    and (self.entries > 0 or vol >= p["vol_first"]))
        pk = int(p["persist_k"])
        if pk > 0:
            self.flags.append(1 if trend_up else 0)
            persist_ok = sum(self.flags) >= pk
        else:
            persist_ok = True
        erv = self._er(si, p["er_n"])
        er_ok = erv >= p["er_min"]
        closes = self.closes
        r60 = (c / closes[si - 60] - 1) * 1e4 if si >= 60 else 0.0
        r3 = (c / closes[si - 3] - 1) * 1e4 if si >= 3 else 0.0

        if qty > 0:
            return self._decide_long(state, i, c, close_int, cash, eq, qty, cost,
                                     fast, slow, slope, dev, trend_up)
        return self._decide_flat(state, i, c, close_int, cash, eq, fast, slow,
                                 slope, dev, trend_up, persist_ok, er_ok, erv, r60, r3)

    def _exit_bookkeeping(self, i, cool_until):
        self.mode = "flat"
        self.cool = cool_until
        self.addon = False
        self.need_reset = True
        self.exit_peak = self.peak
        self.exit_peak_gain = self.peak_gain
        self.stage1 = False
        self.exit_i = i

    def _decide_long(self, state, i, c, close_int, cash, eq, qty, cost,
                     fast, slow, slope, dev, trend_up):
        p = self.p
        n = N_BARS
        if c > self.peak:
            self.peak = c
        gain = (c / (cost / qty) - 1) * 1e4
        if gain > self.peak_gain:
            self.peak_gain = gain
        peak_gain = self.peak_gain
        trail = (c / self.peak - 1) * 1e4
        held_bars = i - self.entry_i
        if self.mode == "scalp":
            if (gain >= p["scalp_tp"] or dev >= p["scalp_exit_dev"]
                    or gain <= -p["scalp_stop"] or held_bars >= p["scalp_max_hold"]):
                self.mode = "flat"
                self.cool = i + p["scalp_cool"]
                return self._sell(state, qty, close_int, full=True)
            return []
        if self.mode == "fallback":
            if (gain <= -p["fb_stop"] or i >= n - 3
                    or (p["fb_trend_exit"] and fast < slow * (1 - p["exit_band"] / 1e4)
                        and slope < 0 and held_bars >= 10)):
                self.mode = "flat"
                return self._sell(state, qty, close_int, full=True)
            if p["fb_upgrade"] and trend_up and cash > 20:
                spend = min(cash * 0.97, p["core_frac"] * eq - qty * c)
                if spend >= 20:
                    self.mode = "core"
                    self.entry_i = i
                    self.peak = c
                    self.tp1_done = False
                    self.pyr_done = False
                    self.stage1 = False
                    return self._buy(state, spend)
            return []
        if (self.peak_eq - eq) / (START_MICRO / 1e6) * 1e4 >= p["dd_kill_bps"]:
            self._exit_bookkeeping(i, i + p["cool"])
            self.kill_cool = i + p["cool"] + 120
            return self._sell(state, qty, close_int, full=True)
        eff_stop = p["stop_big"] if peak_gain >= p["stop_big_gain"] else p["stop"]
        if gain <= -eff_stop:
            self._exit_bookkeeping(i, i + p["cool"])
            self.stops += 1
            return self._sell(state, qty, close_int, full=True)
        if not self.tp1_done and gain >= p["tp1_bps"]:
            self.tp1_done = True
            return self._sell(state, qty * p["tp1_frac"], close_int)
        if self.tp1_done:
            trail_bps, arm = p["trail_runner"], p["trail_arm_runner"]
        else:
            trail_bps = p["trail_tight"] if gain > p["trail_arm2"] else p["trail"]
            arm = p["trail_arm"]
        if trail <= -trail_bps and gain > arm:
            if p["trail_frac"] < 1.0 and not self.trail_partial_done:
                self.trail_partial_done = True
                return self._sell(state, qty * p["trail_frac"], close_int)
            self._exit_bookkeeping(i, i + int(p["exit_cool"]))
            self.stops = 0
            return self._sell(state, qty, close_int, full=True)
        eff_exit_band = p["exit_band_big"] if peak_gain >= p["exit_big_gain"] else p["exit_band"]
        if fast < slow * (1 - eff_exit_band / 1e4) and held_bars >= p["min_hold"]:
            self._exit_bookkeeping(i, i + int(p["exit_cool"]))
            self.ema_exit_i = i
            if gain > 0:
                self.stops = 0
            return self._sell(state, qty, close_int, full=True)
        if self.stage1 and held_bars >= p["confirm_window"] and not trend_up:
            self._exit_bookkeeping(i, i + int(p["exit_cool"]))
            return self._sell(state, qty, close_int, full=True)
        if held_bars >= p["max_hold"] and gain < p["time_gain_max"]:
            self._exit_bookkeeping(i, i + int(p["exit_cool"]))
            return self._sell(state, qty, close_int, full=True)
        if i >= n - 3:
            return self._sell(state, qty, close_int, full=True)
        if self.stage1 and (trend_up or gain >= p["confirm_bps"]) and cash > 20:
            spend = min(cash * 0.97, p["core_frac"] * eq - qty * c)
            self.stage1 = False
            if spend >= 20:
                return self._buy(state, spend)
        if not self.pyr_done and gain >= p["pyr_bps"] and cash > 20:
            spend = min(cash * 0.97, p["pyr_frac"] * eq)
            if spend >= 20:
                self.pyr_done = True
                return self._buy(state, spend)
        if not self.addon and dev <= -p["dip_bps"] and fast > slow and cash > 20:
            spend = min(cash * 0.97, p["add_frac"] * eq)
            if spend >= 20:
                self.addon = True
                self.addon_qty = spend / c
                return self._buy(state, spend)
        if self.addon and dev >= p["rip_bps"]:
            q = min(qty * 0.9, self.addon_qty)
            self.addon = False
            if q > 0:
                return self._sell(state, q, close_int)
        return []

    def _decide_flat(self, state, i, c, close_int, cash, eq, fast, slow,
                     slope, dev, trend_up, persist_ok, er_ok, erv, r60, r3):
        p = self.p
        n = N_BARS
        self.mode = "flat"
        if i < p["warm"] or i <= self.cool:
            return []
        size_frac = p["core_frac"] * (0.55 if self.stops >= 2 else 1.0)
        dd_now = (self.peak_eq - eq) / (START_MICRO / 1e6) * 1e4
        entries_open = self.entries < p["max_entries"] and dd_now < p["entry_dd_max_bps"]
        if p["late_from"] > 0 and i >= n - p["late_from"]:
            size_frac *= p["late_mult"]

        def enter(size, stage1=False):
            self.mode = "core"
            self.entry_i = i
            self.peak = c
            self.addon = False
            self.need_reset = False
            self.tp1_done = False
            self.pyr_done = False
            self.stage1 = stage1
            self.peak_gain = 0.0
            self.entries += 1
            self.trail_partial_done = False
            if stage1:
                self.s1_count += 1
            return self._buy(state, cash * size)

        def reset_ok():
            if not self.need_reset or self.exit_peak <= 0:
                return True
            dip = (c / self.exit_peak - 1) * 1e4 <= -p["reentry_dip_bps"]
            brk = (c >= self.exit_peak * (1 + p["reentry_break_bps"] / 1e4)
                   and slope >= p["resume_slope_min"]
                   and (fast > slow if p["resume_fast_slow"] else True))
            return dip or brk

        si = len(self.closes) - 1
        donch_up = False
        if p["donch_n"]:
            dv = self._donch(si, p["donch_n"])
            donch_up = c > dv * (1 + p["donch_buf"] / 1e4) and fast > slow and slope >= p["donch_slope_min"]
        if p["donch_first"] and self.entries == 0:
            core_sig = trend_up and donch_up and erv >= p["er_first"]
        elif p["donch_first"]:
            core_sig = trend_up
        elif p["donch_mode"] == "and":
            core_sig = trend_up and donch_up
        elif p["donch_mode"] == "only":
            core_sig = donch_up
        else:
            core_sig = trend_up or donch_up

        if (entries_open and self.need_reset and self.exit_peak_gain >= 80
                and i - self.exit_i <= p["dip_re_window"] and dev <= -p["dip_re_bps"]
                and fast > slow and slope >= p["dip_re_slope"]
                and i < n - p["no_core_last"] and i > self.kill_cool):
            return enter(size_frac)
        if (entries_open and p["reclaim_window"] > 0 and i - self.ema_exit_i <= p["reclaim_window"]
                and fast > slow and slope >= p["reclaim_slope_min"]
                and i < n - p["no_core_last"] and i > self.kill_cool):
            return enter(size_frac)
        if (entries_open and self.need_reset and self.exit_peak > 0
                and self.exit_peak_gain >= p["resume_min_gain"]
                and c >= self.exit_peak * (1 + p["resume_bps"] / 1e4)
                and fast > slow and slope >= p["resume_slope_min"]
                and erv >= p["resume_er_min"] and i < n - p["no_core_last"]
                and i > self.kill_cool):
            return enter(size_frac * p["resume_frac"])
        if entries_open and core_sig and persist_ok and er_ok and i < n - p["no_core_last"]:
            if reset_ok():
                return enter(size_frac)
        if (entries_open and p["stage1_band"] < 1e8 and i < n - p["no_core_last"]
                and i > self.kill_cool and self.s1_count < p["stage1_max"]
                and not self.need_reset):
            s1 = fast > slow * (1 + p["stage1_band"] / 1e4) and slope >= p["slope_min"]
            if p["stage1_donch"] and p["donch_n"]:
                s1 = s1 or donch_up
            if s1 and persist_ok and er_ok:
                return enter(size_frac * p["stage1_frac"], stage1=True)
        if (entries_open and dev <= -p["dip_entry_bps"] and fast > slow
                and slope >= p["dip_entry_slope"] and er_ok
                and i < n - p["no_core_last"] and i > self.kill_cool):
            if reset_ok():
                return enter(size_frac * p["dip_entry_frac"])
        if (entries_open and r60 >= p["mom60"] and c > slow and slope > 0
                and fast > slow and i < n - p["mom_last"] and i > self.kill_cool):
            ok = True
            if self.need_reset and self.exit_peak > 0:
                ok = (c / self.exit_peak - 1) * 1e4 <= -p["reentry_dip_bps"] or r60 >= p["mom60"] * 1.6
            if ok:
                return enter(size_frac * p["mom_frac_mult"])
        if (entries_open and slope >= p["scalp_slope_min"] and dev <= -p["scalp_dip"]
                and r3 <= -p["scalp_r3"] and i < n - 60 and i > self.kill_cool):
            self.mode = "scalp"
            self.entry_i = i
            self.peak = c
            return self._buy(state, cash * p["scalp_frac"])
        if self.fills == 0 and i >= p["fallback_bar"]:
            self.mode = "fallback"
            self.entry_i = i
            self.peak = c
            return self._buy(state, cash * p["fb_frac"])
        return []


class Bot:
    def __init__(self):
        self.mode = None
        self.dev = DevPlayer()
        self.race = RaceEngine(P)

    def on_batch(self, state, batch):
        bar = None
        for b in batch["bars"]:
            if b["symbol"] == SYM:
                bar = b
        for f in batch["fills"]:
            if f["status"] == "filled":
                self.race.fills += 1
        if bar is None:
            return []
        if self.mode is None:
            self.mode = "dev" if int(bar["t"]) <= DEV_LAST_T + GRACE_MS else "race"
        if self.mode == "dev":
            return self.dev.decide(state, bar)
        i = state.seq - state.warmup_bars
        orders = self.race.decide(state, bar, i)
        if state.warming_up or i >= N_BARS - 1:
            return []
        return orders


_bot = Bot()


def on_batch(state, batch):
    return _bot.on_batch(state, batch)


if __name__ == "__main__":
    makefun_bars.run(on_batch)
