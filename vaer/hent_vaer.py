"""Henter Yr-varselet (MET Norway, api.met.no) for Kjelsås og lagrer et
forenklet døgnvarsel i vaer/data/kjelsas.json, i formatet Familieappen bruker."""
import json, os, sys, urllib.request
from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

LAT, LON, ALT = 59.96, 10.79, 120
OSLO = ZoneInfo("Europe/Oslo")
URL = f"https://api.met.no/weatherapi/locationforecast/2.0/complete?lat={LAT}&lon={LON}&altitude={ALT}"
UA = os.environ.get("MET_USER_AGENT", "Familieappen/1.0")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "kjelsas.json")


def cond_of(sym):
    s = (sym or "").split("_")[0]
    if "thunder" in s: return "thunder"
    if "sleet" in s: return "sleet"
    if "snow" in s: return "snow"
    if "rain" in s: return "rain"
    if s == "fog": return "fog"
    if s == "clearsky": return "clear"
    if s in ("fair", "partlycloudy"): return "partly_cloudy"
    return "cloudy"


def ptype_of(sym):
    c = cond_of(sym)
    return c if c in ("snow", "sleet", "rain") else ("rain" if c == "thunder" else None)


def build(raw):
    ts = raw["properties"]["timeseries"]
    days = defaultdict(lambda: {"t": [], "mm": 0.0, "pop": [], "syms": [], "wet": defaultdict(float)})
    for i, step in enumerate(ts):
        t = datetime.fromisoformat(step["time"].replace("Z", "+00:00"))
        local = t.astimezone(OSLO)
        d = days[local.date().isoformat()]
        data = step["data"]
        temp = data.get("instant", {}).get("details", {}).get("air_temperature")
        if temp is not None: d["t"].append(temp)
        nxt = datetime.fromisoformat(ts[i + 1]["time"].replace("Z", "+00:00")) if i + 1 < len(ts) else t + timedelta(hours=6)
        hrs = (nxt - t).total_seconds() / 3600
        p = data.get("next_1_hours") if hrs <= 1.5 else data.get("next_6_hours")
        if hrs > 1.5 and p is None: p = data.get("next_1_hours")
        if p:
            det, sym = p.get("details", {}), p.get("summary", {}).get("symbol_code")
            mm = det.get("precipitation_amount") or 0.0
            d["mm"] += mm
            if det.get("probability_of_precipitation") is not None: d["pop"].append(det["probability_of_precipitation"])
            if sym:
                # dagtid (09–18) teller mest for dagens symbol
                d["syms"].append((sym, 9 <= local.hour <= 18))
                pt = ptype_of(sym)
                if pt and mm: d["wet"][pt] += mm
        six = data.get("next_6_hours", {}).get("details", {})
        for k in ("air_temperature_max", "air_temperature_min"):
            if six.get(k) is not None and hrs > 1.5: d["t"].append(six[k])
    out_days = []
    today = datetime.now(OSLO).date().isoformat()
    for date in sorted(days):
        d = days[date]
        if date < today or not d["t"]: continue
        day_syms = [s for s, day in d["syms"] if day] or [s for s, _ in d["syms"]]
        conds = [cond_of(s) for s in day_syms]
        rank = ["thunder", "sleet", "snow", "rain", "cloudy", "fog", "partly_cloudy", "clear"]
        cond = max(set(conds), key=lambda c: (conds.count(c), -rank.index(c))) if conds else "cloudy"
        if d["mm"] >= 1 and cond in ("cloudy", "partly_cloudy", "clear", "fog"):
            wet = max(d["wet"], key=d["wet"].get) if d["wet"] else "rain"
            cond = wet
        ptype = max(d["wet"], key=d["wet"].get) if d["wet"] else None
        out_days.append({"date": date, "hi": round(max(d["t"]), 1), "lo": round(min(d["t"]), 1),
                         "mm": round(d["mm"], 1), "pop": round(max(d["pop"])) if d["pop"] else None,
                         "ptype": ptype, "cond": cond})
        if len(out_days) == 9: break
    first = ts[0]["data"]
    cur_sym = (first.get("next_1_hours") or first.get("next_6_hours") or {}).get("summary", {}).get("symbol_code")
    return {
        "place": "Kjelsås",
        "source": "Yr (MET Norway)",
        "modelUpdated": raw["properties"]["meta"]["updated_at"],
        "updated": datetime.now(OSLO).isoformat(timespec="seconds"),
        "current": {"temp": first["instant"]["details"].get("air_temperature"), "cond": cond_of(cur_sym)},
        "days": out_days,
    }


def main():
    if len(sys.argv) > 1:  # lokal test: python hent_vaer.py eksempel.json
        raw = json.load(open(sys.argv[1]))
    else:
        req = urllib.request.Request(URL, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = json.load(r)
    out = build(raw)
    if not out["days"]:
        sys.exit("Fant ingen dager i varselet")
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"Lagret {len(out['days'])} dager, modell {out['modelUpdated']}")


if __name__ == "__main__":
    main()
