#!/usr/bin/env python3
"""
Mandatory Automated Audit & Reconciliation Gate for iBox Nasional Dashboard.
Exits with code 0 ONLY if ALL data, formula, syntax, date, and UI/UX checks pass.
Run before every git commit/push!
"""
import json
import re
import subprocess
import sys
import os
from collections import defaultdict

HTML_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "index.html"))


def fail(msg):
    print(f"  [FAIL] {msg}")
    return False


def ok(msg):
    print(f"  [OK]   {msg}")
    return True


def main():
    passed = True
    print("=== iBox Nasional Mandatory Audit Gate ===")
    html = open(HTML_PATH, encoding="utf-8").read()

    # 1. JS Syntax check via Node
    node_code = r"""
const fs = require("fs");
const html = fs.readFileSync(process.argv[1], "utf8");
const scripts = [...html.matchAll(/<script(?![^>]*src=)[^>]*>([\s\S]*?)<\/script>/g)];
if (!scripts.length) { console.error("No inline scripts found"); process.exit(1); }
scripts.forEach((m, i) => { new Function(m[1]); });
console.log(scripts.length);
"""
    res = subprocess.run(["node", "-e", node_code, HTML_PATH], capture_output=True, text=True)
    if res.returncode != 0:
        passed &= fail(f"JS syntax error: {res.stderr.strip()}")
    else:
        passed &= ok(f"JS syntax valid ({res.stdout.strip()} inline script blocks)")

    # Extract RAW_DATA
    m_raw = re.search(r"const\s+RAW_DATA\s*=\s*(\{.*?\});\s*\n", html, re.S)
    if not m_raw:
        fail("RAW_DATA JSON not found in index.html")
        sys.exit(1)
    raw = json.loads(m_raw.group(1))
    meta = raw["meta"]
    max_date = meta.get("maxDate", "")
    latest_date = meta.get("latestDate", "")

    # 2. Meta & Daily date sync
    if not max_date or max_date != latest_date:
        passed &= fail(f"meta.maxDate ({max_date}) != meta.latestDate ({latest_date})")
    else:
        passed &= ok(f"meta.maxDate == meta.latestDate == {max_date}")

    daily_dec = [d for d in raw["daily"] if d["d"].startswith(max_date[:7])]
    if not daily_dec or daily_dec[-1]["d"] != max_date:
        passed &= fail(f"RAW_DATA.daily last date ({daily_dec[-1]['d'] if daily_dec else 'NONE'}) != {max_date}")
    else:
        passed &= ok(f"RAW_DATA.daily covers {len(daily_dec)} days up to {max_date}")

    # Check for multi-org pollution spikes in daily (normal iBox daily iP is < 5500, tel < 4500)
    spikes = [(d["d"], d["ip"], d["tel"]) for d in daily_dec if d["ip"] > 5500 or d["tel"] > 4500]
    if spikes:
        passed &= fail(f"Possible multi-org (Erafone/NASA) spike in RAW_DATA.daily: {spikes}")
    else:
        passed &= ok("RAW_DATA.daily clean (no multi-org Erafone/NASA spikes)")

    # 2b. Verify per-store daily array (store.dly) covers up to meta.maxDate (used by Calendar)
    daily_dates = [x["d"] for x in raw.get("daily", [])]
    max_d_idx = daily_dates.index(max_date) if max_date in daily_dates else -1
    stores_with_max_dly = sum(
        1 for s in raw["stores"]
        if any(s["dly"][i] == max_d_idx for i in range(0, len(s.get("dly") or []), 11))
    ) if max_d_idx >= 0 else 0
    if stores_with_max_dly < 150:
        passed &= fail(f"store.dly stale: only {stores_with_max_dly} stores have entries for {max_date}")
    else:
        passed &= ok(f"store.dly synced up to {max_date} ({stores_with_max_dly} stores active on maxDate)")

    # 3. Operator 3-way reconciliation across ALL stores & Area Ade Fajri
    stores = raw["stores"]
    ade_saps = {s["sap"] for s in stores if s.get("tsh") and "ade fajri" in s["tsh"].lower()}
    op_dly = raw.get("opDly", {})
    op_skus = raw.get("opSkus", [])

    # Aggregate opSkus for active month ("dec")
    sku_by_sap = defaultdict(lambda: [0, 0, 0, 0, 0, 0])  # isq,isv,xlq,xlv,tsq,tsv
    bad_tenors = set()
    for r in op_skus:
        if r[0] != "dec":
            continue
        sap, prov, ten, q, v = r[1], r[2], r[3], r[6], r[7]
        if ten not in ("6M", "12M", "24M", "Lainnya"):
            bad_tenors.add(ten)
        arr = sku_by_sap[sap]
        if prov == "ISAT":
            arr[0] += q; arr[1] += v
        elif prov == "XL":
            arr[2] += q; arr[3] += v
        elif prov == "TSEL":
            arr[4] += q; arr[5] += v

    if bad_tenors:
        passed &= fail(f"Invalid opSkus tenor labels found: {bad_tenors} (expected 6M/12M/24M/Lainnya)")
    else:
        passed &= ok("opSkus tenor labels clean (6M/12M/24M/Lainnya)")

    # Aggregate opDly for Dec 1..max_date and active week (computed dynamically from maxDate & wCurDays)
    import datetime as _dt
    _max_d = _dt.date.fromisoformat(max_date)
    _w_days = int(meta.get("wCurDays", 1))
    w_cur_start = (_max_d - _dt.timedelta(days=_w_days - 1)).isoformat()
    dly_by_sap = defaultdict(lambda: [0, 0, 0])       # ts, is, xl
    dly_wcur_by_sap = defaultdict(lambda: [0, 0, 0])  # ts, is, xl
    for sap, dm in op_dly.items():
        for dt, vals in dm.items():
            if max_date[:7] + "-01" <= dt <= max_date:
                dly_by_sap[sap][0] += vals[0]
                dly_by_sap[sap][1] += vals[1]
                dly_by_sap[sap][2] += vals[2]
                if w_cur_start <= dt <= max_date:
                    dly_wcur_by_sap[sap][0] += vals[0]
                    dly_wcur_by_sap[sap][1] += vals[1]
                    dly_wcur_by_sap[sap][2] += vals[2]

    mismatches_sku = []
    mismatches_dly = []
    mismatches_vas = []
    for s in stores:
        sap = s["sap"]
        d = s["dec"]
        isq, isv, xlq, xlv, tsq, tsv, telq, telv = d[14:22]
        if telq != isq + xlq + tsq or telv != isv + xlv + tsv:
            mismatches_sku.append((sap, "tel_sum_mismatch"))
        sk = sku_by_sap[sap]
        if [isq, isv, xlq, xlv, tsq, tsv] != sk:
            mismatches_sku.append((sap, [isq, isv, xlq, xlv, tsq, tsv], sk))
        dl = dly_by_sap[sap]
        if [tsq, isq, xlq] != dl:
            mismatches_dly.append((sap, [tsq, isq, xlq], dl))
        vw = s.get("vas_w")
        if vw and len(vw) >= 10:
            # vw[7]=ISAT, vw[8]=XL, vw[9]=TSEL
            if [vw[9][2], vw[7][2], vw[8][2]] != dly_wcur_by_sap[sap]:
                mismatches_vas.append((sap, [vw[9][2], vw[7][2], vw[8][2]], dly_wcur_by_sap[sap]))

    if mismatches_sku:
        passed &= fail(f"stores.dec vs opSkus mismatch on {len(mismatches_sku)} stores (first 3: {mismatches_sku[:3]})")
    else:
        passed &= ok(f"stores.dec[14..21] == opSkus dec (Qty & Value Rp) across ALL {len(stores)} stores")

    if mismatches_dly:
        passed &= fail(f"stores.dec vs opDly mismatch on {len(mismatches_dly)} stores (first 3: {mismatches_dly[:3]})")
    else:
        passed &= ok(f"stores.dec[14..18] == opDly (1-{max_date[-2:]} Des) across ALL {len(stores)} stores")

    if mismatches_vas:
        passed &= fail(f"stores.vas_w W_cur vs opDly W_cur mismatch on {len(mismatches_vas)} stores (first 3: {mismatches_vas[:3]})")
    else:
        passed &= ok(f"stores.vas_w active week == opDly active week across ALL {len(stores)} stores")

    # 4. Area Ade Fajri Staff & storeSkus reconciliation
    ade_stores = [s for s in stores if s["sap"] in ade_saps]
    st_ip = sum(s["dec"][4] for s in ade_stores)
    st_tec = sum(s["dec"][12] for s in ade_stores)
    st_tel = sum(s["dec"][20] for s in ade_stores)
    st_isq = sum(s["dec"][14] for s in ade_stores)
    st_isv = sum(s["dec"][15] for s in ade_stores)
    st_xlq = sum(s["dec"][16] for s in ade_stores)
    st_xlv = sum(s["dec"][17] for s in ade_stores)
    st_tsq = sum(s["dec"][18] for s in ade_stores)
    st_tsv = sum(s["dec"][19] for s in ade_stores)

    ade_staff = [r for r in raw.get("allStaff", []) if r[2] in ade_saps]
    sf_ip = sum(r[17] for r in ade_staff)
    sf_tec = sum(r[19] for r in ade_staff)
    sf_tel = sum(r[20] for r in ade_staff)

    if (st_ip, st_tec, st_tel) != (sf_ip, sf_tec, sf_tel):
        passed &= fail(f"Ade Fajri allStaff ({sf_ip},{sf_tec},{sf_tel}) != stores.dec ({st_ip},{st_tec},{st_tel})")
    else:
        passed &= ok(f"Ade Fajri allStaff == stores.dec (iP={st_ip}, Bolttech={st_tec}, Operator={st_tel})")

    # Verify allStaff Dec MTD 5-cat (r[23]) matches stores.c5d (iPhone, iPad, Mac, AirPods, Watch)
    st_c5d_5 = [sum((s["c5d"][i][0] if s.get("c5d") and len(s["c5d"]) >= 5 else 0) for s in ade_stores) for i in range(5)]
    sf_c5d_5 = [sum((r[23][i] if len(r) > 23 and len(r[23]) >= 5 else 0) for r in ade_staff) for i in range(5)]
    if not all(abs(a - b) <= 2 for a, b in zip(st_c5d_5, sf_c5d_5)):
        passed &= fail(f"Ade Fajri allStaff Dec MTD 5-cat ({sf_c5d_5}) != stores.c5d ({st_c5d_5})")
    else:
        passed &= ok(f"Ade Fajri allStaff Dec MTD 5-cat == stores.c5d ({sf_c5d_5})")

    # Verify allStaff w50/w51 [2..6] matches stores.c5w [0..4] / [5..9] qty (<=2 tol for blank-NIK returns; catches any AirPods/Watch index shift)
    st_w50_5 = [sum((s["c5w"][i][0] if s.get("c5w") and len(s["c5w"]) >= 10 else 0) for s in ade_stores) for i in range(5)]
    st_w51_5 = [sum((s["c5w"][5 + i][0] if s.get("c5w") and len(s["c5w"]) >= 10 else 0) for s in ade_stores) for i in range(5)]
    sf_w50_5 = [sum((r[24][2 + i] if len(r) > 24 and len(r[24]) >= 7 else 0) for r in ade_staff) for i in range(5)]
    sf_w51_5 = [sum((r[25][2 + i] if len(r) > 25 and len(r[25]) >= 7 else 0) for r in ade_staff) for i in range(5)]
    w50_ok = all(abs(a - b) <= 2 for a, b in zip(st_w50_5, sf_w50_5))
    w51_ok = all(abs(a - b) <= 2 for a, b in zip(st_w51_5, sf_w51_5))
    if not (w50_ok and w51_ok):
        passed &= fail(f"Ade Fajri allStaff w50/w51 5-cat ({sf_w50_5} / {sf_w51_5}) != stores.c5w ({st_w50_5} / {st_w51_5})")
    else:
        passed &= ok(f"Ade Fajri allStaff w50/w51 5-cat == stores.c5w (W50={sf_w50_5}, W51={sf_w51_5})")

    # Verify allStaff Bolttech 12M + 24M == total Bolttech
    sf_t12 = sum((r[31][2][0] if len(r) > 31 and len(r[31]) >= 3 else 0) for r in ade_staff)
    sf_t24 = sum((r[31][2][1] if len(r) > 31 and len(r[31]) >= 3 else 0) for r in ade_staff)
    if sf_t12 + sf_t24 != sf_tec:
        passed &= fail(f"Ade Fajri allStaff Bolttech 12M({sf_t12})+24M({sf_t24}) != total({sf_tec})")
    else:
        passed &= ok(f"Ade Fajri allStaff Bolttech 12M+24M == total ({sf_t12}+{sf_t24}={sf_tec})")

    # Verify allStaff Operator provider split r[32][2] ([tsq,tsv,isq,isv,xlq,xlv]) == stores.dec (tsq,isq,xlq)
    sf_tsq = sum((r[32][2][0] if len(r) > 32 and len(r[32]) >= 3 else 0) for r in ade_staff)
    sf_isq = sum((r[32][2][2] if len(r) > 32 and len(r[32]) >= 3 else 0) for r in ade_staff)
    sf_xlq = sum((r[32][2][4] if len(r) > 32 and len(r[32]) >= 3 else 0) for r in ade_staff)
    if (sf_tsq, sf_isq, sf_xlq) != (st_tsq, st_isq, st_xlq):
        passed &= fail(f"Ade Fajri allStaff Operator split (TSEL={sf_tsq},ISAT={sf_isq},XL={sf_xlq}) != stores.dec ({st_tsq},{st_isq},{st_xlq})")
    else:
        passed &= ok(f"Ade Fajri allStaff Operator split == stores.dec (TSEL={sf_tsq}, ISAT={sf_isq}, XL={sf_xlq})")

    # storeSkus.d iPhone check
    cat_names = raw["skuCats"]
    art_cat = raw["artCat"]
    ip_ais = {i for i, a in enumerate(art_cat) if cat_names[a[3]] == "DEV:IPHONE"}
    sk_ip = 0
    for sap in ade_saps:
        flat = raw.get("storeSkus", {}).get("d", {}).get(sap, [])
        for i in range(0, len(flat), 4):
            if flat[i] in ip_ais:
                sk_ip += flat[i + 1]
    if sk_ip != st_ip:
        passed &= fail(f"Ade Fajri storeSkus.d iPhone ({sk_ip}) != stores.dec ({st_ip})")
    else:
        passed &= ok(f"Ade Fajri storeSkus.d iPhone == stores.dec ({sk_ip})")

    # Verify stores.c5dw active week == stores.c5w[5..9] across ALL stores
    c5dw_bad = []
    for s in stores:
        c5w = s.get("c5w", [])
        c5dw = s.get("c5dw", [])
        if len(c5w) >= 10 and len(c5dw) >= 5:
            for ci in range(5):
                if c5dw[ci][-1] != c5w[5 + ci]:
                    c5dw_bad.append(s["sap"])
                    break
    if c5dw_bad:
        passed &= fail(f"stores.c5dw active week != stores.c5w[5..9] in {len(c5dw_bad)} stores (e.g. {c5dw_bad[:5]})")
    else:
        passed &= ok(f"stores.c5dw active week == stores.c5w[5..9] across ALL {len(stores)} stores")

    # Verify Ade Fajri allStaff Acc (qty & val) == stores.dec[8..9]
    st_acc_q = sum(s["dec"][8] for s in ade_stores)
    st_acc_v = sum(s["dec"][9] for s in ade_stores)
    sf_acc_q = sum(r[18] for r in ade_staff)
    sf_acc_v = sum((r[26][2] if len(r) > 26 and len(r[26]) >= 3 else 0) for r in ade_staff)
    if sf_acc_q != st_acc_q or sf_acc_v != st_acc_v:
        passed &= fail(f"Ade Fajri allStaff Acc ({sf_acc_q}, {sf_acc_v:,}) != stores.dec ({st_acc_q}, {st_acc_v:,})")
    else:
        passed &= ok(f"Ade Fajri allStaff Acc == stores.dec ({sf_acc_q} pcs, Rp {sf_acc_v:,})")

    # Verify allStaff r[27] (tecLast), r[28] (opLast), and r[34][2] (opInc) sanity
    bad_tec_last = [r[0] for r in raw.get("allStaff", []) if r[19] == 0 and r[27] == max_date]
    bad_op_last = [r[0] for r in raw.get("allStaff", []) if r[20] == 0 and r[28] == max_date]
    bad_op_inc = [r[0] for r in raw.get("allStaff", []) if r[2] != "__NON_STO__" and r[20] == 0 and len(r) > 34 and (r[34][2] or 0) > 0]
    missing_op_inc = [r[0] for r in raw.get("allStaff", []) if r[2] != "__NON_STO__" and r[20] > 0 and (len(r) <= 34 or (r[34][2] or 0) <= 0)]
    if bad_tec_last or bad_op_last:
        passed &= fail(f"allStaff tecLast/opLast corrupted (tecLast on 0-tec={len(bad_tec_last)}, opLast on 0-op={len(bad_op_last)})")
    else:
        passed &= ok("allStaff tecLast (r[27]) & opLast (r[28]) consistent with Dec sales")
    if bad_op_inc or missing_op_inc:
        passed &= fail(f"allStaff opInc r[34][2] invalid (0-op contaminated={len(bad_op_inc)}, active-op missing={len(missing_op_inc)})")
    else:
        passed &= ok("allStaff opInc (r[34][2]) 100% populated & clean across all active Operator EROs")

    # Verify meta sto_dec_ex/wt == sum(stores.dec[0..1])
    sum_sto_ex = sum(s["dec"][0] for s in stores)
    sum_sto_wt = sum(s["dec"][1] for s in stores)
    if meta.get("sto_dec_ex") != sum_sto_ex or meta.get("sto_dec_wt") != sum_sto_wt:
        passed &= fail(f"meta.sto_dec ({meta.get('sto_dec_ex'):,}) != sum(stores.dec) ({sum_sto_ex:,})")
    else:
        passed &= ok(f"meta.sto_dec == sum(stores.dec) (Ex Rp {sum_sto_ex:,})")

    # Verify accPen.dec, accPenEro.dec, and allStaff r[33][2] DJI freshness & 3-way reconciliation
    ap_dec = raw.get("accPen", {}).get("dec", {})
    ape_dec = raw.get("accPenEro", {}).get("dec", {})
    ape_ip = sum(v[0] for k, v in ape_dec.items() if k.split("|")[0] in ade_saps)
    ap_dji_v = sum((ap_dec.get(s, [0]*21)[19] or 0) for s in ade_saps)
    ape_dji_v = sum((v[24] or 0) for k, v in ape_dec.items() if k.split("|")[0] in ade_saps)
    stf_dji_v = sum((r[33][2][0] if len(r) > 33 and len(r[33]) >= 3 else 0) for r in ade_staff)
    if abs(ape_ip - st_ip) > 5:
        passed &= fail(f"accPenEro.dec stale: Ade iP ({ape_ip}) != stores.dec ({st_ip})")
    else:
        passed &= ok(f"accPenEro.dec fresh & synced with stores.dec (Ade iP={ape_ip})")
    if not (ap_dji_v == ape_dji_v == stf_dji_v and (ap_dji_v > 0 or int(meta.get("decDaysElapsed", 1)) <= 3)):
        passed &= fail(f"Ade Fajri DJI 3-way mismatch: accPen={ap_dji_v:,}, accPenEro={ape_dji_v:,}, allStaff={stf_dji_v:,}")
    else:
        passed &= ok(f"Ade Fajri DJI 3-way synced across accPen/accPenEro/allStaff (Rp {stf_dji_v:,})")


    # 5. Guard against known JS/UI regressions
    no_raw = html[:m_raw.start(1)] + html[m_raw.end(1):]
    if 'pKey === "TSEL" ? 1.11 : 1' in no_raw:
        passed &= fail("Double-taxed TSEL (* 1.11) regression found in JS!")
    else:
        passed &= ok("No double-taxed TSEL (* 1.11) in JS")

    if 'RAW_DATA.meta.latestDate) || "2026-12-08"' in no_raw:
        passed &= fail("Stale 2026-12-08 fallback found in JS!")
    else:
        passed &= ok("No stale 2026-12-08 date fallback in JS")

    ero_dates = raw.get("ero7d", {}).get("dates", [])
    if len(ero_dates) == 7:
        exp_7d = f"{ero_dates[0].split()[0]}–{ero_dates[-1].split()[0]}"
        stale_7d = [m for m in re.findall(r"7 Hari \((\d+[–-]\d+)\)", no_raw) if m != exp_7d]
        if stale_7d:
            passed &= fail(f"Stale 7 Hari header(s) found: {stale_7d} (expected {exp_7d})")
        else:
            passed &= ok(f"All 7 Hari headers synced to ({exp_7d})")

    # 6. Guard PL active 3-way sync (RAW_DATA.plPdf == IBOX_PROMOS[0] == compIboxPwp) & Competitor Last check freshness
    pl_name = (raw.get("plPdf") or {}).get("name", "")
    if pl_name:
        pl_in_promo = f'source: "{pl_name}"' in no_raw
        pl_in_comp = f'Sumber: {pl_name.replace(chr(39), "&apos;")}' in no_raw or f'Sumber: {pl_name}' in no_raw
        if not (pl_in_promo and pl_in_comp):
            passed &= fail(f"Active PL ({pl_name}) not synced across IBOX_PROMOS ({pl_in_promo}) & Competitor ({pl_in_comp})")
        else:
            passed &= ok(f"Active PL synced 3-way across plPdf, IBOX_PROMOS & Competitor ({pl_name})")

    m_lc = re.search(r"Last check:\s*(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})", no_raw)
    if not m_lc:
        passed &= fail("Competitor 'Last check:' date missing in HTML")
    else:
        id_months = {"januari":1,"februari":2,"maret":3,"april":4,"mei":5,"juni":6,"juli":7,"agustus":8,"september":9,"oktober":10,"november":11,"desember":12}
        lc_m = id_months.get(m_lc.group(2).lower(), 0)
        lc_d, lc_y = int(m_lc.group(1)), int(m_lc.group(3))
        import datetime as _dt
        try:
            lc_dt = _dt.date(lc_y, lc_m, lc_d)
            mx_dt = _dt.date.fromisoformat(max_date)
            gap = (mx_dt - lc_dt).days
            if gap > 2:
                passed &= fail(f"Competitor Last check ({lc_dt}) is {gap} days behind maxDate ({mx_dt})!")
            else:
                passed &= ok(f"Competitor Last check fresh ({lc_dt} vs maxDate {mx_dt})")
        except Exception as e:
            passed &= fail(f"Competitor Last check date parse error: {e}")

    for marker, label in [
        ("window.captureCardHD", "Capture HD handler"),
        ("findLocalAlt", "Local store alternative recommendation"),
        ('html[data-view="mobile"]', "Mobile precision CSS rules"),
    ]:
        if marker not in no_raw:
            passed &= fail(f"Missing critical UI/UX feature: {label}")
        else:
            passed &= ok(f"UI/UX feature intact: {label}")

    print("\n--- Area Ade Fajri Operator MTD Summary ---")
    print(f"  ISAT : {st_isq:>3} pcs | Rp {st_isv:>13,}")
    print(f"  XL   : {st_xlq:>3} pcs | Rp {st_xlv:>13,}")
    print(f"  TSEL : {st_tsq:>3} pcs | Rp {st_tsv:>13,}")
    print(f"  TOTAL: {st_tel:>3} pcs | Rp {st_isv+st_xlv+st_tsv:>13,} (iP={st_ip}, AR={st_tel/st_ip*100:.1f}%)")

    if not passed:
        print("\nAUDIT FAILED! Fix all [FAIL] items before committing/pushing.")
        sys.exit(1)
    print("\nALL AUDIT CHECKS PASSED 100%!")


if __name__ == "__main__":
    main()
