"""
Builds schedule.json for Cord's Amtraker from Amtrak's public GTFS timetable.
Run daily by the GitHub Action in .github/workflows/schedule.yml.
Uses only the Python standard library. If anything fails, the old schedule.json is kept.
"""
import csv, io, json, sys, urllib.request, zipfile
from datetime import datetime, timedelta, timezone

GTFS_URL = "https://content.amtrak.com/content/gtfs/GTFS.zip"
OUT = "schedule.json"

# Amtrak stations on the Northeast Corridor, Boston to Washington
NEC = {"BOS","BBY","RTE","PVD","KIN","WLY","MYS","NLC","OSB","NHV","BRP","STM","NRO","NYP",
       "NWK","EWR","MET","NBK","PJC","TRE","CWH","PHN","PHL","WIL","NRK","ABE","BAL","BWI","NCR","WAS"}

def rows(z, name):
    with z.open(name) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig"))

def minutes(hms):
    if not hms: return None
    h, m, *_ = hms.strip().split(":")
    return int(h) * 60 + int(m)

def city(name):
    # "Boston, MA - South Station" -> "Boston"; otherwise the name as is
    return name.split(",")[0].strip() if "," in name else name.strip()

def main():
    req = urllib.request.Request(GTFS_URL, headers={"User-Agent": "Mozilla/5.0 (Cords-Amtraker schedule builder)"})
    data = urllib.request.urlopen(req, timeout=120).read()
    z = zipfile.ZipFile(io.BytesIO(data))

    stops = {r["stop_id"]: r for r in rows(z, "stops.txt")}
    routes = {r["route_id"]: (r.get("route_long_name") or r.get("route_short_name") or "").strip() for r in rows(z, "routes.txt")}
    trips = {r["trip_id"]: r for r in rows(z, "trips.txt")}

    # stop times grouped by trip
    by_trip = {}
    for r in rows(z, "stop_times.txt"):
        by_trip.setdefault(r["trip_id"], []).append(r)

    today = datetime.now(timezone(timedelta(hours=-5))).strftime("%Y%m%d")
    services = {}
    if "calendar.txt" in z.namelist():
        for r in rows(z, "calendar.txt"):
            if r["end_date"] < today: continue
            days = "".join(r[d] for d in ["monday","tuesday","wednesday","thursday","friday","saturday","sunday"])
            services[r["service_id"]] = {"d": days, "s": r["start_date"], "e": r["end_date"], "add": [], "rem": []}
    if "calendar_dates.txt" in z.namelist():
        for r in rows(z, "calendar_dates.txt"):
            if r["date"] < today: continue
            sv = services.setdefault(r["service_id"], {"d": "0000000", "s": r["date"], "e": r["date"], "add": [], "rem": []})
            (sv["add"] if r["exception_type"] == "1" else sv["rem"]).append(r["date"])

    out_trips, used_stops, used_services = [], set(), set()
    for tid, st in by_trip.items():
        t = trips.get(tid)
        if not t or t["service_id"] not in services: continue
        st.sort(key=lambda r: int(r["stop_sequence"]))
        nec = [r for r in st if r["stop_id"] in NEC]
        if len(nec) < 2: continue
        first, last = stops.get(st[0]["stop_id"], {}), stops.get(st[-1]["stop_id"], {})
        out_trips.append({
            "n": (t.get("trip_short_name") or "").strip(),
            "r": routes.get(t["route_id"], ""),
            "sv": t["service_id"],
            "o": city(first.get("stop_name", st[0]["stop_id"])),
            "d": city(last.get("stop_name", st[-1]["stop_id"])),
            "st": [[r["stop_id"], minutes(r["arrival_time"]), minutes(r["departure_time"])] for r in nec],
        })
        used_stops.update(r["stop_id"] for r in nec)
        used_services.add(t["service_id"])

    if len(out_trips) < 20:
        sys.exit(f"Only {len(out_trips)} corridor trips found; keeping the old schedule.")

    result = {
        "v": 1,
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "stops": {c: [stops[c].get("stop_name", c), round(float(stops[c]["stop_lat"]), 5), round(float(stops[c]["stop_lon"]), 5)]
                  for c in sorted(used_stops) if c in stops},
        "services": {k: v for k, v in services.items() if k in used_services},
        "trips": out_trips,
    }
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(result, f, separators=(",", ":"), ensure_ascii=False)
    import os; os.replace(tmp, OUT)
    print(f"Wrote {len(out_trips)} trips, {len(result['stops'])} stations, {len(result['services'])} service patterns.")

if __name__ == "__main__":
    main()
