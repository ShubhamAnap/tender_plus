"""Static reference lists for the DEMO data generator.

Buyers are real public bodies (realistic context); competitor names are FICTIONAL so no real company
is ever shown with invented prices or wins. Every generated row is is_demo = true.
"""

from __future__ import annotations

# (name, ministry/department, state, type, abbr)
BUYERS: list[tuple[str, str | None, str | None, str, str]] = [
    ("Uttar Pradesh New & Renewable Energy Development Agency (UPNEDA)", "Dept. of Additional Energy Sources, UP", "Uttar Pradesh", "agency", "UPNEDA"),
    ("Jharkhand Renewable Energy Development Agency (JREDA)", "Energy Department, Jharkhand", "Jharkhand", "agency", "JREDA"),
    ("Solar Energy Corporation of India Ltd (SECI)", "Ministry of New and Renewable Energy", None, "psu", "SECI"),
    ("Uttar Pradesh Power Corporation Ltd", "Energy Department, UP", "Uttar Pradesh", "state", "UPPCL"),
    ("Public Works Department, Uttar Pradesh", "PWD UP", "Uttar Pradesh", "state", "PWDUP"),
    ("King George's Medical University, Lucknow", "Medical Education Dept, UP", "Uttar Pradesh", "state", "KGMU"),
    ("Jharkhand Bijli Vitran Nigam Ltd", "Energy Department, Jharkhand", "Jharkhand", "state", "JBVNL"),
    ("Rajendra Institute of Medical Sciences, Ranchi", "Health Dept, Jharkhand", "Jharkhand", "state", "RIMS"),
    ("Madhya Pradesh Urja Vikas Nigam Ltd", "New & Renewable Energy Dept, MP", "Madhya Pradesh", "agency", "MPUVN"),
    ("MP Power Management Company Ltd", "Energy Department, MP", "Madhya Pradesh", "state", "MPPMCL"),
    ("AIIMS Bhopal", "Ministry of Health & Family Welfare", "Madhya Pradesh", "central", "AIIMSB"),
    ("Maharashtra Energy Development Agency (MEDA)", "Industries, Energy & Labour Dept", "Maharashtra", "agency", "MEDA"),
    ("Maharashtra State Electricity Distribution Co Ltd", "Energy Department, Maharashtra", "Maharashtra", "state", "MSEDCL"),
    ("Municipal Corporation of Greater Mumbai", "Urban Development Dept", "Maharashtra", "state", "MCGM"),
    ("Central Public Works Department", "Ministry of Housing & Urban Affairs", None, "central", "CPWD"),
    ("Military Engineer Services", "Ministry of Defence", None, "central", "MES"),
    ("Northern Railway", "Ministry of Railways", "Uttar Pradesh", "central", "NR"),
    ("Bharat Sanchar Nigam Ltd", "Department of Telecommunications", None, "psu", "BSNL"),
    ("Navodaya Vidyalaya Samiti", "Ministry of Education", None, "central", "NVS"),
    ("Kendriya Vidyalaya Sangathan", "Ministry of Education", None, "central", "KVS"),
    ("Employees' State Insurance Corporation", "Ministry of Labour & Employment", None, "central", "ESIC"),
    ("Airports Authority of India", "Ministry of Civil Aviation", None, "psu", "AAI"),
    ("NTPC Ltd", "Ministry of Power", None, "psu", "NTPC"),
    ("Indian Institute of Technology Kanpur", "Ministry of Education", "Uttar Pradesh", "central", "IITK"),
    ("National Informatics Centre", "MeitY", None, "central", "NIC"),
    ("District Hospital, Gorakhpur", "Medical Health Dept, UP", "Uttar Pradesh", "state", "DHGKP"),
    ("Zila Parishad, Pune", "Rural Development Dept, Maharashtra", "Maharashtra", "state", "ZPPUNE"),
    ("Ranchi Smart City Corporation Ltd", "Urban Development, Jharkhand", "Jharkhand", "state", "RSCCL"),
]

# Fictional competitors: (name, state, aliases)
COMPETITORS: list[tuple[str, str, list[str]]] = [
    ("Voltaxis Power Systems Pvt Ltd", "Uttar Pradesh", ["M/s Voltaxis Power Systems", "VOLTAXIS POWER SYSTEMS PRIVATE LIMITED"]),
    ("Suryansh Solar Energy Pvt Ltd", "Uttar Pradesh", ["Suryansh Solar Energy Private Limited"]),
    ("Suryansh Solar Energies", "Uttar Pradesh", []),  # near-duplicate for the merge demo
    ("Kiranjyoti Renewables LLP", "Jharkhand", ["Kiran Jyoti Renewables"]),
    ("Pranav Electro Controls Pvt Ltd", "Maharashtra", ["M/s Pranav Electro Controls"]),
    ("Shaktiman Battery Works", "Madhya Pradesh", ["Shaktiman Batteries"]),
    ("Navtej Power Solutions Pvt Ltd", "Uttar Pradesh", ["Navtej Power Solution"]),
    ("Navtej Power Solutions Private Limited", "Uttar Pradesh", []),  # near-duplicate
    ("Arkdeep Energy Systems Ltd", "Maharashtra", ["ARKDEEP ENERGY SYSTEMS LIMITED"]),
    ("Gridwell Technologies Pvt Ltd", "Madhya Pradesh", []),
    ("Ujjwal Urja Infra Pvt Ltd", "Jharkhand", ["Ujjwal Urja Infrastructure"]),
    ("Helioscape Solar India Pvt Ltd", "Maharashtra", ["Helioscape Solar"]),
    ("Dhruva Ampere Industries", "Uttar Pradesh", []),
    ("Matrika Power Electronics Pvt Ltd", "Madhya Pradesh", ["Matrika Power Electronics"]),
    ("Sahyadri Cell & Storage Pvt Ltd", "Maharashtra", ["Sahyadri Cells"]),
    ("Trishul Electricals & Engineers", "Jharkhand", ["M/s Trishul Electricals"]),
    ("Ojasvi Green Energy Pvt Ltd", "Uttar Pradesh", []),
    ("Prabhat Inverters & Batteries", "Madhya Pradesh", ["Prabhat Inverters"]),
    ("Bluepeak Energy Storage Pvt Ltd", "Maharashtra", ["Blue Peak Energy Storage"]),
    ("Vajra UPS Systems", "Uttar Pradesh", ["Vajra UPS"]),
    ("Satpura Solar Tech", "Madhya Pradesh", []),
    ("Ganga Power Controls Pvt Ltd", "Uttar Pradesh", ["Ganga Power Control"]),
    ("Damodar Energy Solutions", "Jharkhand", []),
    ("Konkan Renewable Systems Pvt Ltd", "Maharashtra", ["Konkan Renewables"]),
    ("Indraprastha Power Devices Pvt Ltd", "Delhi", ["IP Power Devices"]),
    ("Saptarishi Lithium Pvt Ltd", "Maharashtra", ["Saptarishi Li-ion"]),
    ("Mahaveer Electro Engineers", "Madhya Pradesh", []),
    ("Subarnarekha Solar Pvt Ltd", "Jharkhand", ["Subarnarekha Solar Private Limited"]),
    ("Avadh Electricals & Solar", "Uttar Pradesh", []),
    ("Deccan Power Backup Systems", "Maharashtra", []),
    ("Narmada Urja Solutions Pvt Ltd", "Madhya Pradesh", ["Narmada Urja"]),
    ("Chhotanagpur Power Tech", "Jharkhand", []),
    ("Ekansh Energy Pvt Ltd", "Uttar Pradesh", []),
    ("Shreeji Stabilizers & Transformers", "Maharashtra", ["Shreeji Stabilisers"]),
    ("Pinnacle Volt Industries Pvt Ltd", "Delhi", ["Pinnacle Volt"]),
    ("Raghav Infra & Solar LLP", "Uttar Pradesh", []),
    ("Tapti Electricals Pvt Ltd", "Maharashtra", []),
    ("Bundelkhand Solar Solutions", "Madhya Pradesh", []),
    ("Amrit Power Engineers", "Jharkhand", ["M/s Amrit Power Engineers"]),
    ("Zenvolt Charging Systems Pvt Ltd", "Maharashtra", ["Zenvolt EV"]),
]

# Products: key, BOQ item, unit, (min, max) unit price in ₹, tags, title templates, qty range, category
PRODUCTS: list[dict] = [
    {"item": "Online UPS 1 kVA", "unit": "Nos", "price": (18_000, 28_000), "tags": ["ups"], "qty": (10, 120), "cat": "goods",
     "titles": ["Supply of {qty} Nos 1 kVA Online UPS with 30 min backup", "Procurement of 1 kVA Online UPS ({qty} Nos) for {place}", "Online UPS 1 kVA (Q2) - {qty} Nos"]},
    {"item": "Online UPS 3 kVA", "unit": "Nos", "price": (45_000, 70_000), "tags": ["ups"], "qty": (4, 60), "cat": "goods",
     "titles": ["Supply and installation of 3 kVA Online UPS with SMF batteries ({qty} Nos) at {place}", "3 kVA Online UPS System - {qty} Nos"]},
    {"item": "Online UPS 10 kVA", "unit": "Nos", "price": (160_000, 260_000), "tags": ["ups", "battery"], "qty": (2, 24), "cat": "goods",
     "titles": ["Supply, installation, testing and commissioning of 10 kVA Online UPS with 1 hr backup at {place}", "10 kVA 3-phase in / 1-phase out Online UPS - {qty} Nos"]},
    {"item": "Online UPS 20 kVA", "unit": "Nos", "price": (300_000, 480_000), "tags": ["ups", "battery"], "qty": (1, 12), "cat": "goods",
     "titles": ["SITC of 20 kVA Online UPS with VRLA battery bank for {place}", "Procurement of 20 kVA Online UPS (Modular) - {qty} Nos"]},
    {"item": "Online UPS 60 kVA", "unit": "Nos", "price": (800_000, 1_300_000), "tags": ["ups", "battery"], "qty": (1, 6), "cat": "goods",
     "titles": ["Supply, installation and commissioning of 60 kVA parallel redundant UPS system at {place}", "60 kVA Online UPS for data centre at {place}"]},
    {"item": "SMF VRLA Battery 12V 100Ah", "unit": "Nos", "price": (8_000, 12_000), "tags": ["battery"], "qty": (40, 600), "cat": "goods",
     "titles": ["Supply of 12V 100Ah SMF VRLA batteries ({qty} Nos) for UPS replacement at {place}", "Replacement of UPS batteries 12V 100Ah SMF - {qty} Nos"]},
    {"item": "SMF VRLA Battery 12V 42Ah", "unit": "Nos", "price": (3_500, 5_500), "tags": ["battery"], "qty": (50, 800), "cat": "goods",
     "titles": ["Supply of 12V 42Ah SMF batteries - {qty} Nos", "Procurement of VRLA batteries 12V 42Ah for UPS systems ({qty} Nos)"]},
    {"item": "Lithium (LiFePO4) Battery 48V 100Ah", "unit": "Nos", "price": (85_000, 140_000), "tags": ["lithium", "battery"], "qty": (4, 80), "cat": "goods",
     "titles": ["Supply of 48V 100Ah LiFePO4 battery modules with BMS ({qty} Nos)", "Lithium Ion (LiFePO4) battery bank 48V 100Ah for telecom sites - {qty} Nos"]},
    {"item": "Tubular Battery 150Ah", "unit": "Nos", "price": (12_000, 17_000), "tags": ["battery"], "qty": (20, 400), "cat": "goods",
     "titles": ["Supply of 150Ah tubular batteries for inverter systems ({qty} Nos)", "Tall tubular battery 150Ah C10 - {qty} Nos"]},
    {"item": "Grid-connected Rooftop Solar PV (per kWp)", "unit": "kWp", "price": (40_000, 58_000), "tags": ["solar", "rooftop"], "qty": (10, 500), "cat": "works",
     "titles": ["Design, supply, installation and commissioning of {qty} kWp grid connected rooftop solar PV plant at {place}", "RESCO / CAPEX rooftop solar {qty} kWp on government buildings, {place}"]},
    {"item": "Off-grid Solar Power Plant (per kWp)", "unit": "kWp", "price": (70_000, 110_000), "tags": ["solar", "off-grid", "battery"], "qty": (2, 60), "cat": "works",
     "titles": ["SITC of {qty} kWp off-grid solar power plant with battery bank at {place}", "Off-grid SPV power plants ({qty} kWp) for health centres in {place}"]},
    {"item": "Solar Hybrid Inverter 5 kVA", "unit": "Nos", "price": (55_000, 90_000), "tags": ["solar", "inverter"], "qty": (5, 80), "cat": "goods",
     "titles": ["Supply of 5 kVA solar hybrid inverter with MPPT charge controller ({qty} Nos)", "Hybrid solar inverter 5 kVA / 48V - {qty} Nos"]},
    {"item": "Solar PCU 10 kVA", "unit": "Nos", "price": (110_000, 180_000), "tags": ["solar", "inverter", "pcu"], "qty": (2, 40), "cat": "goods",
     "titles": ["Supply of 10 kVA solar PCU (power conditioning unit) - {qty} Nos", "Procurement of solar PCU 10 kVA with remote monitoring ({qty} Nos)"]},
    {"item": "Battery Energy Storage System (per kWh)", "unit": "kWh", "price": (18_000, 32_000), "tags": ["bess", "lithium"], "qty": (100, 5000), "cat": "works",
     "titles": ["Design, supply and commissioning of {qty} kWh Battery Energy Storage System (BESS) at {place}", "Pilot BESS project {qty} kWh with solar integration at {place}"]},
    {"item": "Solar Street Light (LED, 12W)", "unit": "Nos", "price": (17_000, 26_000), "tags": ["solar", "street light"], "qty": (50, 2000), "cat": "goods",
     "titles": ["Supply and installation of {qty} Nos solar LED street lights in {place}", "Solar street lighting system 12W - {qty} Nos"]},
    {"item": "Solar Water Pump 5 HP", "unit": "Nos", "price": (240_000, 360_000), "tags": ["solar", "pump"], "qty": (5, 150), "cat": "goods",
     "titles": ["Supply and installation of 5 HP solar water pumping systems ({qty} Nos) under PM-KUSUM", "Solar submersible pump 5 HP - {qty} Nos for {place}"]},
    {"item": "Servo Voltage Stabiliser 30 kVA", "unit": "Nos", "price": (75_000, 120_000), "tags": ["stabiliser"], "qty": (2, 30), "cat": "goods",
     "titles": ["Supply of 30 kVA servo controlled voltage stabiliser ({qty} Nos)", "Servo stabiliser 30 kVA 3-phase for {place}"]},
    {"item": "Isolation Transformer 10 kVA", "unit": "Nos", "price": (55_000, 85_000), "tags": ["transformer"], "qty": (2, 30), "cat": "goods",
     "titles": ["Supply of 10 kVA isolation transformer ({qty} Nos) for UPS systems", "Isolation transformer 10 kVA K-rated - {qty} Nos"]},
    {"item": "DC Fast EV Charger 30 kW", "unit": "Nos", "price": (600_000, 900_000), "tags": ["ev charger"], "qty": (1, 20), "cat": "goods",
     "titles": ["Supply, installation and commissioning of 30 kW DC fast EV chargers ({qty} Nos) at {place}", "EV charging stations (30 kW DC) - {qty} Nos"]},
    {"item": "Inverter 1.5 kVA with Battery", "unit": "Nos", "price": (25_000, 40_000), "tags": ["inverter", "battery"], "qty": (10, 300), "cat": "goods",
     "titles": ["Supply of 1.5 kVA inverter with 150Ah battery ({qty} sets) for schools", "Power backup: 1.5 kVA inverter with tubular battery - {qty} sets"]},
    {"item": "AMC of UPS Systems", "unit": "Year", "price": (150_000, 900_000), "tags": ["ups", "amc"], "qty": (1, 3), "cat": "services",
     "titles": ["Comprehensive annual maintenance contract of UPS systems and batteries at {place}", "CAMC of online UPS (various ratings) installed at {place}"]},
]

IRRELEVANT: list[dict] = [
    {"item": "Housekeeping services", "unit": "Month", "price": (150_000, 600_000), "qty": (12, 36), "cat": "services", "tags": [],
     "titles": ["Housekeeping and cleaning services at {place}", "Outsourcing of housekeeping manpower for {place}"]},
    {"item": "Office furniture", "unit": "Lot", "price": (200_000, 2_000_000), "qty": (1, 3), "cat": "goods", "tags": [],
     "titles": ["Supply of office furniture for {place}", "Procurement of modular workstations and chairs"]},
    {"item": "Civil works", "unit": "Job", "price": (2_000_000, 20_000_000), "qty": (1, 1), "cat": "works", "tags": [],
     "titles": ["Construction of boundary wall and approach road at {place}", "Civil work for renovation of administrative block at {place}"]},
    {"item": "Catering services", "unit": "Month", "price": (300_000, 900_000), "qty": (6, 24), "cat": "services", "tags": [],
     "titles": ["Catering services for hostel mess at {place}"]},
    {"item": "Stationery items", "unit": "Lot", "price": (50_000, 400_000), "qty": (1, 2), "cat": "goods", "tags": [],
     "titles": ["Supply of stationery items for the year 2026-27", "Printing and stationery rate contract"]},
    {"item": "Painting works", "unit": "Job", "price": (500_000, 3_000_000), "qty": (1, 1), "cat": "works", "tags": [],
     "titles": ["Painting of buildings and quarters at {place}"]},
    {"item": "Desktop computers", "unit": "Nos", "price": (45_000, 70_000), "qty": (10, 200), "cat": "goods", "tags": [],
     "titles": ["Supply of desktop computers ({qty} Nos) with Windows 11 Pro"]},
]

PLACES = {
    "Uttar Pradesh": [("Lucknow", "Lucknow"), ("Kanpur", "Kanpur Nagar"), ("Gorakhpur", "Gorakhpur"), ("Varanasi", "Varanasi"), ("Prayagraj", "Prayagraj"), ("Agra", "Agra"), ("Bareilly", "Bareilly")],
    "Jharkhand": [("Ranchi", "Ranchi"), ("Dhanbad", "Dhanbad"), ("Jamshedpur", "East Singhbhum"), ("Hazaribagh", "Hazaribagh"), ("Deoghar", "Deoghar")],
    "Madhya Pradesh": [("Bhopal", "Bhopal"), ("Indore", "Indore"), ("Jabalpur", "Jabalpur"), ("Gwalior", "Gwalior"), ("Sagar", "Sagar")],
    "Maharashtra": [("Mumbai", "Mumbai"), ("Pune", "Pune"), ("Nagpur", "Nagpur"), ("Nashik", "Nashik"), ("Aurangabad", "Aurangabad")],
    "Delhi": [("New Delhi", "New Delhi")],
    "Rajasthan": [("Jaipur", "Jaipur"), ("Jodhpur", "Jodhpur")],
    "Bihar": [("Patna", "Patna")],
    "Gujarat": [("Ahmedabad", "Ahmedabad")],
}

USERS = [
    ("Aarav Mehta", "admin@enertech.demo", "admin", "+91 98765 00001"),
    ("Priya Sharma", "manager@enertech.demo", "manager", "+91 98765 00002"),
    ("Karan Verma", "analyst@enertech.demo", "analyst", "+91 98765 00003"),
]
DEMO_PASSWORD = "Demo@12345"

NO_GO_REASONS = ["OEM authorisation not available", "Turnover criteria not met", "Delivery period too short", "Margin too low after L1 history", "Location outside service network"]
LOSS_REASONS = ["Price — L1 was 6% lower", "Technical disqualification (missing BIS certificate)", "Price — aggressive bid by local vendor", "Late EMD submission"]
