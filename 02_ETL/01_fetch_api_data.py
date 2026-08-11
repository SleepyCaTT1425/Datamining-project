"""
01_fetch_api_data.py  --  EXTRACT layer ของ Mini Data Warehouse (F1)

ดึงข้อมูลเพิ่มเติมจาก 2 API เพื่อเสริม CSV เดิมใน 01_Raw_Data/
  1) OpenF1 API   (https://api.openf1.org/v1)   -> telemetry-level, time series (weather / pit / stint)
  2) Ergast F1 API (mirror: https://api.jolpi.ca/ergast/f1) -> nested JSON (standings progression / schedule)

ทำไมต้องมี 2 แหล่งนี้ (ตอบข้อกำหนดข้อ 2 ของโจทย์):
  - CSV เดิม = flat table ธรรมดา
  - Ergast   = Nested JSON หลายชั้น (MRData > StandingsTable > StandingsLists > DriverStandings > Constructors)
  - OpenF1   = Time series ราย session (weather เก็บทุก ~1 นาที) + ข้อมูลที่ CSV ไม่มี เช่น ยาง (compound)

คุณสมบัติที่ใส่ไว้เพื่อเก็บ "คะแนนพิเศษ":
  - Incremental Load : ไฟล์ไหนโหลดแล้วจะข้าม (ใช้ --force ถ้าอยากโหลดใหม่ทั้งหมด)
  - Retry + Backoff  : กัน HTTP 429 / timeout ทำให้ pipeline รันซ้ำได้โดยไม่พัง
  - Manifest         : บันทึก url, จำนวนแถว, sha256, เวลาที่ดึง -> ใช้ตรวจ Data Quality ก่อน Load
  - stdlib ล้วน      : ไม่ต้อง pip install อะไรเลย

การใช้งาน:
    python 02_ETL/01_fetch_api_data.py                 # ปีเริ่มต้น 2023-2024
    python 02_ETL/01_fetch_api_data.py --years 2024
    python 02_ETL/01_fetch_api_data.py --years 2023 2024 --force
"""

import argparse
import csv
import hashlib
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# ---------------------------------------------------------------- config
ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "01_Raw_Data"          # เก็บ JSON ดิบ (ไม่แก้ไขใด ๆ)
STAGE = ROOT / "02_ETL" / "staging"  # เก็บ CSV ที่ flatten แล้ว ให้ขั้น Transform ใช้ต่อ

OPENF1 = "https://api.openf1.org/v1"
ERGAST = "https://api.jolpi.ca/ergast/f1"   # ergast.com หยุดอัปเดตหลังปี 2024, jolpica คือ mirror ที่ยังมีชีวิต

DEFAULT_YEARS = [2023, 2024]        # OpenF1 มีข้อมูลตั้งแต่ปี 2023 เป็นต้นไปเท่านั้น
THROTTLE = 0.35                     # วินาที/request -- เคารพ rate limit ของทั้งสองเจ้า
MANIFEST = []                       # audit log ของทุกไฟล์ที่ดึงมา


# ---------------------------------------------------------------- helpers
def http_json(url, params=None, retries=4):
    """GET JSON พร้อม retry แบบ exponential backoff. คืน None ถ้าไม่มีข้อมูล (404)."""
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "MiniDW-F1/1.0 (student project)"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                time.sleep(THROTTLE)
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            wait = 2 ** attempt                      # 429 / 5xx -> รอแล้วลองใหม่
            print(f"    ! HTTP {e.code} on {url} -> retry in {wait}s")
            time.sleep(wait)
        except Exception as e:
            wait = 2 ** attempt
            print(f"    ! {type(e).__name__}: {e} -> retry in {wait}s")
            time.sleep(wait)
    print(f"    X FAILED: {url}")
    return None


def cached_json(path, url, params=None, force=False):
    """Incremental load: ถ้ามีไฟล์อยู่แล้วให้อ่านจาก disk แทนการยิง API ซ้ำ."""
    path = Path(path)
    if path.exists() and not force:
        return json.loads(path.read_text(encoding="utf-8"))
    data = http_json(url, params)
    if data is None:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    blob = json.dumps(data, ensure_ascii=False, indent=1)
    path.write_text(blob, encoding="utf-8")
    MANIFEST.append({
        "file": str(path.relative_to(ROOT)).replace("\\", "/"),
        "url": url + ("?" + urllib.parse.urlencode(params) if params else ""),
        "rows": len(data) if isinstance(data, list) else 1,
        "bytes": len(blob.encode("utf-8")),
        "sha256": hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16],
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    })
    return data


def write_csv(rows, path):
    """เขียน list[dict] เป็น CSV โดยใช้ union ของทุก key (บาง record มีฟิลด์ไม่ครบ = Missing Value ที่ตั้งใจเก็บไว้)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        print(f"    - {path.name}: ไม่มีข้อมูล ข้าม")
        return
    cols = list(dict.fromkeys(k for r in rows for k in r))
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    print(f"    > {path.relative_to(ROOT)}  ({len(rows):,} rows x {len(cols)} cols)")


# ---------------------------------------------------------------- source A: Ergast (nested JSON)
def fetch_ergast(years, force=False):
    """ดึงตารางแข่ง + standings ราย 'สนาม' -> ได้ time series ของคะแนนสะสม (CSV เดิมไม่ได้ให้มาแบบพร้อมใช้)."""
    print("\n[A] Ergast / Jolpica API  (nested JSON)")
    races, dstand, cstand = [], [], []

    for year in years:
        base = RAW / "api_ergast" / str(year)
        sched = cached_json(base / "races.json", f"{ERGAST}/{year}/races.json",
                            {"limit": 100}, force)
        if not sched:
            continue
        race_list = sched["MRData"]["RaceTable"]["Races"]
        print(f"  {year}: {len(race_list)} races")

        for r in race_list:                                   # flatten ชั้น Circuit > Location
            loc = r["Circuit"]["Location"]
            races.append({
                "season": r["season"], "round": int(r["round"]), "race_name": r["raceName"],
                "date": r.get("date"), "time": r.get("time"),
                "circuit_id": r["Circuit"]["circuitId"], "circuit_name": r["Circuit"]["circuitName"],
                "lat": loc.get("lat"), "lng": loc.get("long"),
                "locality": loc.get("locality"), "country": loc.get("country"),
                "quali_date": r.get("Qualifying", {}).get("date"),
                "sprint_date": r.get("Sprint", {}).get("date"),
                "url": r.get("url"),
            })

        for rnd in range(1, len(race_list) + 1):
            # ---- driver standings หลังจบสนามที่ rnd
            js = cached_json(base / f"driver_standings_r{rnd:02d}.json",
                             f"{ERGAST}/{year}/{rnd}/driverStandings.json", {"limit": 100}, force)
            for sl in (js or {}).get("MRData", {}).get("StandingsTable", {}).get("StandingsLists", []):
                for s in sl["DriverStandings"]:
                    d = s["Driver"]
                    dstand.append({
                        "season": sl["season"], "round": int(sl["round"]),
                        "driver_id": d["driverId"], "code": d.get("code"),
                        "driver_name": f"{d['givenName']} {d['familyName']}",
                        "nationality": d.get("nationality"), "permanent_number": d.get("permanentNumber"),
                        "position": s.get("position"), "points": s.get("points"), "wins": s.get("wins"),
                        "constructor_id": ";".join(c["constructorId"] for c in s.get("Constructors", [])),
                    })
            # ---- constructor standings หลังจบสนามที่ rnd
            js = cached_json(base / f"constructor_standings_r{rnd:02d}.json",
                             f"{ERGAST}/{year}/{rnd}/constructorStandings.json", {"limit": 100}, force)
            for sl in (js or {}).get("MRData", {}).get("StandingsTable", {}).get("StandingsLists", []):
                for s in sl["ConstructorStandings"]:
                    c = s["Constructor"]
                    cstand.append({
                        "season": sl["season"], "round": int(sl["round"]),
                        "constructor_id": c["constructorId"], "constructor_name": c["name"],
                        "nationality": c.get("nationality"),
                        "position": s.get("position"), "points": s.get("points"), "wins": s.get("wins"),
                    })

    write_csv(races, STAGE / "ergast_races.csv")
    write_csv(dstand, STAGE / "ergast_driver_standings_by_round.csv")
    write_csv(cstand, STAGE / "ergast_constructor_standings_by_round.csv")


# ---------------------------------------------------------------- source B: OpenF1 (time series)
def fetch_openf1(years, force=False):
    """ดึง session ของแต่ละปี แล้วเจาะลงราย session: นักขับ / pit / stint(ยาง) / weather."""
    print("\n[B] OpenF1 API  (time series + ข้อมูลที่ CSV ไม่มี เช่น ยางและสภาพอากาศ)")
    sessions_all, drivers, pit, stints, weather = [], [], [], [], []

    for year in years:
        base = RAW / "api_openf1" / str(year)
        meetings = cached_json(base / "meetings.json", f"{OPENF1}/meetings", {"year": year}, force) or []
        sessions = cached_json(base / "sessions.json", f"{OPENF1}/sessions", {"year": year}, force) or []
        sessions_all += sessions

        races = [s for s in sessions if s.get("session_name") == "Race"]
        print(f"  {year}: {len(meetings)} meetings, {len(sessions)} sessions ({len(races)} races)")

        for i, s in enumerate(races, 1):
            key = s["session_key"]
            sdir = base / f"session_{key}"
            print(f"    [{i:>2}/{len(races)}] {s.get('location')} (session_key={key})")
            for name, bucket in (("drivers", drivers), ("pit", pit),
                                 ("stints", stints), ("weather", weather)):
                rows = cached_json(sdir / f"{name}.json", f"{OPENF1}/{name}",
                                   {"session_key": key}, force) or []
                for r in rows:                       # ผูก context กลับไปหา session เสมอ
                    r.setdefault("_year", year)
                    r.setdefault("_location", s.get("location"))
                    r.setdefault("_date_start", s.get("date_start"))
                bucket += rows

    write_csv(sessions_all, STAGE / "openf1_sessions.csv")
    write_csv(drivers, STAGE / "openf1_drivers.csv")
    write_csv(pit, STAGE / "openf1_pit_stops.csv")
    write_csv(stints, STAGE / "openf1_stints.csv")
    write_csv(weather, STAGE / "openf1_weather.csv")


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description="Extract F1 data from OpenF1 + Ergast APIs")
    ap.add_argument("--years", type=int, nargs="+", default=DEFAULT_YEARS)
    ap.add_argument("--force", action="store_true", help="โหลดใหม่ทั้งหมด ไม่ใช้ cache")
    ap.add_argument("--source", choices=["all", "ergast", "openf1"], default="all")
    args = ap.parse_args()

    t0 = time.time()
    print(f"Years : {args.years}")
    print(f"Raw   : {RAW}")
    print(f"Stage : {STAGE}")

    if args.source in ("all", "ergast"):
        fetch_ergast(args.years, args.force)
    if args.source in ("all", "openf1"):
        fetch_openf1(args.years, args.force)

    # manifest = หลักฐานว่าข้อมูลชุดไหนมาจาก URL ไหน เมื่อไหร่ (ใช้ประกอบรายงาน + ตรวจ data quality)
    mpath = RAW / "_api_manifest.json"
    old = json.loads(mpath.read_text(encoding="utf-8")) if mpath.exists() else []
    mpath.write_text(json.dumps(old + MANIFEST, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"\nDONE: ดึงใหม่ {len(MANIFEST)} ไฟล์ (ที่เหลือใช้ cache) ใน {time.time() - t0:.1f}s")
    print(f"manifest -> {mpath.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
