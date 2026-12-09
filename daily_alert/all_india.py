"""
all_india.py — पूरे देश की हर मंडी का आज का भाव (Agmarknet, data.gov.in) एक छोटी JSON में।

docs/bhav.html इसी JSON से चलता है: राज्य → ज़िला → मंडी चुनो, या फ़सल चुनो।
कोई भाव गढ़ा नहीं जाता: जो API देता है वही, साथ में मंडी का नाम और तारीख़।
"""

import json
import os
import time
from datetime import date, timedelta

import requests

from fetch_mandi import API_BASE, HTTP_HEADERS, _get_api_key, _norm_commodity, _parse_date

PAGE = 1000          # एक बार में कितने records (data.gov.in इतने देता है)
MAX_PAGES = 60       # सुरक्षा सीमा: 60,000 records तक

STATE_HINDI = {
    "Andaman and Nicobar": "अंडमान-निकोबार", "Andhra Pradesh": "आंध्र प्रदेश", "Arunachal Pradesh": "अरुणाचल प्रदेश",
    "Assam": "असम", "Bihar": "बिहार", "Chandigarh": "चंडीगढ़", "Chattisgarh": "छत्तीसगढ़", "Chhattisgarh": "छत्तीसगढ़",
    "Dadra and Nagar Haveli": "दादरा-नगर हवेली", "Daman and Diu": "दमन-दीव", "Goa": "गोवा", "Gujarat": "गुजरात",
    "Haryana": "हरियाणा", "Himachal Pradesh": "हिमाचल प्रदेश", "Jammu and Kashmir": "जम्मू-कश्मीर",
    "Jharkhand": "झारखंड", "Karnataka": "कर्नाटक", "Kerala": "केरल", "Ladakh": "लद्दाख",
    "Madhya Pradesh": "मध्य प्रदेश", "Maharashtra": "महाराष्ट्र", "Manipur": "मणिपुर", "Meghalaya": "मेघालय",
    "Mizoram": "मिज़ोरम", "Nagaland": "नगालैंड", "NCT of Delhi": "दिल्ली", "Delhi": "दिल्ली", "Odisha": "ओडिशा",
    "Pondicherry": "पुडुचेरी", "Puducherry": "पुडुचेरी", "Punjab": "पंजाब", "Rajasthan": "राजस्थान", "Sikkim": "सिक्किम",
    "Tamil Nadu": "तमिलनाडु", "Telangana": "तेलंगाना", "Tripura": "त्रिपुरा", "Uttar Pradesh": "उत्तर प्रदेश",
    "Uttarakhand": "उत्तराखंड", "Uttrakhand": "उत्तराखंड", "West Bengal": "पश्चिम बंगाल",
}

# config.json की commodity_hindi के ऊपर, देश भर में आम फ़सलें
EXTRA_HINDI = {
    "Bajra": "बाजरा", "Jowar": "ज्वार", "Ragi": "रागी", "Arhar": "अरहर", "Bengal Gram": "चना",
    "Black Gram": "उड़द", "Lentil": "मसूर", "Masur Dal": "मसूर दाल", "Moath Dal": "मोठ दाल", "Cotton": "कपास",
    "Kapas": "कपास", "Sesamum": "तिल", "Castor Seed": "अरंडी", "Sunflower": "सूरजमुखी", "Copra": "खोपरा",
    "Coconut": "नारियल", "Turmeric": "हल्दी", "Dry Chillies": "सूखी मिर्च", "Cummin Seed": "जीरा",
    "Methi(Leaves)": "मेथी", "Methi": "मेथी", "Sweet Potato": "शकरकंद", "Apple": "सेब", "Pomegranate": "अनार",
    "Grapes": "अंगूर", "Orange": "संतरा", "Water Melon": "तरबूज", "Pineapple": "अनानास", "Sugarcane": "गन्ना",
    "Tinda": "टिंडा", "Ridgeguard": "तोरई", "Sponge gourd": "तोरई", "Beans": "बीन्स", "Cowpea": "लोबिया",
    "Field Pea": "मटर", "Green Peas": "मटर", "Mousambi": "मौसमी", "Isabgul": "ईसबगोल", "Linseed": "अलसी",
    "Rapeseed": "सरसों", "Toria": "तोरिया", "Taramira": "तारामीरा", "Guar": "ग्वार", "Kinnow": "किन्नू",
    "Amla": "आंवला", "Chikoos": "चीकू", "Raddish": "मूली", "Knool Khol": "गांठ गोभी", "Drumstick": "सहजन",
    "Elephant Yam": "जिमीकंद", "Mint": "पुदीना", "Bitter Gourd": "करेला", "Bottle Gourd": "लौकी",
}


def _hindi(name, table):
    for eng, hin in table.items():
        if eng.lower() == name.lower():
            return hin
    return name                                     # अनजान नाम भी छूटे नहीं


def _price(v):
    try:
        p = int(float(v))
        return p if p > 0 else None
    except (TypeError, ValueError):
        return None


def fetch_all(config, log=print):
    """आज के सारे records, page-दर-page। दिक्कत पर उतने ही जो मिल गए (या खाली)।"""
    key = _get_api_key(config)
    if not key:
        log("  [all-india] API key नहीं — पूरे देश वाला page नहीं बना")
        return []
    url = API_BASE + config["agmarknet_resource_id"]
    out, offset, total = [], 0, None
    for _ in range(MAX_PAGES):
        params = {"api-key": key, "format": "json", "limit": PAGE, "offset": offset}
        batch = None
        for attempt in range(1, 4):
            try:
                r = requests.get(url, params=params, headers=HTTP_HEADERS, timeout=90)
                r.raise_for_status()
                j = r.json()
                batch, total = j.get("records", []), int(j.get("total") or 0)
                break
            except Exception as e:  # noqa: BLE001 — धीमी API, फिर कोशिश
                log(f"  [all-india] offset {offset}: error ({type(e).__name__}), कोशिश {attempt}")
                time.sleep(5 * attempt)
        if not batch:
            break
        out += batch
        offset += len(batch)
        if total and offset >= total:
            break
    log(f"  [all-india] {len(out)} records (API total {total})")
    return out


def build(records, config, today=None, max_age_days=2):
    """records → {date, count, states:{राज्य:{ज़िला:{मंडी:[[फ़सल, किस्म, min, max, modal], …]}}}}"""
    today = today or date.today()
    oldest = today - timedelta(days=max_age_days)
    table = {**EXTRA_HINDI, **config.get("commodity_hindi", {})}
    ignore = {x.lower() for x in config.get("ignore_commodities", [])}
    states, dates, n = {}, set(), 0
    for r in records:
        d = _parse_date(r.get("arrival_date", ""))
        modal = _price(r.get("modal_price"))
        crop = _norm_commodity(r.get("commodity"))
        if d is None or d < oldest or d > today or not modal or not crop or crop.lower() in ignore:
            continue
        st = _hindi((r.get("state") or "").strip(), STATE_HINDI)
        dist = (r.get("district") or "").strip()
        mkt = (r.get("market") or "").strip()
        if not st or not dist or not mkt:
            continue
        row = [_hindi(crop, table), (r.get("variety") or "").strip(),
               _price(r.get("min_price")), _price(r.get("max_price")), modal, d.strftime("%d/%m")]
        states.setdefault(st, {}).setdefault(dist, {}).setdefault(mkt, []).append(row)
        dates.add(d)
        n += 1
    for dists in states.values():
        for mkts in dists.values():
            for rows in mkts.values():
                rows.sort(key=lambda x: x[0])
    latest = max(dates).isoformat() if dates else None
    return {"date": latest, "made": today.isoformat(), "count": n, "states": states}


def write(config, out_path, log=print):
    data = build(fetch_all(config, log), config)
    if not data["count"]:
        log("  [all-india] कोई भाव नहीं मिला — पुरानी फ़ाइल वैसी ही रहेगी")
        return False
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    log(f"  [all-india] {data['count']} भाव, {len(data['states'])} राज्य → {out_path} "
        f"({os.path.getsize(out_path) // 1024} KB)")
    return True
