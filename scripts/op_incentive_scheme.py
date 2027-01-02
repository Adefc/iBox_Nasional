#!/usr/bin/env python3
"""
Official Operator Incentive Scheme Calculator (XL, Telkomsel, Indosat)
Transcribed 100% verbatim from the 3 official Erajaya / iBox scheme tables:
  - Indosat: Platinum SATU, 15, 50, 100, 125, 200, 300 (3M/6M/12M/24M)
  - XL: Material-code exact table (2500007097..2500019908)
  - Telkomsel: Halo Plus (100..550) & Halo Device Plan (Bold 120..SupremeMAX 1500)
Fallback rule (per user spec): for packages not in the official table, use the ERO's
own average incentive per matched APK (or national matched average if 0 matched APKs).
"""
import re

XL_MAT_RATES = {
    "2500007097": 30000,   # XL DEVICE MPD APPLE Gold 12m(NS)
    "2500007098": 60000,   # XL DEVICE MPD APPLE Gold 24m(NS)
    "2500007099": 40000,   # XL DEVICE MPD APPLE Platinum 12m(NS)
    "2500007100": 75000,   # XL DEVICE MPD APPLE Platinum 24m(NS)
    "2500007101": 55000,   # XL DEVICE MPD APPLE Diamond 12m(NS)
    "2500007102": 97500,   # XL DEVICE MPD APPLE Diamond 24m(NS)
    "2500007103": 110000,  # XL DEVICE MPD APPLE Ultima 12m(NS)
    "2500007104": 210000,  # XL DEVICE MPD APPLE Ultima 24m(NS)
    "2500016028": 170000,  # XL DEVICE MPD Unlimited 12Bln(NS)
    "2500016029": 360000,  # XL DEVICE MPD Unlimited 24Bln(NS)
    "2500019908": 17100,   # PRIO Bundling Ultra 5G+ 3M
    "2500017686": 30000,   # XL myPRIO DEAL 5G+ 6m
    "2500017687": 57500,   # XL myPRIO DEAL 5G+ 12m
    "2500017688": 114000,  # XL myPRIO DEAL 5G+ 24m
    "2500019906": 3000,    # PRIO Bundling 100K 3M
    "2500019907": 6450,    # PRIO Bundling 150K 3M
    "2500019898": 15000,   # PRIO Bundling 100K 6M
    "2500019899": 21000,   # PRIO Bundling 150K 6M
    "2500019900": 23800,   # PRIO Bundling 60K 12M
    "2500019901": 31500,   # PRIO Bundling 100K 12M
    "2500019902": 43750,   # PRIO Bundling 150K 12M
    "2500019903": 52000,   # PRIO Bundling 60K 24M
    "2500019904": 64000,   # PRIO Bundling 100K 24M
    "2500019905": 84000,   # PRIO Bundling 150K 24M
}

ISAT_RATES = {
    ("SATU", None): 25000,
    ("15", 6): 10000, ("15", 12): 20000, ("15", 24): 40000,
    ("50", 3): 4000, ("50", 6): 16500, ("50", 12): 30000, ("50", 24): 50000,
    ("100", 3): 5000, ("100", 6): 15000, ("100", 12): 30000, ("100", 24): 60000,
    ("125", 3): 5000, ("125", 6): 30000, ("125", 12): 60000, ("125", 24): 100000,
    ("200", 3): 10000, ("200", 6): 30000, ("200", 12): 100000, ("200", 24): 200000,
    ("300", 3): 15000, ("300", 6): 50000, ("300", 12): 80000, ("300", 24): 350000,
}

TSEL_HALO_PLUS_NEW = {
    (100, 6): 17100, (100, 12): 29700, (100, 24): 64800,
    (150, 3): 16200, (150, 6): 23400, (150, 12): 42300, (150, 24): 84600,
    (200, 3): 18900, (200, 6): 32400, (200, 12): 57600, (200, 24): 99000,
    (250, 3): 23400, (250, 6): 41400, (250, 12): 72000, (250, 24): 122400,
    (300, 3): 28800, (300, 6): 49500, (300, 12): 87300, (300, 24): 147600,
    (550, 3): 44100, (550, 6): 96300, (550, 12): 150300, (550, 24): 261000,
}

TSEL_HALO_PLUS_OLD = {
    (100, 6): 5292, (100, 12): 9639, (100, 24): 22680,
    (150, 6): 7371, (150, 12): 14175, (150, 24): 29484,
    (200, 6): 10206, (200, 12): 20412, (200, 24): 36288,
    (250, 6): 12758, (250, 12): 25988, (250, 24): 51030,
    (300, 6): 17010, (300, 12): 33453, (300, 24): 63504,
    (550, 6): 33264, (550, 12): 60291, (550, 24): 124740,
}

TSEL_DEVICE_PLAN_NEW = {
    (120, 3): 12690, (120, 6): 18900, (120, 12): 34416, (120, 24): 68605,
    (180, 3): 15885, (180, 6): 27000, (180, 12): 49734, (180, 24): 90923,
    (400, 3): 31500, (400, 6): 61200, (400, 12): 110160, (400, 24): 194184,
    (650, 3): 49613, (650, 6): 97200, (650, 12): 170685, (650, 24): 280112,
    (800, 3): 60300, (800, 6): 115200, (800, 12): 207720, (800, 24): 325368,
    (1000, 3): 71550, (1000, 6): 135000, (1000, 12): 234900, (1000, 24): 397710,
    (1500, 3): 106875, (1500, 6): 162000, (1500, 12): 289350, (1500, 24): 560565,
}

TSEL_DEVICE_PLAN_OLD = {
    (120, 6): 3397, (120, 12): 11891, (120, 24): 27626,
    (180, 6): 4860, (180, 12): 19386, (180, 24): 39177,
    (400, 6): 12224, (400, 12): 45900, (400, 24): 89352,
    (650, 6): 21698, (650, 12): 76725, (650, 24): 144635,
    (800, 6): 26754, (800, 12): 91440, (800, 24): 178236,
    (1000, 6): 33873, (1000, 12): 116100, (1000, 24): 225720,
    (1500, 6): 51054, (1500, 12): 174600, (1500, 24): 336330,
}


def _extract_months(s):
    m = re.search(r"(?:^|[\s\-_/])(24|12|6|3)\s*(?:M|BLN|BULAN|B)(?:$|[\s\-_/)])", s)
    if m:
        return int(m.group(1))
    if "24M" in s or "24BLN" in s or "24 BLN" in s or "24 BULAN" in s:
        return 24
    if "12M" in s or "12BLN" in s or "12 BLN" in s or "12 BULAN" in s:
        return 12
    if "6M" in s or "6BLN" in s or "6 BLN" in s or "6 BULAN" in s:
        return 6
    if "3M" in s or "3BLN" in s or "3 BLN" in s or "3 BULAN" in s:
        return 3
    m2 = re.search(r"-\s*(24|12|6|3)(?:\s|$|\()", s)
    if m2:
        return int(m2.group(1))
    return None


def get_official_op_rate(ig, art, artd):
    """Return exact Rp incentive per 1 APK from the 3 official schemes, or None if unlisted."""
    ig = (ig or "").strip().upper()
    art = (art or "").strip()
    s = (artd or "").strip().upper()
    months = _extract_months(s)

    # 1. XL
    if ig in ("ET1801XLA", "ET1802XLA"):
        if art in XL_MAT_RATES:
            return XL_MAT_RATES[art]
        if months == 12:
            if "GOLD" in s: return 30000
            if "PLATINUM" in s: return 40000
            if "DIAMOND" in s: return 55000
            if "ULTIMA" in s: return 110000
            if "UNLIMITED" in s: return 170000
            if "5G+" in s: return 57500
            if "60K" in s: return 23800
            if "100K" in s: return 31500
            if "150K" in s: return 43750
        elif months == 24:
            if "GOLD" in s: return 60000
            if "PLATINUM" in s: return 75000
            if "DIAMOND" in s: return 97500
            if "ULTIMA" in s: return 210000
            if "UNLIMITED" in s: return 360000
            if "5G+" in s: return 114000
            if "60K" in s: return 52000
            if "100K" in s: return 64000
            if "150K" in s: return 84000
        elif months == 6:
            if "5G+" in s: return 30000
            if "100K" in s: return 15000
            if "150K" in s: return 21000
        elif months == 3:
            if "5G+" in s: return 17100
            if "100K" in s: return 3000
            if "150K" in s: return 6450
        return None

    # 2. INDOSAT
    if ig in ("ET1801IND", "ET1802IND"):
        if "SATU" in s or "PLATINUM 1" in s:
            return ISAT_RATES[("SATU", None)]
        for tier in ("300", "200", "125", "100", "50", "15"):
            if re.search(rf"(?:PLATINUM|PLAT|PLT|IM3)[\s\-_]*{tier}(?:$|[\s\-_K/])", s) or re.search(rf"\b{tier}\s*K?\b", s):
                if (tier, months) in ISAT_RATES:
                    return ISAT_RATES[(tier, months)]
        # New Year / GB-named Indosat Platinum SKUs (35GB->50, 90GB->100, 175GB->200)
        for gb, tier in (("175GB", "200"), ("90GB", "100"), ("35GB", "50")):
            if gb in s and (tier, months) in ISAT_RATES:
                return ISAT_RATES[(tier, months)]
        return None

    # 3. TELKOMSEL
    if ig in ("ET1801TKS", "ET1802TKS"):
        is_old = any(w in s for w in ("EXISTING", "EXST", "LAMA", "PERPANJANG", "RENEW", "MIGRASI", "UPGRADE"))
        t_months = months
        if t_months is None:
            m_tr = re.search(r"-\s*(24|12|6|3)\s*$", s)
            if m_tr:
                t_months = int(m_tr.group(1))
        # Device Plan (Bold / Supreme / SupremeMAX / Optima)
        for tier in (1500, 1000, 800, 650, 400, 180, 120):
            if re.search(rf"(?:BOLD|SUPREME\s*MAX|SUPREME|HDP|DEVICE\s*PLAN|OPTIMA|OPT)[\s\-_]*{tier}(?:$|[\s\-_K/])", s) or (
                any(k in s for k in ("BOLD", "SUPREME", "DEVICE PLAN", "OPTIMA", "OPT IP")) and re.search(rf"\b{tier}K?\b", s)
            ):
                tbl = TSEL_DEVICE_PLAN_OLD if is_old else TSEL_DEVICE_PLAN_NEW
                if (tier, t_months) in tbl:
                    return tbl[(tier, t_months)]
        # Halo Plus (100, 150, 200, 250, 300, 550)
        for tier in (550, 300, 250, 200, 150, 100):
            if re.search(rf"\b{tier}K?\b", s):
                tbl = TSEL_HALO_PLUS_OLD if is_old else TSEL_HALO_PLUS_NEW
                if (tier, t_months) in tbl:
                    return tbl[(tier, t_months)]
        return None

    return None
