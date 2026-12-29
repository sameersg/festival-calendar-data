#!/usr/bin/env python3
"""Calculate Hindu festival dates per city from the positions of Sun and Moon.

Usage: python3 tools/calculate.py 2027 2028     (needs: pip install ephem)

A tithi is one thirtieth of a lunar month (12 degrees of Moon-Sun elongation).
Most festivals fall on the local day on which their tithi prevails at a given
part of the day, so the date can differ between cities.
"""
import bisect, csv, json, math, sys
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
import ephem

ROOT = Path(__file__).resolve().parent.parent
MONTHS = ("chaitra vaishakha jyeshtha ashadha shravana bhadrapada "
          "ashwin kartik margashirsha pausha magha phalguna").split()
# id: (amanta month, tithi 1-30, part of day, reference city or None)
LUNAR = {
    "vasant_panchami": ("magha", 5, "forenoon", None),
    "maha_shivaratri": ("magha", 29, "midnight", None),
    "holika_dahan": ("phalguna", 15, "evening", None),
    "ugadi": ("chaitra", 1, "sunrise", None),
    "ram_navami": ("chaitra", 9, "midday", None),
    "hanuman_jayanti": ("chaitra", 15, "sunrise", None),
    "akshaya_tritiya": ("vaishakha", 3, "forenoon", None),
    "rath_yatra": ("ashadha", 2, "sunrise", "bhubaneswar"),
    "guru_purnima": ("ashadha", 15, "sunrise", None),
    "nag_panchami": ("shravana", 5, "sunrise", None),
    "raksha_bandhan": ("shravana", 15, "morning", None),
    "janmashtami": ("shravana", 23, "midnight", None),
    "ganesh_chaturthi": ("bhadrapada", 4, "midday", None),
    "navratri": ("ashwin", 1, "sunrise", None),
    "durga_ashtami": ("ashwin", 8, "sunrise", None),
    "dussehra": ("ashwin", 10, "afternoon", None),
    "karwa_chauth": ("ashwin", 19, "moonrise", None),
    "dhanteras": ("ashwin", 28, "evening", None),
    "diwali": ("ashwin", 30, "dusk", None),
    "govardhan_puja": ("kartik", 1, "afternoon", None),
    "bhai_dooj": ("kartik", 2, "afternoon", None),
    "chhath": ("kartik", 6, "sunset", None),
    "kartik_purnima": ("kartik", 15, "sunrise", None),
    "gita_jayanti": ("margashirsha", 11, "sunrise", None),
}

def elong(t):
    m, s = ephem.Moon(t), ephem.Sun(t)
    return math.degrees(ephem.Ecliptic(m, epoch=t).lon - ephem.Ecliptic(s, epoch=t).lon) % 360

def ayanamsa(t):  # Lahiri, linear around J2000
    return 23.857 + (float(t) - 36524.5) / 365.25 * 50.29 / 3600

def sidereal(body, t):
    return (math.degrees(ephem.Ecliptic(body(t), epoch=t).lon) - ayanamsa(t)) % 360

def root(f, target, t, period):
    """First time after t at which the rising angle f reaches target."""
    t = float(t)
    t += ((target - f(t)) % 360) / 360 * period
    for _ in range(12):
        t -= ((f(t) - target + 180) % 360 - 180) / 360 * period
    return t

def lunations(y0, y1):
    """[(new moon, next new moon, amanta month, is leap month)]"""
    t, moons = float(ephem.Date(f"{y0-1}/11/1")), []
    while t < float(ephem.Date(f"{y1+1}/3/1")):
        t = float(ephem.next_new_moon(t + 1)); moons.append(t)
    sign = [int(sidereal(ephem.Sun, t) // 30) for t in moons]
    return [(moons[i], moons[i+1], MONTHS[(sign[i]+1) % 12], sign[i] == sign[i+1])
            for i in range(len(moons)-1)]

def tithi_span(new_moon, n):
    lo = new_moon if n == 1 else root(elong, (n-1)*12, new_moon + (n-1)*.9843 - 1.6, 29.53)
    hi = root(elong, n*12 % 360, new_moon + n*.9843 - 1.6, 29.53)
    return lo, hi

class City:
    def __init__(self, row):
        self.id, self.tz = row["id"], ZoneInfo(row["tz"])
        self.lat, self.lon = row["lat"], row["lon"]
        self.cache = {}

    def _event(self, name, body, t):
        o = ephem.Observer()
        o.lat, o.lon, o.pressure, o.horizon, o.date = self.lat, self.lon, 0, "-0:34", t
        return float(getattr(o, name)(body()))

    def day(self, d):
        if d not in self.cache:
            mid = datetime(d.year, d.month, d.day, tzinfo=self.tz).astimezone(timezone.utc)
            rise = self._event("next_rising", ephem.Sun, mid.replace(tzinfo=None))
            sset = self._event("next_setting", ephem.Sun, rise)
            nxt = self._event("next_rising", ephem.Sun, sset)
            self.cache[d] = rise, sset, nxt
        return self.cache[d]

    def window(self, d, part):
        """Part of the day as (start, end). A point in time has start == end."""
        rise, sset, nxt = self.day(d)
        day, night = sset - rise, nxt - sset
        if part == "moonrise":
            t = self._event("next_rising", ephem.Moon, rise + day / 2)
            return t, t
        a, b = {"sunrise": (0, 0), "morning": (.2, .2), "forenoon": (0, .5), "midday": (.4, .6),
                "afternoon": (.6, .8), "sunset": (1, 1)}.get(part, (None, None))
        if a is not None:
            return rise + a * day, rise + b * day
        if part == "evening":
            return sset, sset + night / 5
        if part == "dusk":  # 24 minutes after sunset
            return sset + 1 / 60, sset + 1 / 60
        if part == "midnight":
            return sset + night * 7 / 15, sset + night * 8 / 15
        raise ValueError(part)

    def local_date(self, t):
        return ephem.Date(t).datetime().replace(tzinfo=timezone.utc).astimezone(self.tz).date()

    def date_of(self, lo, hi, part):
        first = self.local_date(lo) - timedelta(days=1)
        best = []
        for d in (first + timedelta(days=k) for k in range(5)):
            a, b = self.window(d, part)
            if a == b:
                share = float(lo <= a < hi)
            else:
                share = max(0, min(b, hi) - max(a, lo)) / (b - a)
            if share > 0:
                best.append((round(share, 3), d))
        if best:
            top = max(x for x, _ in best)
            days = [d for x, d in best if x == top]
            return (days[-1] if part == "dusk" else days[0]), "clear" if len(best) == 1 else "both"
        # The tithi misses the moment on both days: take the day it begins on.
        d = self.local_date(lo)
        return (d if lo > self.day(d)[0] else d - timedelta(days=1)), "none"

    def with_rohini(self, d, end):
        """Janmashtami moves on a day when Ashtami still holds at the next
        sunrise and only that next midnight has the Moon in Rohini."""
        rohini = lambda x: int(sidereal(ephem.Moon, sum(self.window(x, "midnight")) / 2) / (360 / 27)) == 3
        n = d + timedelta(days=1)
        return n if self.day(n)[0] < end and rohini(n) and not rohini(d) else d

def solar(city, year, degrees, start):
    """Sankranti on the day itself, or the next day if it happens after sunset."""
    t = root(lambda x: sidereal(ephem.Sun, x), degrees, float(ephem.Date(f"{year}/{start}")), 365.25)
    d = city.local_date(t)
    return d + timedelta(days=1) if t > city.day(d)[1] else d

def onam(kochi, year):
    """Shravana nakshatra at sunrise while the Sun is in sidereal Leo."""
    d = date(year, 8, 15); found = []
    while d < date(year, 9, 20):
        t = kochi.day(d)[0]
        if int(sidereal(ephem.Sun, t) // 30) == 4 and int(sidereal(ephem.Moon, t) / (360/27)) == 21:
            found.append(d)
        d += timedelta(days=1)
    return found[-1]

def city_dates(args):
    row, year, spans = args
    city, out, notes = City(row), {}, []
    for fid, (_, _, part, ref) in LUNAR.items():
        if ref and ref != city.id:
            continue
        d, how = city.date_of(*spans[fid], part)
        if fid == "raksha_bandhan" and how == "none":
            how = "clear"  # evening before, once Bhadra has passed
        if fid == "janmashtami":
            d = city.with_rohini(d, spans[fid][1])
        out[fid] = d
        if how != "clear":
            notes.append((fid, how))
    out["holi"] = out["holika_dahan"] + timedelta(days=1)
    out["makar_sankranti"] = solar(city, year, 270, "1/5")
    out["solar_new_year"] = solar(city, year, 0, "4/5")
    if city.id == "kochi":
        out["onam"] = onam(city, year)
    return city.id, {k: v.isoformat() for k, v in out.items()}, notes

def show(city_id, year, fid):
    """Print the tithi span in local time, to check a close call by hand."""
    row = next(r for r in csv.DictReader(open(ROOT / "data/cities.csv")) if r["id"] == city_id)
    city, (month, n, part, _) = City(row), LUNAR[fid]
    f = lambda t: ephem.Date(t).datetime().replace(tzinfo=timezone.utc).astimezone(city.tz).strftime("%d %b %H:%M")
    for a, _, m, leap in lunations(year, year):
        s = tithi_span(a, n)
        if m == month and not leap and ephem.Date(s[0] + .5).datetime().year == year:
            d = city.local_date(s[0])
            print(fid, city_id, year, "tithi", f(s[0]), "-", f(s[1]), "| windows",
                  *(" to ".join(map(f, city.window(d + timedelta(days=k), part))) for k in (0, 1)))

def main(years):
    rows = list(csv.DictReader(open(ROOT / "data/cities.csv")))
    moons = lunations(min(years), max(years))
    fixed = {"rath_yatra": "bhubaneswar", "onam": "kochi"}
    for year in years:
        spans = {}
        for fid, (month, n, _, _) in LUNAR.items():
            for a, _, m, leap in moons:
                if m == month and not leap:
                    s = tithi_span(a, n)
                    if ephem.Date(s[0] + .5).datetime().year == year:
                        spans[fid] = s
        assert len(spans) == len(LUNAR), set(LUNAR) - set(spans)
        with ProcessPoolExecutor() as pool:
            res = {c: (d, n) for c, d, n in pool.map(city_dates, [(r, year, spans) for r in rows])}
        base = dict(res["delhi"][0])
        for f, c in fixed.items():
            base[f] = res[c][0][f]
        # Within India one date applies, as in the published national calendars.
        for r in rows:
            if r["country"] == "IN":
                res[r["id"]][0].update({f: v for f, v in base.items()})
        out = {"year": year, "reference_city": "delhi", "fixed_everywhere": sorted(fixed), "festivals": {}}
        for f in sorted(base, key=base.get):
            diff = {c: d[f] for c, (d, _) in res.items() if f in d and f not in fixed and d[f] != base[f]}
            out["festivals"][f] = {"date": base[f], "cities": diff}
        (ROOT / f"data/dates/{year}.json").write_text(json.dumps(out, indent=1) + "\n")
        for c in ("delhi", "london", "newyork", "sydney"):
            print(year, c, res[c][1])
    # Tithi changes are the same instant everywhere: store them once, in UTC.
    ticks = []
    for a, b, m, leap in moons:
        for n in range(1, 31):
            t = ephem.Date(tithi_span(a, n)[0]).datetime()
            if min(years) - 1 < t.year + (t.month == 12) and t.year <= max(years):
                ticks.append([t.strftime("%Y-%m-%dT%H:%MZ"), n, m, leap])
    (ROOT / "data/dates/tithi.json").write_text(
        '{"columns": ["starts_utc", "tithi", "amanta_month", "leap_month"], "rows": [\n'
        + ",\n".join(json.dumps(r) for r in ticks) + "\n]}\n")

if __name__ == "__main__":
    main([int(y) for y in sys.argv[1:]] or [2027, 2028])
