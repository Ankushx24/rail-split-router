"""Deterministic Indian Railway corridor seed generator for Day 1.

Generates `backend/data/corridor_seed.json` using only the Python standard library
and a fixed random seed (`SEED_RANDOM_STATE`, default 42).

All schedules, seat availability signals, and delay profiles produced from this
dataset are simulated for routing algorithm development and testing.
"""

from __future__ import annotations

import json
import os
import random
from pathlib import Path
from typing import Any

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
DATA_SOURCE = "simulated_corridor_seed"
DISCLAIMER = (
    "Static corridor dataset with simulated availability and delay parameters "
    "for routing algorithm development and testing."
)

# 24 real Indian Railway stations along the Delhi-Patna-Howrah mainline
# and the Sahibganj (Jamalpur-Bhagalpur-Malda) loop branch east of KIUL.
STATIONS: list[dict[str, Any]] = [
    {"code": "NDLS", "name": "New Delhi", "state": "Delhi", "zone": "NR", "branch": "delhi_hub", "is_junction": True, "km_marker": 0},
    {"code": "ANVT", "name": "Anand Vihar Terminal", "state": "Delhi", "zone": "NR", "branch": "delhi_hub", "is_junction": False, "km_marker": 13},
    {"code": "GZB", "name": "Ghaziabad Junction", "state": "Uttar Pradesh", "zone": "NR", "branch": "mainline", "is_junction": True, "km_marker": 25},
    {"code": "ALJN", "name": "Aligarh Junction", "state": "Uttar Pradesh", "zone": "NCR", "branch": "mainline", "is_junction": True, "km_marker": 132},
    {"code": "TDL", "name": "Tundla Junction", "state": "Uttar Pradesh", "zone": "NCR", "branch": "mainline", "is_junction": True, "km_marker": 209},
    {"code": "ETW", "name": "Etawah Junction", "state": "Uttar Pradesh", "zone": "NCR", "branch": "mainline", "is_junction": True, "km_marker": 301},
    {"code": "CNB", "name": "Kanpur Central", "state": "Uttar Pradesh", "zone": "NCR", "branch": "mainline", "is_junction": True, "km_marker": 440},
    {"code": "PRYJ", "name": "Prayagraj Junction", "state": "Uttar Pradesh", "zone": "NCR", "branch": "mainline", "is_junction": True, "km_marker": 635},
    {"code": "DDU", "name": "Pt. Deen Dayal Upadhyaya Junction", "state": "Uttar Pradesh", "zone": "ECR", "branch": "mainline", "is_junction": True, "km_marker": 786},
    {"code": "BXR", "name": "Buxar", "state": "Bihar", "zone": "ECR", "branch": "mainline", "is_junction": False, "km_marker": 880},
    {"code": "ARA", "name": "Ara Junction", "state": "Bihar", "zone": "ECR", "branch": "mainline", "is_junction": True, "km_marker": 949},
    {"code": "PNBE", "name": "Patna Junction", "state": "Bihar", "zone": "ECR", "branch": "mainline", "is_junction": True, "km_marker": 998},
    {"code": "MKA", "name": "Mokama", "state": "Bihar", "zone": "ECR", "branch": "mainline", "is_junction": True, "km_marker": 1087},
    {"code": "KIUL", "name": "Kiul Junction", "state": "Bihar", "zone": "ECR", "branch": "mainline", "is_junction": True, "km_marker": 1121},
    # Mainline east of KIUL (Jhajha -> Asansol -> Barddhaman -> Howrah)
    {"code": "JAJ", "name": "Jhajha", "state": "Bihar", "zone": "ECR", "branch": "mainline", "is_junction": False, "km_marker": 1175},
    {"code": "JSME", "name": "Jasidih Junction", "state": "Jharkhand", "zone": "ER", "branch": "mainline", "is_junction": True, "km_marker": 1219},
    {"code": "ASN", "name": "Asansol Junction", "state": "West Bengal", "zone": "ER", "branch": "mainline", "is_junction": True, "km_marker": 1330},
    {"code": "DGR", "name": "Durgapur", "state": "West Bengal", "zone": "ER", "branch": "mainline", "is_junction": False, "km_marker": 1372},
    # Loop branch east of KIUL (Jamalpur -> Bhagalpur -> Sahibganj -> Malda Town)
    {"code": "JMP", "name": "Jamalpur Junction", "state": "Bihar", "zone": "ER", "branch": "loop", "is_junction": True, "km_marker": 1166},
    {"code": "BGP", "name": "Bhagalpur Junction", "state": "Bihar", "zone": "ER", "branch": "loop", "is_junction": True, "km_marker": 1219},
    {"code": "SBG", "name": "Sahibganj Junction", "state": "Jharkhand", "zone": "ER", "branch": "loop", "is_junction": True, "km_marker": 1293},
    {"code": "MLDT", "name": "Malda Town", "state": "West Bengal", "zone": "ER", "branch": "loop", "is_junction": True, "km_marker": 1388},
    # Shared eastern terminus approach
    {"code": "BWN", "name": "Barddhaman Junction", "state": "West Bengal", "zone": "ER", "branch": "eastern_hub", "is_junction": True, "km_marker": 1435},
    {"code": "HWH", "name": "Howrah Junction", "state": "West Bengal", "zone": "ER", "branch": "eastern_hub", "is_junction": True, "km_marker": 1530},
]

STATION_BY_CODE = {s["code"]: s for s in STATIONS}

# Cumulative route distances (km) per corridor variant (west -> east).
MAINLINE_NDLS = [
    ("NDLS", 0), ("GZB", 25), ("ALJN", 132), ("TDL", 209), ("ETW", 301),
    ("CNB", 440), ("PRYJ", 635), ("DDU", 786), ("BXR", 880), ("ARA", 949),
    ("PNBE", 998), ("MKA", 1087), ("KIUL", 1121), ("JAJ", 1175), ("JSME", 1219),
    ("ASN", 1330), ("DGR", 1372), ("BWN", 1435), ("HWH", 1530),
]

MAINLINE_ANVT = [
    ("ANVT", 0), ("GZB", 13), ("ALJN", 120), ("TDL", 197), ("ETW", 289),
    ("CNB", 428), ("PRYJ", 623), ("DDU", 774), ("BXR", 868), ("ARA", 937),
    ("PNBE", 986), ("MKA", 1075), ("KIUL", 1109), ("JAJ", 1163), ("JSME", 1207),
    ("ASN", 1318), ("DGR", 1360), ("BWN", 1423), ("HWH", 1518),
]

LOOP_NDLS = [
    ("NDLS", 0), ("GZB", 25), ("ALJN", 132), ("TDL", 209), ("ETW", 301),
    ("CNB", 440), ("PRYJ", 635), ("DDU", 786), ("BXR", 880), ("ARA", 949),
    ("PNBE", 998), ("MKA", 1087), ("KIUL", 1121), ("JMP", 1166), ("BGP", 1219),
    ("SBG", 1293), ("MLDT", 1388), ("BWN", 1628), ("HWH", 1723),
]

LOOP_ANVT = [
    ("ANVT", 0), ("GZB", 13), ("ALJN", 120), ("TDL", 197), ("ETW", 289),
    ("CNB", 428), ("PRYJ", 623), ("DDU", 774), ("BXR", 868), ("ARA", 937),
    ("PNBE", 986), ("MKA", 1075), ("KIUL", 1109), ("JMP", 1154), ("BGP", 1207),
    ("SBG", 1281), ("MLDT", 1376), ("BWN", 1616), ("HWH", 1711),
]

VARIANTS: dict[str, list[tuple[str, int]]] = {
    "mainline_ndls": MAINLINE_NDLS,
    "mainline_anvt": MAINLINE_ANVT,
    "loop_ndls": LOOP_NDLS,
    "loop_anvt": LOOP_ANVT,
}

# Average cruising speeds (km/h) per train type for synthetic schedule generation.
SPEED_RANGE_KMPH: dict[str, tuple[float, float]] = {
    "Rajdhani": (84.0, 92.0),
    "Vande Bharat": (82.0, 95.0),
    "Superfast": (64.0, 74.0),
    "Mail/Express": (50.0, 62.0),
}

# Delay profile ranges (minutes) for normal vs North-Indian winter fog seasons.
DELAY_RANGES: dict[str, dict[str, tuple[tuple[int, int], tuple[int, int]]]] = {
    "Rajdhani": {"normal": ((5, 16), (22, 48)), "fog": ((35, 80), (110, 210))},
    "Vande Bharat": {"normal": ((3, 12), (18, 38)), "fog": ((25, 65), (85, 165))},
    "Superfast": {"normal": ((12, 30), (45, 95)), "fog": ((60, 125), (165, 310))},
    "Mail/Express": {"normal": ((20, 48), (75, 150)), "fog": ((85, 175), (220, 420))},
}

# 34 realistic trains spanning Rajdhani, Vande Bharat, Superfast, and Mail/Express
# across Delhi-Patna-Howrah mainline and Jamalpur-Bhagalpur-Malda loop branch.
TRAIN_SPECS: list[dict[str, Any]] = [
    # --- Delhi -> Patna / Howrah (Mainline Down) ---
    {
        "train_no": "12310", "name": "Tejas Rajdhani Express", "train_type": "Rajdhani",
        "variant": "mainline_ndls", "direction": "down", "dep_min": 1030,
        "days_of_run": DAYS, "classes": ["3A", "2A"],
        "stops": ["NDLS", "CNB", "PRYJ", "DDU", "PNBE"],
    },
    {
        "train_no": "12302", "name": "Howrah Rajdhani Express (Via Patna)", "train_type": "Rajdhani",
        "variant": "mainline_ndls", "direction": "down", "dep_min": 1010,
        "days_of_run": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sun"], "classes": ["3A", "2A"],
        "stops": ["NDLS", "CNB", "PRYJ", "DDU", "PNBE", "ASN", "HWH"],
    },
    {
        "train_no": "12306", "name": "New Delhi - Howrah Rajdhani (Via Jhajha)", "train_type": "Rajdhani",
        "variant": "mainline_ndls", "direction": "down", "dep_min": 1015,
        "days_of_run": ["Sat"], "classes": ["3A", "2A"],
        "stops": ["NDLS", "CNB", "PRYJ", "DDU", "PNBE", "KIUL", "JAJ", "JSME", "ASN", "BWN", "HWH"],
    },
    {
        "train_no": "22436", "name": "New Delhi - Prayagraj Vande Bharat", "train_type": "Vande Bharat",
        "variant": "mainline_ndls", "direction": "down", "dep_min": 360,
        "days_of_run": ["Mon", "Tue", "Wed", "Fri", "Sat", "Sun"], "classes": ["CC"],
        "stops": ["NDLS", "CNB", "PRYJ"],
    },
    {
        "train_no": "12394", "name": "Sampoorna Kranti Express", "train_type": "Superfast",
        "variant": "mainline_ndls", "direction": "down", "dep_min": 1050,
        "days_of_run": DAYS, "classes": ["SL", "3A", "2A"],
        "stops": ["NDLS", "CNB", "PRYJ", "DDU", "ARA", "PNBE"],
    },
    {
        "train_no": "12304", "name": "Poorva Express (Via Patna)", "train_type": "Superfast",
        "variant": "mainline_ndls", "direction": "down", "dep_min": 1060,
        "days_of_run": ["Wed", "Thu", "Sat", "Sun"], "classes": ["SL", "3A", "2A"],
        "stops": ["NDLS", "ALJN", "TDL", "ETW", "CNB", "PRYJ", "DDU", "BXR", "ARA", "PNBE", "MKA", "KIUL", "JAJ", "JSME", "ASN", "DGR", "BWN", "HWH"],
    },
    {
        "train_no": "12424", "name": "Magadh Link Superfast", "train_type": "Superfast",
        "variant": "mainline_ndls", "direction": "down", "dep_min": 1265,
        "days_of_run": DAYS, "classes": ["SL", "3A", "2A"],
        "stops": ["NDLS", "GZB", "ALJN", "TDL", "ETW", "CNB", "PRYJ", "DDU", "BXR", "ARA", "PNBE", "MKA", "KIUL"],
    },
    {
        "train_no": "12392", "name": "Shramjeevi Corridor Superfast", "train_type": "Superfast",
        "variant": "mainline_ndls", "direction": "down", "dep_min": 790,
        "days_of_run": DAYS, "classes": ["SL", "3A", "2A"],
        "stops": ["NDLS", "GZB", "CNB", "PRYJ", "DDU", "BXR", "ARA", "PNBE"],
    },
    {
        "train_no": "12506", "name": "North East Express", "train_type": "Superfast",
        "variant": "mainline_anvt", "direction": "down", "dep_min": 460,
        "days_of_run": DAYS, "classes": ["SL", "3A", "2A"],
        "stops": ["ANVT", "GZB", "ALJN", "TDL", "CNB", "PRYJ", "DDU", "BXR", "ARA", "PNBE"],
    },
    {
        "train_no": "12328", "name": "Upasana Express", "train_type": "Superfast",
        "variant": "mainline_anvt", "direction": "down", "dep_min": 1155,
        "days_of_run": ["Tue", "Fri"], "classes": ["SL", "3A", "2A"],
        "stops": ["ANVT", "GZB", "CNB", "PRYJ", "DDU", "BXR", "PNBE", "MKA", "KIUL", "JAJ", "JSME", "ASN", "DGR", "BWN", "HWH"],
    },
    {
        "train_no": "13008", "name": "Udyan Abha Toofan Express", "train_type": "Mail/Express",
        "variant": "mainline_ndls", "direction": "down", "dep_min": 430,
        "days_of_run": DAYS, "classes": ["SL", "3A", "2A"],
        "stops": ["NDLS", "GZB", "ALJN", "TDL", "ETW", "CNB", "PRYJ", "DDU", "BXR", "ARA", "PNBE", "MKA", "KIUL", "JAJ", "JSME", "ASN", "DGR", "BWN", "HWH"],
    },
    {
        "train_no": "15484", "name": "Sikkim Mahananda Express", "train_type": "Mail/Express",
        "variant": "mainline_ndls", "direction": "down", "dep_min": 455,
        "days_of_run": DAYS, "classes": ["SL", "3A", "2A"],
        "stops": ["NDLS", "GZB", "ALJN", "TDL", "ETW", "CNB", "PRYJ", "DDU", "BXR", "ARA", "PNBE", "MKA", "KIUL"],
    },
    {
        "train_no": "12318", "name": "Akal Takht Corridor Express", "train_type": "Superfast",
        "variant": "mainline_anvt", "direction": "down", "dep_min": 920,
        "days_of_run": ["Mon", "Thu"], "classes": ["SL", "3A", "2A"],
        "stops": ["ANVT", "GZB", "CNB", "PRYJ", "DDU", "PNBE", "MKA", "KIUL", "JAJ", "JSME", "ASN", "BWN", "HWH"],
    },
    # --- Delhi -> Bhagalpur / Malda / Howrah (Loop Branch Down) ---
    {
        "train_no": "12368", "name": "Vikramshila Express", "train_type": "Superfast",
        "variant": "loop_anvt", "direction": "down", "dep_min": 795,
        "days_of_run": DAYS, "classes": ["SL", "3A", "2A"],
        "stops": ["ANVT", "GZB", "CNB", "PRYJ", "DDU", "BXR", "ARA", "PNBE", "MKA", "KIUL", "JMP", "BGP"],
    },
    {
        "train_no": "15744", "name": "Farakka Express", "train_type": "Mail/Express",
        "variant": "loop_ndls", "direction": "down", "dep_min": 1300,
        "days_of_run": ["Mon", "Wed", "Fri", "Sat"], "classes": ["SL", "3A", "2A"],
        "stops": ["NDLS", "GZB", "ALJN", "TDL", "ETW", "CNB", "PRYJ", "DDU", "BXR", "ARA", "PNBE", "MKA", "KIUL", "JMP", "BGP", "SBG", "MLDT"],
    },
    {
        "train_no": "15657", "name": "Brahmaputra Mail", "train_type": "Mail/Express",
        "variant": "loop_ndls", "direction": "down", "dep_min": 1420,
        "days_of_run": DAYS, "classes": ["SL", "3A", "2A"],
        "stops": ["NDLS", "GZB", "ALJN", "TDL", "CNB", "PRYJ", "DDU", "BXR", "ARA", "PNBE", "MKA", "KIUL", "JMP", "BGP", "SBG", "MLDT"],
    },
    {
        "train_no": "13414", "name": "Malda Loop Express", "train_type": "Mail/Express",
        "variant": "loop_anvt", "direction": "down", "dep_min": 560,
        "days_of_run": ["Tue", "Thu", "Sun"], "classes": ["SL", "3A"],
        "stops": ["ANVT", "GZB", "ALJN", "TDL", "ETW", "CNB", "PRYJ", "DDU", "PNBE", "MKA", "KIUL", "JMP", "BGP", "SBG", "MLDT"],
    },
    {
        "train_no": "22406", "name": "Bhagalpur Garib Rath Superfast", "train_type": "Superfast",
        "variant": "loop_anvt", "direction": "down", "dep_min": 1040,
        "days_of_run": ["Mon", "Wed", "Fri"], "classes": ["3A", "CC"],
        "stops": ["ANVT", "GZB", "CNB", "PRYJ", "DDU", "BXR", "ARA", "PNBE", "MKA", "KIUL", "JMP", "BGP"],
    },
    # --- Patna / Kiul -> Howrah / Malda (Regional Corridor Down) ---
    {
        "train_no": "22348", "name": "Patna - Howrah Vande Bharat Express", "train_type": "Vande Bharat",
        "variant": "mainline_ndls", "direction": "down", "dep_min": 480,
        "days_of_run": ["Mon", "Tue", "Thu", "Fri", "Sat", "Sun"], "classes": ["CC"],
        "stops": ["PNBE", "MKA", "KIUL", "JAJ", "JSME", "ASN", "DGR", "BWN", "HWH"],
    },
    {
        "train_no": "12024", "name": "Patna - Howrah Jan Shatabdi", "train_type": "Superfast",
        "variant": "mainline_ndls", "direction": "down", "dep_min": 330,
        "days_of_run": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"], "classes": ["CC"],
        "stops": ["PNBE", "MKA", "KIUL", "JAJ", "JSME", "ASN", "DGR", "BWN", "HWH"],
    },
    {
        "train_no": "12352", "name": "Patna - Howrah Overnight Superfast", "train_type": "Superfast",
        "variant": "mainline_ndls", "direction": "down", "dep_min": 1275,
        "days_of_run": DAYS, "classes": ["SL", "3A", "2A"],
        "stops": ["PNBE", "MKA", "KIUL", "JAJ", "JSME", "ASN", "DGR", "BWN", "HWH"],
    },
    {
        "train_no": "13402", "name": "Danapur - Bhagalpur Intercity", "train_type": "Mail/Express",
        "variant": "loop_ndls", "direction": "down", "dep_min": 1005,
        "days_of_run": DAYS, "classes": ["SL", "CC"],
        "stops": ["PNBE", "MKA", "KIUL", "JMP", "BGP"],
    },
    {
        "train_no": "13410", "name": "Kiul - Malda Town Intercity", "train_type": "Mail/Express",
        "variant": "loop_ndls", "direction": "down", "dep_min": 840,
        "days_of_run": DAYS, "classes": ["SL", "CC"],
        "stops": ["KIUL", "JMP", "BGP", "SBG", "MLDT"],
    },
    {
        "train_no": "13024", "name": "Gaya - Howrah Loop Express", "train_type": "Mail/Express",
        "variant": "loop_ndls", "direction": "down", "dep_min": 910,
        "days_of_run": DAYS, "classes": ["SL", "3A", "2A"],
        "stops": ["KIUL", "JMP", "BGP", "SBG", "MLDT", "BWN", "HWH"],
    },
    {
        "train_no": "13032", "name": "Jamalpur - Howrah Express", "train_type": "Mail/Express",
        "variant": "loop_ndls", "direction": "down", "dep_min": 1245,
        "days_of_run": DAYS, "classes": ["SL", "3A", "2A"],
        "stops": ["JMP", "BGP", "SBG", "MLDT", "BWN", "HWH"],
    },
    {
        "train_no": "22310", "name": "Malda - Howrah Vande Bharat Express", "train_type": "Vande Bharat",
        "variant": "loop_ndls", "direction": "down", "dep_min": 350,
        "days_of_run": ["Mon", "Tue", "Thu", "Fri", "Sat", "Sun"], "classes": ["CC"],
        "stops": ["MLDT", "BWN", "HWH"],
    },
    # --- Return (Up: East -> West) ---
    {
        "train_no": "12309", "name": "Rajendra Nagar - New Delhi Tejas Rajdhani", "train_type": "Rajdhani",
        "variant": "mainline_ndls", "direction": "up", "dep_min": 1150,
        "days_of_run": DAYS, "classes": ["3A", "2A"],
        "stops": ["PNBE", "DDU", "PRYJ", "CNB", "NDLS"],
    },
    {
        "train_no": "12301", "name": "Howrah - New Delhi Rajdhani Express", "train_type": "Rajdhani",
        "variant": "mainline_ndls", "direction": "up", "dep_min": 1010,
        "days_of_run": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"], "classes": ["3A", "2A"],
        "stops": ["HWH", "ASN", "PNBE", "DDU", "PRYJ", "CNB", "NDLS"],
    },
    {
        "train_no": "12393", "name": "Sampoorna Kranti Express (Up)", "train_type": "Superfast",
        "variant": "mainline_ndls", "direction": "up", "dep_min": 1165,
        "days_of_run": DAYS, "classes": ["SL", "3A", "2A"],
        "stops": ["PNBE", "ARA", "DDU", "PRYJ", "CNB", "NDLS"],
    },
    {
        "train_no": "12303", "name": "Poorva Express (Up)", "train_type": "Superfast",
        "variant": "mainline_ndls", "direction": "up", "dep_min": 480,
        "days_of_run": ["Mon", "Tue", "Fri", "Sat"], "classes": ["SL", "3A", "2A"],
        "stops": ["HWH", "BWN", "DGR", "ASN", "JSME", "JAJ", "KIUL", "MKA", "PNBE", "ARA", "BXR", "DDU", "PRYJ", "CNB", "ETW", "TDL", "ALJN", "NDLS"],
    },
    {
        "train_no": "12367", "name": "Vikramshila Express (Up)", "train_type": "Superfast",
        "variant": "loop_anvt", "direction": "up", "dep_min": 715,
        "days_of_run": DAYS, "classes": ["SL", "3A", "2A"],
        "stops": ["BGP", "JMP", "KIUL", "MKA", "PNBE", "ARA", "BXR", "DDU", "PRYJ", "CNB", "GZB", "ANVT"],
    },
    {
        "train_no": "15658", "name": "Brahmaputra Mail (Up)", "train_type": "Mail/Express",
        "variant": "loop_ndls", "direction": "up", "dep_min": 210,
        "days_of_run": DAYS, "classes": ["SL", "3A", "2A"],
        "stops": ["MLDT", "SBG", "BGP", "JMP", "KIUL", "MKA", "PNBE", "ARA", "BXR", "DDU", "PRYJ", "CNB", "TDL", "ALJN", "GZB", "NDLS"],
    },
    {
        "train_no": "22347", "name": "Howrah - Patna Vande Bharat Express", "train_type": "Vande Bharat",
        "variant": "mainline_ndls", "direction": "up", "dep_min": 950,
        "days_of_run": ["Mon", "Tue", "Thu", "Fri", "Sat", "Sun"], "classes": ["CC"],
        "stops": ["HWH", "BWN", "DGR", "ASN", "JSME", "JAJ", "KIUL", "MKA", "PNBE"],
    },
    {
        "train_no": "12351", "name": "Howrah - Patna Overnight Superfast", "train_type": "Superfast",
        "variant": "mainline_ndls", "direction": "up", "dep_min": 1225,
        "days_of_run": DAYS, "classes": ["SL", "3A", "2A"],
        "stops": ["HWH", "BWN", "DGR", "ASN", "JSME", "JAJ", "KIUL", "MKA", "PNBE"],
    },
]


def _pick_halt_minutes(train_type: str, station_code: str, rng: random.Random) -> int:
    is_junc = STATION_BY_CODE[station_code]["is_junction"]
    if train_type == "Vande Bharat":
        return rng.choice([2, 3, 5]) if is_junc else 2
    if train_type == "Rajdhani":
        return rng.choice([5, 8, 10]) if station_code in {"CNB", "DDU", "PNBE", "ASN"} else 5
    if train_type == "Superfast":
        return rng.choice([5, 8, 10, 12]) if is_junc else rng.choice([2, 3, 5])
    return rng.choice([5, 8, 10, 15]) if is_junc else rng.choice([2, 3, 5])


def _build_stops(spec: dict[str, Any], rng: random.Random) -> list[dict[str, Any]]:
    variant_km = dict(VARIANTS[spec["variant"]])
    stop_codes: list[str] = spec["stops"]
    train_type: str = spec["train_type"]
    speed_low, speed_high = SPEED_RANGE_KMPH[train_type]
    base_speed = rng.uniform(speed_low, speed_high)

    origin_km = variant_km[stop_codes[0]]
    current_abs_min: int = spec["dep_min"]
    stops: list[dict[str, Any]] = []

    for idx, code in enumerate(stop_codes):
        raw_dist = abs(variant_km[code] - origin_km)
        if idx == 0:
            stops.append(
                {
                    "station_code": code,
                    "arrival_min": current_abs_min % 1440,
                    "departure_min": current_abs_min % 1440,
                    "day_offset": current_abs_min // 1440,
                    "halt_min": 0,
                    "distance_km": 0,
                }
            )
            continue

        prev_code = stop_codes[idx - 1]
        leg_km = abs(variant_km[code] - variant_km[prev_code])
        if leg_km <= 0:
            raise ValueError(f"Non-positive leg distance on {spec['train_no']}: {prev_code} -> {code}")

        # Slight deterministic per-leg speed variation to look realistic.
        leg_speed = base_speed * rng.uniform(0.92, 1.08)
        travel_min = max(12, round((leg_km / leg_speed) * 60))
        arr_abs = current_abs_min + travel_min

        is_last = idx == len(stop_codes) - 1
        halt_min = 0 if is_last else _pick_halt_minutes(train_type, code, rng)

        # Keep arrival and departure of a single stop on the same calendar day
        # so day_offset * 1440 + arrival_min <= day_offset * 1440 + departure_min.
        if halt_min > 0 and (arr_abs % 1440) + halt_min >= 1440:
            arr_abs += 1440 - (arr_abs % 1440) + 2

        dep_abs = arr_abs + halt_min
        stops.append(
            {
                "station_code": code,
                "arrival_min": arr_abs % 1440,
                "departure_min": dep_abs % 1440,
                "day_offset": arr_abs // 1440,
                "halt_min": halt_min,
                "distance_km": raw_dist,
            }
        )
        current_abs_min = dep_abs

    return stops


def _build_delay_profile(spec: dict[str, Any], rng: random.Random) -> dict[str, dict[str, int]]:
    ranges = DELAY_RANGES[spec["train_type"]]
    # Loop branch and longer runs pick up slightly more delay variance.
    factor = 1.15 if spec["variant"].startswith("loop") else 1.0
    if len(spec["stops"]) >= 12:
        factor += 0.1

    profile: dict[str, dict[str, int]] = {}
    for season, ((med_lo, med_hi), (p90_lo, p90_hi)) in ranges.items():
        median_min = round(rng.randint(med_lo, med_hi) * factor)
        p90_min = max(median_min + 10, round(rng.randint(p90_lo, p90_hi) * factor))
        profile[season] = {"median_min": median_min, "p90_min": p90_min}
    return profile


def generate_seed(seed: int) -> dict[str, Any]:
    rng = random.Random(seed)
    trains: list[dict[str, Any]] = []

    for spec in TRAIN_SPECS:
        stops = _build_stops(spec, rng)
        delay_profile = _build_delay_profile(spec, rng)
        trains.append(
            {
                "train_no": spec["train_no"],
                "name": spec["name"],
                "train_type": spec["train_type"],
                "days_of_run": list(spec["days_of_run"]),
                "classes": list(spec["classes"]),
                "stops": stops,
                "delay_profile": delay_profile,
            }
        )

    return {
        "data_source": DATA_SOURCE,
        "disclaimer": DISCLAIMER,
        "seed": seed,
        "corridor_name": "Delhi–Patna–Howrah Mainline & Bhagalpur Loop",
        "stations": STATIONS,
        "trains": trains,
    }


def main() -> None:
    seed = int(os.getenv("SEED_RANDOM_STATE", "42"))
    dataset = generate_seed(seed)

    output_path = Path(__file__).resolve().parent.parent / "data" / "corridor_seed.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(dataset, fh, indent=2)
        fh.write("\n")

    print(
        f"Generated {output_path} (seed={seed}, "
        f"stations={len(dataset['stations'])}, trains={len(dataset['trains'])})"
    )


if __name__ == "__main__":
    main()
