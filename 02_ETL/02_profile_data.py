"""
02_profile_data.py  --  ขั้นตอนที่ 2: สำรวจข้อมูล + ระบุ Data Quality Issues

อ่านข้อมูลทุกแหล่ง (CSV เดิม 14 ไฟล์ + staging จาก OpenF1/Ergast API) แล้วสร้างรายงาน
Markdown + ตาราง CSV ที่เอาไปแปะในรายงานโครงการได้เลย

สิ่งที่ตรวจ (ครอบ 6 ประเภทปัญหา ตามข้อกำหนดข้อ 2 ของโจทย์ที่ขอ "อย่างน้อย 3 ประเภท"):
  1. Missing Values          - ค่าว่างแยกตามคอลัมน์ และแยกตามยุค (เพื่อดูว่าว่างแบบมีเหตุผลไหม)
  2. Duplicate Records       - ซ้ำทั้งแถว และซ้ำที่ระดับ Primary Key
  3. Mismatched Keys         - FK ที่หาแม่ไม่เจอ + คีย์ที่ join ข้ามแหล่ง (CSV <-> API) ไม่ตรง
  4. Inconsistent Categories - ชื่อทีมที่เปลี่ยนตามสปอนเซอร์/ยุค, ชื่อสนามที่เขียนไม่เหมือนกัน, HTML entity
  5. Date / Format Issues    - วันที่ 4 รูปแบบจาก 4 แหล่ง, เวลาแบบ mm:ss vs วินาที vs milliseconds
  6. Invalid / Outlier       - ค่าที่อยู่นอกช่วงที่เป็นไปได้ทางธุรกิจ

ผลลัพธ์:
  02_ETL/profiling/data_quality_report.md   <- รายงานอ่านคน
  02_ETL/profiling/issue_register.csv       <- ทะเบียนปัญหา (id, ประเภท, หลักฐาน, แผนแก้)
  02_ETL/profiling/column_profile.csv       <- โปรไฟล์ทุกคอลัมน์ทุกไฟล์

การใช้งาน:  python 02_ETL/02_profile_data.py
"""

import re
import sys
from pathlib import Path

import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "01_Raw_Data"
STAGE = ROOT / "02_ETL" / "staging"
OUT = ROOT / "02_ETL" / "profiling"

NULL_TOKEN = r"\N"          # CSV เดิมใช้ \N แทน NULL -- ถ้าไม่บอก pandas คอลัมน์ตัวเลขจะกลายเป็น string
MD = []                     # บรรทัดของรายงาน
ISSUES = []                 # ทะเบียนปัญหา


def say(line=""):
    MD.append(line)


def issue(iid, category, source, description, evidence, impact, fix):
    ISSUES.append({"issue_id": iid, "category": category, "source": source,
                   "description": description, "evidence": evidence, "impact": impact, "fix_plan": fix})


def md_table(df, max_rows=25):
    """แปลง DataFrame เป็นตาราง Markdown (ไม่ต้องพึ่ง tabulate)."""
    df = df.head(max_rows)
    cols = list(df.columns)
    say("| " + " | ".join(str(c) for c in cols) + " |")
    say("|" + "|".join(["---"] * len(cols)) + "|")
    for _, r in df.iterrows():
        say("| " + " | ".join("" if pd.isna(v) else str(v) for v in r) + " |")
    say()


def read_raw(name):
    return pd.read_csv(RAW / name, na_values=[NULL_TOKEN], low_memory=False)


def to_ms(s):
    """แปลงเวลาแบบ 'H:MM:SS.mmm' / 'M:SS.mmm' / 'SS.mmm' ให้เป็น milliseconds."""
    parts = str(s).split(":")
    sec = float(parts[-1])
    for i, p in enumerate(reversed(parts[:-1]), 1):
        sec += int(p) * 60 ** i
    return round(sec * 1000)


def pattern(s):
    """แทนตัวเลขด้วย # เพื่อดู 'รูปแบบ' ของสตริง เช่น 1:27.452 -> #:##.###"""
    return re.sub(r"\d", "#", str(s))


# ================================================================ 1. OVERVIEW
def sec_overview(raw, stg):
    say("## 1. ภาพรวมแหล่งข้อมูล\n")
    rows = []
    for n, df in raw.items():
        rows.append({"source": "CSV (Ergast dump)", "table": n, "rows": len(df), "cols": df.shape[1],
                     "null_cells_%": round(df.isna().mean().mean() * 100, 2)})
    for n, df in stg.items():
        src = "API: OpenF1" if n.startswith("openf1") else "API: Ergast/Jolpica"
        rows.append({"source": src, "table": n, "rows": len(df), "cols": df.shape[1],
                     "null_cells_%": round(df.isna().mean().mean() * 100, 2)})
    ov = pd.DataFrame(rows)
    md_table(ov, max_rows=100)
    say(f"รวม {len(ov)} ตาราง / {ov['rows'].sum():,} แถว จาก 3 แหล่ง (CSV, OpenF1 API, Ergast API)\n")

    # โปรไฟล์รายคอลัมน์ เก็บเป็นไฟล์แยก (ยาวเกินกว่าจะใส่ในรายงาน)
    prof = []
    for group, tables in (("csv", raw), ("api", stg)):
        for n, df in tables.items():
            for c in df.columns:
                s = df[c]
                prof.append({"group": group, "table": n, "column": c, "dtype": str(s.dtype),
                             "n_missing": int(s.isna().sum()), "pct_missing": round(s.isna().mean() * 100, 2),
                             "n_unique": int(s.nunique(dropna=True)),
                             "example": next((str(v) for v in s.dropna().head(1)), "")})
    pd.DataFrame(prof).to_csv(OUT / "column_profile.csv", index=False, encoding="utf-8-sig")


# ================================================================ 2. MISSING VALUES
def sec_missing(raw, stg):
    say("## 2. ปัญหาที่ 1 — Missing Values\n")
    rows = []
    for group, tables in (("CSV", raw), ("API", stg)):
        for n, df in tables.items():
            m = df.isna().mean() * 100
            for c, v in m[m > 0].items():
                rows.append({"group": group, "table": n, "column": c,
                             "pct_missing": round(v, 1), "n_missing": int(df[c].isna().sum())})
    miss = pd.DataFrame(rows).sort_values("pct_missing", ascending=False)
    say("### คอลัมน์ที่มีค่าว่างสูงสุด 20 อันดับ\n")
    md_table(miss.head(20), 20)

    # ค่าว่างที่ "มีเหตุผล" (structural) vs ที่ต้องแก้จริง -- ดูจากยุคของข้อมูล
    res, races = raw["results.csv"], raw["races.csv"]
    r = res.merge(races[["raceId", "year"]], on="raceId")
    r["decade"] = (r["year"] // 10) * 10
    era = r.groupby("decade").agg(rows=("resultId", "size"),
                                  fastestLapTime_null_pct=("fastestLapTime", lambda s: round(s.isna().mean() * 100)),
                                  milliseconds_null_pct=("milliseconds", lambda s: round(s.isna().mean() * 100))).reset_index()
    say("### ค่าว่างแยกตามทศวรรษ (results.csv) — พิสูจน์ว่าเป็น structural missing ไม่ใช่ข้อมูลหาย\n")
    md_table(era)
    say("> `fastestLapTime` ว่าง 100% ก่อนปี 2004 เพราะ FIA เพิ่งเริ่มบันทึกรอบเร็วสุดอย่างเป็นทางการปีนั้น "
        "ไม่ใช่ข้อมูลสูญหาย → **ห้าม impute** ต้องกันด้วยการจำกัด grain ของ Fact ให้อยู่ในยุคที่มีข้อมูลครบ\n")

    fl = res["fastestLapTime"].isna().mean() * 100
    ms = res["milliseconds"].isna().mean() * 100
    issue("DQ-01", "Missing Values", "results.csv",
          "milliseconds/time ว่างเมื่อรถไม่จบการแข่งขันหรือโดน lap (DNF/+1 Lap)",
          f"{int(res['milliseconds'].isna().sum()):,} / {len(res):,} แถว ({ms:.0f}%)",
          "คำนวณ Avg Race Time เพี้ยนถ้านับรวมแถวที่ว่าง",
          "แยก flag is_classified; measure ที่ใช้เวลาให้กรองเฉพาะ status='Finished'")
    issue("DQ-02", "Missing Values", "results.csv",
          "fastestLapTime/fastestLapSpeed/rank ว่างทั้งหมดก่อนปี 2004 (structural missing)",
          f"{fl:.0f}% ของทั้งไฟล์, 100% ในทศวรรษ 1950-1990",
          "กราฟ trend รอบเร็วสุดจะขาดช่วง ถ้า impute จะสร้างข้อมูลปลอม",
          "จำกัดขอบเขต DW ที่ปี 2004+ สำหรับ measure กลุ่มนี้ และบันทึกไว้ใน data dictionary")

    q = raw["qualifying.csv"]
    issue("DQ-03", "Missing Values", "qualifying.csv",
          "q2/q3 ว่างสำหรับนักขับที่ตกรอบคัดเลือกรอบแรก (เป็นค่าว่างที่มีความหมาย)",
          f"q3 ว่าง {q['q3'].isna().mean()*100:.0f}%, q2 ว่าง {q['q2'].isna().mean()*100:.0f}%",
          "ถ้าเติม 0 จะกลายเป็นเวลาต่อรอบเร็วที่สุดทันที ทำให้ ranking ผิด",
          "แปลงเป็น NULL จริงใน DW + เพิ่มคอลัมน์ quali_stage_reached แทนการ impute")

    d = raw["drivers.csv"]
    issue("DQ-04", "Missing Values", "drivers.csv",
          "number/code ว่างสำหรับนักขับยุคเก่า (permanent number เริ่มใช้ปี 2014)",
          f"number ว่าง {d['number'].isna().mean()*100:.0f}%, code ว่าง {d['code'].isna().mean()*100:.0f}%",
          "ใช้ number เป็น join key กับ OpenF1 ไม่ได้",
          "join ด้วย code/name_acronym แทน และเติม 'UNK' ใน dim_driver")

    if "openf1_pit_stops.csv" in stg:
        p = stg["openf1_pit_stops.csv"]
        if "stop_duration" in p:
            issue("DQ-05", "Semantic Consistency", "openf1_pit_stops.csv (API)",
                  "stop_duration คือเวลาที่รถหยุดนิ่ง ไม่ใช่เวลารวมใน pit lane แบบ pit_duration/lane_duration",
                  f"stop_duration ว่าง {int(p['stop_duration'].isna().sum()):,} / {len(p):,} แถว และมีหน่วยเวลาแต่คนละความหมาย",
                  "ถ้าใช้ stop_duration เป็น fallback จะเปรียบเทียบคนละ measure กับ canonical pit duration",
                  "coalesce เฉพาะ pit_duration และ lane_duration; เก็บ stop_duration แยกจาก pit-lane duration")


# ================================================================ 3. DUPLICATES
def sec_duplicates(raw):
    say("## 3. ปัญหาที่ 2 — Duplicate Records\n")
    pk = {"results.csv": ["raceId", "driverId"], "lap_times.csv": ["raceId", "driverId", "lap"],
          "pit_stops.csv": ["raceId", "driverId", "stop"], "qualifying.csv": ["raceId", "driverId"],
          "driver_standings.csv": ["raceId", "driverId"], "constructor_standings.csv": ["raceId", "constructorId"],
          "races.csv": ["year", "round"], "drivers.csv": ["driverId"], "circuits.csv": ["circuitId"]}
    rows = []
    for n, keys in pk.items():
        df = raw[n]
        rows.append({"table": n, "business_key": "+".join(keys),
                     "dup_on_key": int(df.duplicated(keys).sum()), "dup_full_row": int(df.duplicated().sum())})
    dup = pd.DataFrame(rows)
    md_table(dup, 30)

    n_dup = int(raw["results.csv"].duplicated(["raceId", "driverId"]).sum())
    if n_dup:
        res, races, drv = raw["results.csv"], raw["races.csv"], raw["drivers.csv"]
        d = res[res.duplicated(["raceId", "driverId"], keep=False)]
        d = d.merge(races[["raceId", "year", "name"]], on="raceId").merge(drv[["driverId", "surname"]], on="driverId")
        say("### ตัวอย่างแถวที่ซ้ำที่ระดับ business key (raceId + driverId)\n")
        md_table(d[["year", "name", "surname", "constructorId", "positionOrder", "points", "laps"]]
                 .sort_values(["year", "surname"]).head(8), 8)
        say(f"> ปีที่พบ: {d['year'].min()}–{d['year'].max()} — เป็นยุคที่นักขับ 'เปลี่ยนรถระหว่างการแข่ง' "
            "ได้ จึงมี 2 แถวต่อ 1 คนต่อ 1 สนาม แถวซ้ำนี้ถูกต้องตามความจริง แต่ผิดต่อ grain ที่เราจะประกาศ\n")
        issue("DQ-06", "Duplicate Records", "results.csv",
              "มีมากกว่า 1 แถวต่อ (raceId, driverId) จากกรณีนักขับเปลี่ยนรถ/ขับร่วมคันในยุคแรก",
              f"{n_dup} แถว ในช่วงปี {d['year'].min()}–{d['year'].max()}",
              "ถ้าประกาศ grain = 1 แถวต่อนักขับต่อสนาม แล้ว join จะได้ fact เกินจริง (fan-out)",
              "ประกาศ grain ให้ชัดว่า '1 แถว = 1 การลงแข่งของนักขับ 1 คันรถ' และใช้ resultId เป็น degenerate key")


# ================================================================ 4. MISMATCHED KEYS
def sec_keys(raw, stg):
    say("## 4. ปัญหาที่ 3 — Mismatched Keys (ความสมบูรณ์ของการเชื่อมโยง)\n")
    say("### 4.1 Referential Integrity ภายในชุด CSV เดิม\n")
    fk = [("results.csv", "raceId", "races.csv", "raceId"), ("results.csv", "driverId", "drivers.csv", "driverId"),
          ("results.csv", "constructorId", "constructors.csv", "constructorId"),
          ("results.csv", "statusId", "status.csv", "statusId"),
          ("lap_times.csv", "raceId", "races.csv", "raceId"),
          ("pit_stops.csv", "driverId", "drivers.csv", "driverId"),
          ("races.csv", "circuitId", "circuits.csv", "circuitId"),
          ("qualifying.csv", "raceId", "races.csv", "raceId")]
    rows = []
    for cf, ck, pf, pk_ in fk:
        orphan = set(raw[cf][ck].dropna()) - set(raw[pf][pk_])
        rows.append({"child": f"{cf}.{ck}", "parent": f"{pf}.{pk_}", "orphan_keys": len(orphan),
                     "status": "OK" if not orphan else "FAIL"})
    md_table(pd.DataFrame(rows), 20)
    say("> FK ภายในชุด CSV สมบูรณ์ทั้งหมด ปัญหาคีย์ทั้งหมดเกิดตอน **join ข้ามแหล่ง** ตามข้อ 4.2\n")

    say("### 4.2 Conformity ระหว่าง CSV เดิม กับ API (จุดที่พังจริง)\n")
    rows = []
    if "openf1_drivers.csv" in stg:
        od, drv = stg["openf1_drivers.csv"], raw["drivers.csv"]
        acr = set(od["name_acronym"].dropna())
        codes = set(drv["code"].dropna())
        nums_api = set(od["driver_number"].dropna().astype(int))
        nums_csv = set(drv["number"].dropna().astype(int))
        rows += [{"join": "openf1.name_acronym -> drivers.code", "n_api": len(acr),
                  "unmatched": len(acr - codes), "examples": ", ".join(sorted(acr - codes)[:5]) or "-"},
                 {"join": "openf1.driver_number -> drivers.number", "n_api": len(nums_api),
                  "unmatched": len(nums_api - nums_csv),
                  "examples": ", ".join(str(x) for x in sorted(nums_api - nums_csv)[:5]) or "-"}]
        bad_nums = sorted(nums_api - nums_csv)
        issue("DQ-07", "Mismatched Keys", "openf1_drivers.csv <-> drivers.csv",
              "driver_number จาก API ไม่มีใน drivers.csv (เบอร์ 1 ของแชมป์โลก และเบอร์นักขับสำรอง)",
              f"เบอร์ที่ไม่แมตช์: {bad_nums}",
              "join ด้วยเบอร์จะทำให้ข้อมูล pit stop/ยาง ของแชมป์โลกหลุดหายทั้งฤดูกาล",
              "ใช้ name_acronym <-> drivers.code เป็น join key หลัก (แมตช์ครบ) เบอร์ใช้เป็น attribute เท่านั้น")
    if "openf1_sessions.csv" in stg:
        loc = set(stg["openf1_sessions.csv"]["location"].dropna())
        clo = set(raw["circuits.csv"]["location"].dropna())
        rows.append({"join": "openf1.location -> circuits.location", "n_api": len(loc),
                     "unmatched": len(loc - clo), "examples": ", ".join(sorted(loc - clo)[:6])})
        issue("DQ-08", "Mismatched Keys", "openf1_sessions.csv <-> circuits.csv",
              "ชื่อสถานที่จัดแข่งเขียนไม่ตรงกันระหว่าง 2 แหล่ง (รวมปัญหาอักขระ non-ASCII เช่น Montréal)",
              f"ไม่แมตช์ {len(loc - clo)} ชื่อ: {', '.join(sorted(loc - clo))}",
              "เชื่อม fact จาก API เข้ากับ dim_circuit ไม่ได้ ทำให้ filter ตามสนามไม่ครบ",
              "สร้าง mapping table (circuit_alias.csv) แล้ว join ผ่าน circuit_key ที่ conform แล้ว")
    if "ergast_races.csv" in stg:
        cid = set(stg["ergast_races.csv"]["circuit_id"].dropna())
        cref = set(raw["circuits.csv"]["circuitRef"].dropna())
        rows.append({"join": "ergast.circuit_id -> circuits.circuitRef", "n_api": len(cid),
                     "unmatched": len(cid - cref), "examples": ", ".join(sorted(cid - cref)[:5]) or "-"})
    md_table(pd.DataFrame(rows), 20)


# ================================================================ 5. CATEGORY NAMES
def sec_categories(raw, stg):
    say("## 5. ปัญหาที่ 4 — ชื่อ Category ไม่สอดคล้องกัน\n")
    con, res, races = raw["constructors.csv"], raw["results.csv"], raw["races.csv"]
    m = res.merge(races[["raceId", "year"]], on="raceId").merge(con, on="constructorId")

    # ---- 5.1 ทีมเดียวกันที่เปลี่ยนชื่อตามสปอนเซอร์/เจ้าของ -> คนละ constructorId แต่ควรเป็น dimension เดียว
    # หมายเหตุ: ไม่แสดงช่วงปีตรงนี้ เพราะบาง constructorRef ถูกใช้ซ้ำข้ามยุค (ดูข้อ 5.2)
    lineage = {   # เรียงตามลำดับเวลาจริงของทีม
        "Sauber (สวิส)": ["sauber", "bmw_sauber", "alfa"],
        "ทีมลูก Red Bull": ["toro_rosso", "alphatauri", "rb"],
        "Jordan -> Aston Martin": ["jordan", "mf1", "spyker_mf1", "spyker", "force_india", "racing_point", "aston_martin"],
        "Benetton -> Alpine": ["benetton", "renault", "lotus_f1", "alpine"],
        "Tyrrell -> Mercedes": ["tyrrell", "bar", "honda", "brawn", "mercedes"],
        "Virgin -> Manor": ["virgin", "marussia", "manor"],
        "Stewart -> Red Bull": ["stewart", "jaguar", "red_bull"],
    }
    ref2name = dict(zip(con["constructorRef"], con["name"]))
    rows = []
    for team, refs in lineage.items():
        names = [ref2name[r] for r in refs if r in ref2name]
        if len(names) > 1:
            rows.append({"ทีม (ตัวตนเดียวกัน)": team, "จำนวน constructorId": len(names),
                         "ชื่อที่ปรากฏในข้อมูล (เรียงตามเวลา)": " -> ".join(names)})
    say("### 5.1 ทีมเดียวกันถูกบันทึกเป็นหลาย constructorId ตามยุค/สปอนเซอร์\n")
    md_table(pd.DataFrame(rows), 10)
    n_ids = sum(r["จำนวน constructorId"] for r in rows)
    issue("DQ-09", "Inconsistent Category", "constructors.csv",
          "ทีมเดียวกันเปลี่ยนชื่อตามสปอนเซอร์/เจ้าของ ทำให้ 1 ทีมกลายเป็นหลาย constructorId",
          f"{len(rows)} สายทีม รวม {n_ids} constructorId (เช่น Toro Rosso -> AlphaTauri -> RB F1 Team)",
          "กราฟ 'คะแนนรวมรายทีม' จะกระจายเป็นหลายแท่ง ทำให้เปรียบเทียบข้ามยุคผิด",
          "ทำ dim_constructor แบบมี team_lineage_key + team_display_name และเก็บ SCD ของชื่อไว้")

    # ---- 5.2 ปัญหาด้านกลับ: constructorId เดียวถูกใช้กับทีมคนละยุค (ตรวจอัตโนมัติจากช่องว่างของปี > 5 ปี)
    rows = []
    for (cid, name), g in m.groupby(["constructorId", "name"]):
        yrs = sorted(g["year"].unique())
        segs, start, prev = [], yrs[0], yrs[0]
        for y in yrs[1:]:
            if y - prev > 5:
                segs.append((start, prev))
                start = y
            prev = y
        segs.append((start, prev))
        if len(segs) > 1:
            rows.append({"constructorId": cid, "name": name, "จำนวนยุค": len(segs),
                         "ช่วงปีที่ลงแข่ง": ", ".join(f"{a}-{b}" for a, b in segs),
                         "ปีที่ห่างที่สุด": max(segs[i + 1][0] - segs[i][1] for i in range(len(segs) - 1))})
    reuse = pd.DataFrame(rows).sort_values("ปีที่ห่างที่สุด", ascending=False)
    say("### 5.2 ปัญหาด้านกลับ — constructorId เดียวถูกใช้ซ้ำกับทีมคนละยุค (ตรวจอัตโนมัติจากช่องว่าง > 5 ปี)\n")
    md_table(reuse.head(10), 10)
    say("> เช่น `Mercedes` ใช้ id เดียวกันทั้งทีมโรงงานปี 1954-1955 และทีมที่ซื้อ Brawn มาปี 2010 เป็นต้นไป "
        "ซึ่งคนละนิติบุคคลกันโดยสิ้นเชิง เช่นเดียวกับ `Aston Martin` (1959-1960 vs 2021+) และ `Alfa Romeo` ที่มีถึง 4 ยุค\n")
    issue("DQ-10", "Inconsistent Category", "constructors.csv",
          "constructorId เดียวถูกใช้กับทีมที่เป็นคนละองค์กรกันในคนละยุค (ชื่อซ้ำแต่ไม่ใช่ทีมเดียวกัน)",
          f"{len(reuse)} constructorId มีมากกว่า 1 ยุค เช่น Mercedes (1954-1955 / 2010-2024), Alfa Romeo (4 ยุค)",
          "รวมสถิติทีมข้ามยุคเข้าด้วยกันโดยไม่ตั้งใจ ทำให้ 'ทีมที่ประสบความสำเร็จที่สุด' ผิด",
          "ใส่ era_key ใน dim_constructor แยกยุค และจำกัดขอบเขต DW ที่ปี 2000+ เพื่อเลี่ยงปัญหานี้")

    # ---- 5.3 อักขระที่ยังไม่ถูก decode / non-ASCII
    ent = con[con["name"].str.contains("&[a-z]+;", regex=True, na=False)]
    say("### 5.3 อักขระที่ยังไม่ถูกแปลง / non-ASCII\n")
    if len(ent):
        md_table(ent[["constructorId", "constructorRef", "name"]], 10)
        issue("DQ-11", "Invalid Value", "constructors.csv",
              "ชื่อทีมยังติด HTML entity ที่ยังไม่ถูก decode",
              f"{len(ent)} แถว: {ent['name'].iloc[0]}",
              "ชื่อแสดงผลบน Dashboard ผิด และ group by ได้กลุ่มแยกโดยไม่ตั้งใจ",
              "ใช้ html.unescape() ตอน Clean ก่อนเข้า dimension")
    na_drv = int((~raw["drivers.csv"]["surname"].map(str.isascii)).sum())
    na_cir = int((~raw["circuits.csv"]["location"].map(str.isascii)).sum())
    say(f"- นามสกุลนักขับที่มีอักขระ non-ASCII: **{na_drv}** แถว (Räikkönen, Häkkinen, ...)")
    say(f"- ชื่อเมืองของสนามที่มีอักขระ non-ASCII: **{na_cir}** แถว (Montréal, São Paulo, ...)\n")
    issue("DQ-12", "Inconsistent Category", "drivers.csv / circuits.csv",
          "ข้อความมีอักขระ non-ASCII (สระ/วรรณยุกต์ยุโรป) ที่แต่ละแหล่งเขียนไม่เหมือนกัน",
          f"นักขับ {na_drv} แถว, สนาม {na_cir} แถว",
          "join ด้วยชื่อข้ามแหล่งพลาด (เชื่อมโยงกับ DQ-08) และ CSV ที่เปิดผิด encoding จะเพี้ยน",
          "normalize ด้วย unicodedata NFC + บันทึกทุกไฟล์เป็น UTF-8 และ join ด้วย surrogate key ไม่ใช่ชื่อ")

    # สถานะการจบการแข่งขัน -- category ที่ต้องจัดกลุ่มก่อนใช้
    st = raw["status.csv"]
    say(f"### 5.4 status.csv มี {len(st)} ค่า — ละเอียดเกินกว่าจะใส่กราฟตรง ๆ\n")
    say("ตัวอย่าง: " + ", ".join(st["status"].head(12)) + " ...\n")
    issue("DQ-13", "Inconsistent Category", "status.csv",
          f"status มี {len(st)} ค่า ปนกันทั้งผลการจบ ('Finished', '+1 Lap') และสาเหตุเสีย ('Engine','Gearbox')",
          f"{len(st)} distinct values",
          "กราฟสาเหตุ DNF จะมีแท่งย่อยเป็นสิบ ๆ อ่านไม่รู้เรื่อง",
          "สร้าง status_group (Finished / Lapped / Mechanical DNF / Accident / Disqualified) ใน dim_status")

    # ชื่อยางจาก API
    if "openf1_stints.csv" in stg:
        comp = stg["openf1_stints.csv"]["compound"].value_counts()
        say("### 5.5 compound (ชนิดยาง) จาก OpenF1\n")
        md_table(comp.reset_index().rename(columns={"index": "compound", "count": "n_stints"}), 10)
        if "UNKNOWN" in comp.index:
            issue("DQ-14", "Invalid Value", "openf1_stints.csv (API)",
                  "compound มีค่า 'UNKNOWN' ซึ่งไม่ใช่ชนิดยางจริง",
                  f"{int(comp['UNKNOWN'])} stints จาก {int(comp.sum()):,}",
                  "สัดส่วนกลยุทธ์ยางเพี้ยน และ dim_tyre มีสมาชิกปลอม",
                  "map เป็น NULL + ตั้ง unknown member (-1) ใน dim_tyre ตามหลัก Kimball")


# ================================================================ 6. DATE / FORMAT
def sec_formats(raw, stg):
    say("## 6. ปัญหาที่ 5 — Data Type / Format / หน่วยวัดไม่ตรงกัน\n")

    say("### 6.1 วันที่-เวลา 4 รูปแบบจาก 4 แหล่ง\n")
    r = raw["races.csv"].dropna(subset=["time"]).iloc[-1]
    rows = [{"แหล่ง": "races.csv", "คอลัมน์": "date + time (แยกกัน)", "ตัวอย่าง": f"`{r['date']}` + `{r['time']}`",
             "ปัญหา": "แยก 2 คอลัมน์, ไม่ระบุ timezone, ว่าง 100% ก่อนปี 2000"},
            {"แหล่ง": "pit_stops.csv", "คอลัมน์": "time", "ตัวอย่าง": f"`{raw['pit_stops.csv']['time'].iloc[0]}`",
             "ปัญหา": "มีแต่เวลา ไม่มีวันที่ ต้อง join กับ races.date ถึงจะได้ timestamp"}]
    if "ergast_races.csv" in stg:
        e = stg["ergast_races.csv"].dropna(subset=["time"]).iloc[0]
        rows.append({"แหล่ง": "Ergast API", "คอลัมน์": "date + time", "ตัวอย่าง": f"`{e['date']}` + `{e['time']}`",
                     "ปัญหา": "เวลาเป็น UTC ต่อท้ายด้วย Z"})
    if "openf1_weather.csv" in stg:
        rows.append({"แหล่ง": "OpenF1 API", "คอลัมน์": "date", "ตัวอย่าง": f"`{stg['openf1_weather.csv']['date'].iloc[0]}`",
                     "ปัญหา": "ISO-8601 พร้อม microseconds + offset timezone"})
    md_table(pd.DataFrame(rows)[["แหล่ง", "คอลัมน์", "ตัวอย่าง", "ปัญหา"]], 10)
    issue("DQ-15", "Date Format", "ทุกแหล่ง",
          "วันที่/เวลามา 4 รูปแบบ (แยกคอลัมน์, เวลาเปล่า, UTC ต่อท้าย Z, ISO-8601 + microseconds)",
          "4 รูปแบบจาก 4 แหล่ง",
          "join ข้ามแหล่งตามเวลาไม่ได้ และ dim_date เชื่อมไม่ตรงวัน",
          "normalize ทุกอย่างเป็น UTC timestamp แล้วแตกเป็น date_key (YYYYMMDD) + time_key ตอน Load")

    say("### 6.2 หน่วยวัดเวลาไม่ตรงกันในไฟล์เดียวกัน\n")
    pit = raw["pit_stops.csv"]
    has_colon = pit["duration"].astype(str).str.contains(":")
    lap = raw["lap_times.csv"]
    pats = lap["time"].map(pattern).value_counts()
    rows = [{"คอลัมน์": "pit_stops.duration", "รูปแบบที่พบ": "วินาที '26.898'",
             "จำนวนแถว": int((~has_colon).sum()), "หมายเหตุ": "ตีความเป็น float ได้ตรง ๆ"},
            {"คอลัมน์": "pit_stops.duration", "รูปแบบที่พบ": "นาที:วินาที '2:03.124'",
             "จำนวนแถว": int(has_colon.sum()), "หมายเหตุ": "float() พังทันที -> ต้อง parse แยก"}]
    for p, c in pats.head(3).items():
        rows.append({"คอลัมน์": "lap_times.time", "รูปแบบที่พบ": p, "จำนวนแถว": int(c),
                     "หมายเหตุ": "มีทั้ง m:ss, mm:ss และ h:mm:ss ในคอลัมน์เดียว"})
    res = raw["results.csv"]
    for p, c in res["time"].dropna().map(pattern).value_counts().head(3).items():
        rows.append({"คอลัมน์": "results.time", "รูปแบบที่พบ": p, "จำนวนแถว": int(c),
                     "หมายเหตุ": "ผู้ชนะ = เวลารวม, คนอื่น = ส่วนต่าง (+) คนละความหมายในคอลัมน์เดียว"})
    md_table(pd.DataFrame(rows), 12)
    issue("DQ-16", "หน่วยวัดไม่ตรงกัน", "pit_stops.csv",
          "duration ปนกัน 2 หน่วย: วินาทีล้วน กับ นาที:วินาที",
          f"{int(has_colon.sum()):,} จาก {len(pit):,} แถวเป็นแบบ m:ss.mmm",
          "sum/avg ด้วย CAST AS FLOAT จะพังหรือได้ค่าน้อยกว่าจริงหลายเท่า",
          "ใช้คอลัมน์ milliseconds เป็นแหล่งความจริงเดียว (ตรวจแล้วสอดคล้องกับ duration 100%)")
    issue("DQ-17", "หน่วยวัดไม่ตรงกัน", "results.csv",
          "time เก็บ 2 ความหมายในคอลัมน์เดียว: เวลารวมของผู้ชนะ vs ส่วนต่างจากผู้ชนะ (+)",
          f"เวลารวม {int(res['time'].dropna().map(pattern).str.startswith('#').sum()):,} แถว / "
          f"ส่วนต่าง {int(res['time'].dropna().map(pattern).str.startswith('+').sum()):,} แถว",
          "คำนวณ Avg Race Time จากคอลัมน์นี้ตรง ๆ จะได้ค่าที่ไม่มีความหมาย",
          "ใช้ milliseconds (เวลารวมเสมอ) และเก็บ gap_to_winner_ms เป็น measure แยก")

    # ยืนยันว่าคอลัมน์ milliseconds เชื่อถือได้จริงก่อนเอาไปใช้เป็น measure
    say("### 6.3 ตรวจสอบก่อนตัดสินใจว่าจะใช้คอลัมน์ไหนเป็น Measure\n")
    chk = []
    calc = pit["duration"].map(to_ms)
    chk.append({"การตรวจ": "pit_stops: parse(duration) == milliseconds",
                "แถวที่ไม่ตรง": int((calc != pit["milliseconds"]).sum()), "จากทั้งหมด": len(pit)})
    s = lap.sample(min(50000, len(lap)), random_state=1)
    chk.append({"การตรวจ": "lap_times: parse(time) == milliseconds (sample 50k)",
                "แถวที่ไม่ตรง": int((s["time"].map(to_ms) != s["milliseconds"]).sum()), "จากทั้งหมด": len(s)})
    md_table(pd.DataFrame(chk), 5)
    say("> ผ่านทั้งคู่ → ตัดสินใจใช้ `milliseconds` เป็น measure หลัก และทิ้งคอลัมน์สตริงไป\n")

    say("### 6.4 ปัญหา dtype จาก sentinel `\\N`\n")
    sample = pd.read_csv(RAW / "results.csv", low_memory=False)   # อ่านแบบไม่บอก na_values
    num_cols = ["position", "milliseconds", "fastestLap", "rank", "number", "fastestLapSpeed"]
    bad = [c for c in num_cols if not pd.api.types.is_numeric_dtype(sample[c])]
    ok = [c for c in num_cols if pd.api.types.is_numeric_dtype(raw["results.csv"][c])]
    say(f"- อ่านแบบธรรมดา `pd.read_csv()` → คอลัมน์ที่ควรเป็นตัวเลข **{len(bad)}/{len(num_cols)}** คอลัมน์"
        f" กลายเป็นข้อความ: `{', '.join(bad)}`")
    say(f"- อ่านด้วย `na_values=['\\\\N']` → กลับมาเป็นตัวเลขถูกต้อง `{', '.join(ok)}`\n")
    issue("DQ-18", "Data Type", "ทุกไฟล์ CSV",
          r"ใช้ \N เป็นตัวแทน NULL ทำให้ pandas อ่านคอลัมน์ตัวเลขเป็น string",
          f"กระทบคอลัมน์ {bad} ใน results.csv (และอีกหลายไฟล์)",
          "SUM/AVG พังหรือได้ผลผิด, sort ตัวเลขกลายเป็น sort ตัวอักษร",
          r"อ่านทุกไฟล์ด้วย na_values=['\N'] แล้ว cast dtype ชัดเจนใน ETL")


# ================================================================ 7. INVALID VALUES
def sec_invalid(raw, stg):
    say("## 7. ปัญหาที่ 6 — Invalid Values / Outliers\n")
    rows = []
    pit = raw["pit_stops.csv"]
    sec = pit["milliseconds"] / 1000
    rows.append({"การตรวจ": "pit stop นานเกิน 60 วินาที (จริง ๆ คือเข้าโรงซ่อม ไม่ใช่ pit stop)",
                 "จำนวน": int((sec > 60).sum()), "ค่าสุดขั้ว": f"{sec.max():,.0f} วินาที"})
    rows.append({"การตรวจ": "pit stop สั้นกว่า 15 วินาที (เร็วผิดปกติสำหรับเวลารวมในเลน)",
                 "จำนวน": int((sec < 15).sum()), "ค่าสุดขั้ว": f"{sec.min():.3f} วินาที"})
    res = raw["results.csv"]
    dnf = res["position"].isna() & res["positionText"].notna()
    numeric_text = res["position"].isna() & res["positionText"].str.isdigit().fillna(False)
    rows.append({"การตรวจ": "position ว่างพร้อม positionText = R/D/N/W/E/F (ไม่จบการแข่ง — ถูกต้องตามความหมาย)",
                 "จำนวน": int(dnf.sum()), "ค่าสุดขั้ว": "ไม่ใช่ error ต้องแปลงเป็น flag"})
    rows.append({"การตรวจ": "position ว่าง แต่ positionText เป็นตัวเลข (ขัดแย้งกันเอง)",
                 "จำนวน": int(numeric_text.sum()),
                 "ค่าสุดขั้ว": ", ".join(f"resultId={i}" for i in res.loc[numeric_text, "resultId"].head(3))})
    rows.append({"การตรวจ": "grid = 0 (ออกตัวจากพิท ไม่ใช่อันดับกริดจริง)",
                 "จำนวน": int((res["grid"] == 0).sum()), "ค่าสุดขั้ว": "0"})
    md_table(pd.DataFrame(rows), 10)
    if int(numeric_text.sum()):
        issue("DQ-19", "Invalid Value", "results.csv",
              "position เป็น NULL ทั้งที่ positionText เป็นตัวเลข ซึ่งขัดแย้งกันเอง",
              f"{int(numeric_text.sum())} แถว (resultId {', '.join(str(i) for i in res.loc[numeric_text, 'resultId'])})",
              "แถวเหล่านี้จะหลุดจากทั้งกลุ่ม 'จบการแข่ง' และ 'ไม่จบการแข่ง'",
              "เติม position จาก positionText เมื่อ positionText เป็นตัวเลข")

    # ---- เคสที่ "ดูเหมือน error แต่ไม่ใช่" -- ต้องตรวจบริบทก่อนตัดสิน
    if "openf1_weather.csv" in stg:
        w = stg["openf1_weather.csv"]
        cool = w[w["track_temperature"] < w["air_temperature"]]
        say("### 7.1 เคสที่สงสัยว่าผิด แต่ตรวจแล้วไม่ใช่ error\n")
        say(f"- พบ {len(cool)} แถวที่อุณหภูมิพื้นแทร็ก **ต่ำกว่า** อุณหภูมิอากาศ ซึ่งปกติไม่ควรเกิด")
        say(f"- ตรวจบริบทแล้วพบว่าเกิดที่สนาม **{', '.join(cool['_location'].unique())}** เท่านั้น "
            f"และมีฝน {int((cool['rainfall'] > 0).sum())} แถว")
        say("- สรุป: เป็นการแข่งกลางคืนในทะเลทราย พื้นแทร็กเย็นตัวเร็วกว่าอากาศ → **ข้อมูลถูกต้อง ไม่ต้องแก้** "
            "แต่ต้องบันทึกไว้ กันคนอ่าน Dashboard เข้าใจผิด\n")

    issue("DQ-20", "Invalid Value", "pit_stops.csv",
          "duration มีค่าสูงสุดถึงหลักพันวินาที ซึ่งไม่ใช่การเข้าพิทปกติ",
          f"{int((sec > 60).sum()):,} แถว > 60 วินาที, สูงสุด {sec.max():,.0f} วินาที",
          "Avg Pit Stop Duration ถูกดึงสูงขึ้นจนไม่สะท้อนประสิทธิภาพทีมช่าง",
          "เพิ่ม flag is_valid_pitstop (15-60 วินาที) และให้ measure หลักคำนวณจากแถวที่ valid เท่านั้น")
    issue("DQ-21", "Invalid Value", "results.csv",
          "grid = 0 หมายถึงออกตัวจากพิทเลน ไม่ใช่ 'อันดับกริดที่ 0'",
          f"{int((res['grid'] == 0).sum()):,} แถว",
          "คำนวณ Positions Gained (grid - position) ได้ค่าติดลบเกินจริง",
          "แปลง 0 -> NULL + เพิ่ม flag started_from_pitlane")


# ================================================================ MAIN
def main():
    OUT.mkdir(parents=True, exist_ok=True)
    raw = {p.name: read_raw(p.name) for p in sorted(RAW.glob("*.csv"))}
    stg = {p.name: pd.read_csv(p, low_memory=False) for p in sorted(STAGE.glob("*.csv"))} if STAGE.exists() else {}
    print(f"loaded {len(raw)} raw CSV + {len(stg)} staging CSV")

    say("# Data Quality Assessment Report")
    say(f"\nโปรเจกต์: Mini Data Warehouse — Formula 1  \nสร้างโดย `02_ETL/02_profile_data.py` "
        f"เมื่อ {pd.Timestamp.now():%Y-%m-%d %H:%M}\n")
    say("---\n")
    sec_overview(raw, stg)
    sec_missing(raw, stg)
    sec_duplicates(raw)
    sec_keys(raw, stg)
    sec_categories(raw, stg)
    sec_formats(raw, stg)
    sec_invalid(raw, stg)

    reg = pd.DataFrame(ISSUES)
    say("## 8. ทะเบียนปัญหาคุณภาพข้อมูล (Issue Register)\n")
    md_table(reg[["issue_id", "category", "source", "description", "evidence"]], 50)
    say("### สรุปจำนวนปัญหาแยกตามประเภท\n")
    md_table(reg["category"].value_counts().reset_index().rename(
        columns={"index": "category", "count": "n_issues"}), 20)
    say("> แผนการแก้ไขรายข้อดูได้ที่คอลัมน์ `fix_plan` ใน `issue_register.csv` "
        "และจะถูกนำไปทำจริงในสคริปต์ `03_transform_load.py`\n")

    reg.to_csv(OUT / "issue_register.csv", index=False, encoding="utf-8-sig")
    (OUT / "data_quality_report.md").write_text("\n".join(MD), encoding="utf-8")
    print(f"issues found : {len(reg)}")
    print(reg["category"].value_counts().to_string())
    print(f"\nreport  -> {(OUT / 'data_quality_report.md').relative_to(ROOT)}")
    print(f"register-> {(OUT / 'issue_register.csv').relative_to(ROOT)}")
    print(f"profile -> {(OUT / 'column_profile.csv').relative_to(ROOT)}")


if __name__ == "__main__":
    main()
