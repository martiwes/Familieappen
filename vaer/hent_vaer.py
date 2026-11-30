"""Henter Yr-varselet (MET Norway, api.met.no) for hvert sted i vaer/steder.json og
lagrer et forenklet døgnvarsel i vaer/data/<id>.json, i formatet Familieappen bruker.
Kjelsås (kjelsas.json) hentes alltid. Andre steder vises i appen bare når stedet står
i kalenderen. Et sted med «til» (YYYY-MM-DD) hentes ikke lenger etter den datoen.

Hver dag har også «parts»: natt (00–06), morgen (06–12), ettermiddag (12–18) og
kveld (18–24), slik Yr deler opp døgnet. I dag tas bare med det som er igjen."""
import json, os, sys, time, urllib.request
from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

OSLO = ZoneInfo("Europe/Oslo")
UA = os.environ.get("MET_USER_AGENT", "Familieappen/1.0")
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
STEDER = os.path.join(HERE, "steder.json")
KJELSAS = {"id": "kjelsas", "name": "Kjelsås", "lat": 59.96, "lon": 10.79, "alt": 120, "keys": []}


def places():
    try:
        with open(STEDER, encoding="utf-8") as f:
            L = [p for p in json.load(f) if p.get("id") and "lat" in p and "lon" in p]
    except (FileNotFoundError, ValueError) as e:
        print(f"Kunne ikke lese steder.json ({e}), henter bare Kjelsås", file=sys.stderr)
        L = []
    if not any(p["id"] == "kjelsas" for p in L):
        L.insert(0, KJELSAS)
    return L


def url_for(p):
    u = f"https://api.met.no/weatherapi/locationforecast/2.0/complete?lat={float(p['lat']):.4f}&lon={float(p['lon']):.4f}"
    if p.get("alt") is not None:
        u += f"&altitude={int(round(float(p['alt'])))}"
    return u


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


PARTS = ("natt", "morgen", "ettermiddag", "kveld")


def build(raw):
    ts = raw["properties"]["timeseries"]
    days = defaultdict(lambda: {"t": [], "mm": 0.0, "pop": [], "syms": [], "wet": defaultdict(float),
                                 "parts": defaultdict(lambda: {"t": [], "mm": 0.0, "sym": None})})
    for i, step in enumerate(ts):
        t = datetime.fromisoformat(step["time"].replace("Z", "+00:00"))
        local = t.astimezone(OSLO)
        d = days[local.date().isoformat()]
        data = step["data"]
        temp = data.get("instant", {}).get("details", {}).get("air_temperature")
        if temp is not None: d["t"].append(temp)
        part = d["parts"][PARTS[local.hour // 6]]
        if temp is not None: part["t"].append(temp)
        six_sym = data.get("next_6_hours", {}).get("summary", {}).get("symbol_code")
        # Yr bruker 6-timerssymbolet fra starten av perioden
        if six_sym and (part["sym"] is None or local.hour % 6 == 0):
            part["sym"] = six_sym
        nxt = datetime.fromisoformat(ts[i + 1]["time"].replace("Z", "+00:00")) if i + 1 < len(ts) else t + timedelta(hours=6)
        hrs = (nxt - t).total_seconds() / 3600
        p = data.get("next_1_hours") if hrs <= 1.5 else data.get("next_6_hours")
        if hrs > 1.5 and p is None: p = data.get("next_1_hours")
        if p:
            det, sym = p.get("details", {}), p.get("summary", {}).get("symbol_code")
            mm = det.get("precipitation_amount") or 0.0
            d["mm"] += mm
            part["mm"] += mm
            if det.get("probability_of_precipitation") is not None: d["pop"].append(det["probability_of_precipitation"])
            if sym:
                # dagtid (09–18) teller mest for dagens symbol
                d["syms"].append((sym, 9 <= local.hour <= 18))
                pt = ptype_of(sym)
                if pt and mm: d["wet"][pt] += mm
        six = data.get("next_6_hours", {}).get("details", {})
        for k in ("air_temperature_max", "air_temperature_min"):
            if six.get(k) is not None and hrs > 1.5:
                d["t"].append(six[k]); part["t"].append(six[k])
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
        parts = []
        for name in PARTS:
            pt = d["parts"].get(name)
            if not pt or not pt["t"]: continue
            parts.append({"p": name, "cond": cond_of(pt["sym"]), "ptype": ptype_of(pt["sym"]),
                          "sym": (pt["sym"] or "").split("_")[0] or None,
                          "t": round(max(pt["t"]), 1), "mm": round(pt["mm"], 1)})
        out_days.append({"date": date, "hi": round(max(d["t"]), 1), "lo": round(min(d["t"]), 1),
                         "mm": round(d["mm"], 1), "pop": round(max(d["pop"])) if d["pop"] else None,
                         "ptype": ptype, "cond": cond, "parts": parts})
        if len(out_days) == 9: break
    first = ts[0]["data"]
    cur_sym = (first.get("next_1_hours") or first.get("next_6_hours") or {}).get("summary", {}).get("symbol_code")
    return {
        "place": "Kjelsås",  # erstattes med stedets navn i main()
        "source": "Yr (MET Norway)",
        "modelUpdated": raw["properties"]["meta"]["updated_at"],
        "updated": datetime.now(OSLO).isoformat(timespec="seconds"),
        "current": {"temp": first["instant"]["details"].get("air_temperature"), "cond": cond_of(cur_sym)},
        "days": out_days,
    }


def fetch(p):
    req = urllib.request.Request(url_for(p), headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def save(p, out):
    out["place"] = p.get("name") or p["id"]
    out["id"] = p["id"]
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, f"{p['id']}.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)


def main():
    if len(sys.argv) > 1:  # lokal test: python hent_vaer.py eksempel.json
        out = build(json.load(open(sys.argv[1])))
        print(json.dumps(out, ensure_ascii=False)[:400])
        return
    today = datetime.now(OSLO).date().isoformat()
    kjelsas_ok = False
    for i, p in enumerate(places()):
        if p["id"] != "kjelsas" and p.get("til") and p["til"] < today:
            continue
        if i:
            time.sleep(1)  # vær snill med api.met.no
        try:
            out = build(fetch(p))
            if not out["days"]:
                raise ValueError("ingen dager i varselet")
            save(p, out)
            print(f"{p['id']}: {len(out['days'])} dager, modell {out['modelUpdated']}")
            if p["id"] == "kjelsas":
                kjelsas_ok = True
        except Exception as e:
            print(f"{p['id']}: feilet ({e})", file=sys.stderr)
    if not kjelsas_ok:
        sys.exit("Fikk ikke hentet varselet for Kjelsås")


if __name__ == "__main__":
    main()
