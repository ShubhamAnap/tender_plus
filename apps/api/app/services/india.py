"""Indian states: canonical names, PIN-code → state, and state detection in free text (addresses, buyer names)."""

from __future__ import annotations

import re

STATES = [
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa", "Gujarat", "Haryana",
    "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya",
    "Mizoram", "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura",
    "Uttar Pradesh", "Uttarakhand", "West Bengal",
    "Andaman and Nicobar Islands", "Chandigarh", "Dadra and Nagar Haveli and Daman and Diu", "Delhi",
    "Jammu and Kashmir", "Ladakh", "Lakshadweep", "Puducherry",
]

_ALIASES = {
    "orissa": "Odisha", "pondicherry": "Puducherry", "nct of delhi": "Delhi", "new delhi": "Delhi",
    "jammu & kashmir": "Jammu and Kashmir", "j&k": "Jammu and Kashmir", "uttaranchal": "Uttarakhand",
    "andaman & nicobar": "Andaman and Nicobar Islands", "daman": "Dadra and Nagar Haveli and Daman and Diu",
}

# Large cities that often appear in GeM consignee addresses without a PIN code.
_CITIES = {
    "kolkata": "West Bengal", "calcutta": "West Bengal", "mumbai": "Maharashtra", "pune": "Maharashtra", "nagpur": "Maharashtra",
    "chennai": "Tamil Nadu", "coimbatore": "Tamil Nadu", "bengaluru": "Karnataka", "bangalore": "Karnataka",
    "hyderabad": "Telangana", "secunderabad": "Telangana", "lucknow": "Uttar Pradesh", "kanpur": "Uttar Pradesh",
    "noida": "Uttar Pradesh", "ghaziabad": "Uttar Pradesh", "prayagraj": "Uttar Pradesh", "varanasi": "Uttar Pradesh",
    "ranchi": "Jharkhand", "jamshedpur": "Jharkhand", "dhanbad": "Jharkhand", "patna": "Bihar", "bhopal": "Madhya Pradesh",
    "indore": "Madhya Pradesh", "jabalpur": "Madhya Pradesh", "raipur": "Chhattisgarh", "jaipur": "Rajasthan",
    "jodhpur": "Rajasthan", "ahmedabad": "Gujarat", "vadodara": "Gujarat", "surat": "Gujarat", "gandhinagar": "Gujarat",
    "bhubaneswar": "Odisha", "guwahati": "Assam", "dehradun": "Uttarakhand", "chandigarh": "Chandigarh",
    "thiruvananthapuram": "Kerala", "kochi": "Kerala", "visakhapatnam": "Andhra Pradesh", "vijayawada": "Andhra Pradesh",
    "gurugram": "Haryana", "gurgaon": "Haryana", "faridabad": "Haryana", "ludhiana": "Punjab", "amritsar": "Punjab",
    "shimla": "Himachal Pradesh", "srinagar": "Jammu and Kashmir", "jammu": "Jammu and Kashmir", "leh": "Ladakh",
}

# 3-digit PIN prefixes that differ from their 2-digit neighbours (checked first).
_PIN3 = {
    "160": "Chandigarh", "194": "Ladakh", "396": "Dadra and Nagar Haveli and Daman and Diu", "403": "Goa",
    "605": "Puducherry", "682": "Kerala", "737": "Sikkim", "744": "Andaman and Nicobar Islands",
    "790": "Arunachal Pradesh", "791": "Arunachal Pradesh", "792": "Arunachal Pradesh", "793": "Meghalaya", "794": "Meghalaya",
    "795": "Manipur", "796": "Mizoram", "797": "Nagaland", "798": "Nagaland", "799": "Tripura",
    "244": "Uttarakhand", "246": "Uttarakhand", "247": "Uttarakhand", "248": "Uttarakhand", "249": "Uttarakhand",
    "262": "Uttarakhand", "263": "Uttarakhand",
    "813": "Jharkhand", "814": "Jharkhand", "815": "Jharkhand", "816": "Jharkhand", "825": "Jharkhand", "826": "Jharkhand",
    "827": "Jharkhand", "828": "Jharkhand", "829": "Jharkhand", "831": "Jharkhand", "832": "Jharkhand", "833": "Jharkhand",
    "834": "Jharkhand", "835": "Jharkhand",
    "500": "Telangana", "501": "Telangana", "502": "Telangana", "503": "Telangana", "504": "Telangana", "505": "Telangana",
    "506": "Telangana", "507": "Telangana", "508": "Telangana", "509": "Telangana",
}
_PIN2 = {
    "11": "Delhi", "12": "Haryana", "13": "Haryana", "14": "Punjab", "15": "Punjab", "16": "Punjab", "17": "Himachal Pradesh",
    "18": "Jammu and Kashmir", "19": "Jammu and Kashmir", "20": "Uttar Pradesh", "21": "Uttar Pradesh", "22": "Uttar Pradesh",
    "23": "Uttar Pradesh", "24": "Uttar Pradesh", "25": "Uttar Pradesh", "26": "Uttar Pradesh", "27": "Uttar Pradesh",
    "28": "Uttar Pradesh", "30": "Rajasthan", "31": "Rajasthan", "32": "Rajasthan", "33": "Rajasthan", "34": "Rajasthan",
    "36": "Gujarat", "37": "Gujarat", "38": "Gujarat", "39": "Gujarat", "40": "Maharashtra", "41": "Maharashtra",
    "42": "Maharashtra", "43": "Maharashtra", "44": "Maharashtra", "45": "Madhya Pradesh", "46": "Madhya Pradesh",
    "47": "Madhya Pradesh", "48": "Madhya Pradesh", "49": "Chhattisgarh", "51": "Andhra Pradesh", "52": "Andhra Pradesh",
    "53": "Andhra Pradesh", "56": "Karnataka", "57": "Karnataka", "58": "Karnataka", "59": "Karnataka", "60": "Tamil Nadu",
    "61": "Tamil Nadu", "62": "Tamil Nadu", "63": "Tamil Nadu", "64": "Tamil Nadu", "67": "Kerala", "68": "Kerala",
    "69": "Kerala", "70": "West Bengal", "71": "West Bengal", "72": "West Bengal", "73": "West Bengal", "74": "West Bengal",
    "75": "Odisha", "76": "Odisha", "77": "Odisha", "78": "Assam", "80": "Bihar", "81": "Bihar", "82": "Bihar",
    "83": "Bihar", "84": "Bihar", "85": "Bihar",
}

_STATE_RE = re.compile(
    r"(?<![a-z])(" + "|".join(re.escape(s.lower()) for s in sorted([*STATES, *_ALIASES], key=len, reverse=True)) + r")(?![a-z])"
)
_CITY_RE = re.compile(r"(?<![a-z])(" + "|".join(sorted(_CITIES, key=len, reverse=True)) + r")(?![a-z])")


def canonical_state(name: str | None) -> str | None:
    """'KERALA' → 'Kerala', 'Orissa' → 'Odisha'; None if it is not a state (e.g. 'Ministry Of Power')."""
    if not name:
        return None
    low = name.strip().lower()
    for s in STATES:
        if s.lower() == low:
            return s
    return _ALIASES.get(low)


def state_from_pin(pin: str | None) -> str | None:
    if not pin or not re.fullmatch(r"[1-9]\d{5}", pin):
        return None
    return _PIN3.get(pin[:3]) or _PIN2.get(pin[:2])


def state_in_text(text: str | None) -> str | None:
    """First state (or well-known city) mentioned in an address / free text."""
    if not text:
        return None
    low = text.lower()
    m = _STATE_RE.search(low)
    if m:
        return canonical_state(m.group(1)) or _ALIASES.get(m.group(1))
    m = _CITY_RE.search(low)
    return _CITIES[m.group(1)] if m else None
