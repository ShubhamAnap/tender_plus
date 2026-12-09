"""DEMO data generator — `python -m seed.demo` (from apps/api).

Re-runnable: wipes previous demo rows first. Every generated row has is_demo = true.
Dates are relative to "now" (IST) so the dashboard always looks current.
"""

from __future__ import annotations

import hashlib
import random
import uuid
from datetime import datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import DEFAULT_ORG_ID, IST, REPO_ROOT
from app.core.db import SessionLocal
from app.core.security import hash_password
from app.models import (
    AlertLog,
    AuditLog,
    Bidder,
    BidResult,
    BidTracking,
    Corrigendum,
    CrawlRun,
    ExtractedFields,
    KeywordProfile,
    Notification,
    Organisation,
    ResultsQueueItem,
    SavedView,
    SourcePortal,
    Tender,
    TenderDocument,
    TenderDuplicate,
    TenderFavourite,
    TenderNote,
    User,
)
from app.services import settings_store
from app.services.normalise import normalise_bidder_name, normalise_org_name
from app.services.relevance import score_text
from app.services.tracking import DEFAULT_CHECKLIST
from seed import data as D
from seed.wipe_demo import wipe

ORG = DEFAULT_ORG_ID
rng = random.Random(20261209)
NOW = datetime.now(IST)

# Portal mix: 292 + 8 CPPP duplicates (make_duplicates) = 300 tenders
PORTAL_PLAN = {"gem": 90, "cppp": 42, "up_nic": 32, "jh_nic": 24, "mp_nic": 24, "mh_nic": 30, "upneda": 17, "jreda": 17, "seci": 16}
PORTAL_STATES = {"up_nic": "Uttar Pradesh", "jh_nic": "Jharkhand", "mp_nic": "Madhya Pradesh", "mh_nic": "Maharashtra", "upneda": "Uttar Pradesh", "jreda": "Jharkhand"}
PORTAL_BUYERS = {
    "upneda": ["UPNEDA"], "jreda": ["JREDA"], "seci": ["SECI"],
    "up_nic": ["UPPCL", "PWDUP", "KGMU", "DHGKP", "UPNEDA"], "jh_nic": ["JBVNL", "RIMS", "RSCCL", "JREDA"],
    "mp_nic": ["MPUVN", "MPPMCL"], "mh_nic": ["MSEDCL", "MCGM", "ZPPUNE", "MEDA"],
}
PRODUCT_BIAS = {"seci": ["Battery Energy", "Rooftop", "Off-grid"], "upneda": ["Rooftop", "Off-grid", "Street", "Pump", "PCU"],
                "jreda": ["Rooftop", "Off-grid", "Street", "Pump", "Hybrid"], "mh_nic": [], "mp_nic": []}


def d(v: float) -> Decimal:
    return Decimal(str(round(v, 2)))


def round_money(v: float) -> float:
    if v > 1e7:
        return round(v, -4)
    if v > 1e5:
        return round(v, -3)
    return round(v, -2)


def ist_at(day: datetime, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(day.astimezone(IST).date(), time(hour, minute), tzinfo=IST)


# ---------------------------------------------------------------- portals / users / orgs


def load_portals(db: Session) -> dict[str, SourcePortal]:
    cfg = yaml.safe_load((REPO_ROOT / "scrapers" / "portals.yaml").read_text(encoding="utf-8"))
    out: dict[str, SourcePortal] = {}
    for p in cfg["portals"]:
        row = db.scalar(select(SourcePortal).where(SourcePortal.code == p["code"]))
        if row is None:
            row = SourcePortal(org_id=ORG, code=p["code"], is_demo=False)
            db.add(row)
        row.name, row.family, row.base_url, row.state = p["name"], p["family"], p["base_url"], p.get("state")
        row.schedule_cron = p.get("schedule")
        row.requires_india_ip = bool(p.get("requires_india_ip"))
        row.enabled = p["family"] != "manual"
        row.config = row.config or {}
        out[p["code"]] = row
    db.flush()
    return out


def make_users(db: Session) -> list[User]:
    users = []
    pw = hash_password(D.DEMO_PASSWORD)
    for name, email, role, phone in D.USERS:
        u = User(org_id=ORG, name=name, email=email, role=role, phone=phone, password_hash=pw, is_demo=True,
                 notification_prefs={"email": True, "in_app": True, "whatsapp": False, "push": False, "digest_time": "08:00",
                                     "quiet_hours": {"from": "21:00", "to": "07:00"}, "reminder_days": [7, 3, 1], "corrigendum_alerts": True},
                 preferences={"density": "comfortable", "default_view": "table", "landing_page": "/dashboard", "number_format": "lakh_crore"})
        db.add(u)
        users.append(u)
    db.flush()
    return users


def make_buyers(db: Session) -> dict[str, Organisation]:
    out = {}
    for name, ministry, state, typ, abbr in D.BUYERS:
        o = Organisation(org_id=ORG, name=name, normalised_name=normalise_org_name(name), ministry=ministry, department=None,
                         state=state, type=typ, is_demo=True)
        db.add(o)
        out[abbr] = o
    db.flush()
    return out


def make_bidders(db: Session) -> tuple[list[Bidder], Bidder]:
    us = db.scalar(select(Bidder).where(Bidder.org_id == ORG, Bidder.is_us.is_(True)))
    if us is None:
        us = Bidder(org_id=ORG, name="Enertech UPS Pvt Ltd", normalised_name=normalise_bidder_name("Enertech UPS Pvt Ltd"),
                    aliases=["M/s Enertech UPS", "ENERTECH UPS PRIVATE LIMITED"], is_us=True, state="Uttar Pradesh", is_demo=False)
        db.add(us)
    comps = []
    for name, state, aliases in D.COMPETITORS:
        gst = f"{rng.choice(['09', '20', '23', '27', '07'])}{''.join(rng.choice('ABCDEFGHJKLMNPRSTUVWXYZ') for _ in range(5))}{rng.randint(1000, 9999)}{rng.choice('ABCDEFGH')}1Z{rng.randint(1, 9)}"
        b = Bidder(org_id=ORG, name=name, normalised_name=normalise_bidder_name(name), aliases=aliases, state=state, gstin=gst,
                   is_demo=True, notes=None)
        db.add(b)
        comps.append(b)
    db.flush()
    return comps, us


# ---------------------------------------------------------------- tenders


def pick_product(portal_code: str) -> tuple[dict, bool]:
    if rng.random() < 0.15:
        return rng.choice(D.IRRELEVANT), False
    bias = PRODUCT_BIAS.get(portal_code) or []
    if bias and rng.random() < 0.75:
        cands = [p for p in D.PRODUCTS if any(b.lower() in p["item"].lower() for b in bias)]
        if cands:
            return rng.choice(cands), True
    return rng.choice(D.PRODUCTS), True


def ref_for(code: str, buyer_abbr: str, i: int, year: int) -> tuple[str, str]:
    n = rng.randint(100000, 999999)
    fy = f"{year}-{str(year + 1)[-2:]}"
    if code == "gem":
        bid = f"{rng.randint(5000000, 7999999)}"
        return f"GEM/{year}/B/{bid}", bid
    if code == "cppp":
        return f"{buyer_abbr}/{rng.choice(['E&M', 'ELECT', 'PROC', 'C&P'])}/{fy}/{rng.randint(10, 999)}", f"{year}_{buyer_abbr}_{n}_1"
    if code == "upneda":
        return f"UPNEDA/Tender/{fy}/{i + 11}", f"UPNEDA-{year}-{n}"
    if code == "jreda":
        return f"JREDA/Solar/{rng.randint(100, 999)}/{fy}", f"JREDA-{year}-{n}"
    if code == "seci":
        return f"SECI/C&P/TD/{year}/{rng.randint(100, 999)}", f"SECI-{year}-{n}"
    return f"Tender No. {rng.randint(10, 299)}/EE/{buyer_abbr}/{fy}", f"{year}_{buyer_abbr}_{n}_1"


def tender_dates(kind: str) -> dict[str, datetime]:
    if kind == "open":
        # Weighted towards recent: some today, many this week; deadlines in the future.
        r = rng.random()
        if r < 0.14:
            pub = NOW - timedelta(minutes=rng.randint(5, max(10, NOW.hour * 60 + NOW.minute - 5)))
        elif r < 0.45:
            pub = NOW - timedelta(days=rng.randint(1, 7), hours=rng.randint(0, 10))
        else:
            pub = NOW - timedelta(days=rng.randint(8, 28), hours=rng.randint(0, 10))
        end_day = NOW + timedelta(days=rng.choice([1, 2, 2, 3, 4, 5, 6, 8, 10, 12, 15, 18, 21, 25, 30, 35]))
    else:
        pub = NOW - timedelta(days=rng.randint(30, 355), hours=rng.randint(0, 12))
        end_day = pub + timedelta(days=rng.randint(12, 30))
        if end_day > NOW - timedelta(days=2):
            end_day = NOW - timedelta(days=rng.randint(2, 6))
    pub = pub.replace(minute=rng.choice([0, 15, 30, 45]), second=0, microsecond=0)
    end = ist_at(end_day, rng.choice([11, 13, 15, 15, 17, 18]))
    return {
        "published_at": pub,
        "bid_start_at": pub + timedelta(hours=1),
        "bid_end_at": end,
        "bid_open_at": end + timedelta(minutes=30) if rng.random() < 0.7 else end + timedelta(days=1),
        "prebid_at": ist_at(pub + timedelta(days=rng.randint(3, 7)), 11) if rng.random() < 0.45 else None,
    }


def make_tenders(db: Session, portals: dict[str, SourcePortal], buyers: dict[str, Organisation]) -> list[tuple[Tender, dict, bool, int]]:
    """Return [(tender, product, relevant, qty)]."""
    out = []
    central = ["CPWD", "MES", "NR", "BSNL", "NVS", "KVS", "ESIC", "AAI", "NTPC", "IITK", "NIC", "AIIMSB", "SECI"]
    idx = 0
    # 106 open (+8 open duplicates), 186 historical
    kinds = ["open"] * 106 + ["past"] * 186
    rng.shuffle(kinds)
    plan = [code for code, n in PORTAL_PLAN.items() for _ in range(n)]
    rng.shuffle(plan)
    for code, kind in zip(plan, kinds, strict=True):
        abbr = rng.choice(PORTAL_BUYERS.get(code) or central + ["UPPCL", "MSEDCL", "JBVNL", "MPPMCL", "KGMU"])
        buyer = buyers[abbr]
        state = PORTAL_STATES.get(code) or buyer.state or rng.choice(["Uttar Pradesh", "Maharashtra", "Madhya Pradesh", "Jharkhand", "Delhi", "Rajasthan", "Bihar", "Gujarat"])
        city, district = rng.choice(D.PLACES.get(state, [("New Delhi", "New Delhi")]))
        product, relevant = pick_product(code)
        qty = rng.randint(*product["qty"])
        unit_price = rng.uniform(*product["price"])
        value = round_money(unit_price * qty * rng.uniform(1.0, 1.12))
        title = rng.choice(product["titles"]).format(qty=qty, place=f"{city}")
        if product["item"].startswith(("Online UPS", "SMF", "Lithium")) and rng.random() < 0.3:
            title += f" — {buyer.name.split('(')[0].strip()}"
        dates = tender_dates(kind)
        year = dates["published_at"].year
        ref, ptid = ref_for(code, abbr, idx, year)
        emd_pct = rng.choice([0.0, 0.01, 0.02, 0.02, 0.03, 0.05]) if code != "gem" else rng.choice([0.0, 0.0, 0.02, 0.03])
        emd = round_money(value * emd_pct) if emd_pct else None
        msme = code == "gem" or rng.random() < 0.55
        desc_lines = [
            f"{buyer.name} invites online bids for {product['item'].lower()} ({qty} {product['unit']}) for {city}, {state}.",
            f"Scope: supply, installation, testing and commissioning including {rng.choice(['3 years', '5 years', '2 years'])} comprehensive warranty.",
            rng.choice([
                "Bidders must have supplied similar items to Central/State Government departments in the last 3 years.",
                "OEM or authorised dealer of OEM with valid authorisation certificate.",
                "Make in India (Class-I local supplier) preference applies as per DPIIT orders.",
                "MNRE / BIS approved products only. ALMM-listed modules mandatory.",
            ]),
            "This is DEMO data generated by TenderPulse for Phase 0.",
        ]
        status = "open"
        if kind == "past":
            status = "closed"
        portal = portals[code]
        t = Tender(
            org_id=ORG, portal_id=portal.id, buyer_id=buyer.id, ref_no=ref, portal_tender_id=ptid, title=title,
            description="\n".join(desc_lines), category=product["cat"], product_tags=list(product["tags"]),
            tender_value=d(value) if rng.random() > 0.06 or code == "gem" else None, emd_amount=d(emd) if emd else None, emd_exempt_msme=msme,
            doc_fee=d(rng.choice([0, 0, 500, 1000, 1180, 2000, 5000])) if code != "gem" else None,
            location=f"{city}, {state}", state=state, district=district, status=status,
            source_url=f"{portal.base_url}#demo-{ptid}", fetched_at=NOW - timedelta(hours=rng.randint(1, 30)),
            last_verified_at=NOW - timedelta(hours=rng.randint(1, 48)), is_demo=True, **dates,
            tender_type=rng.choices(["open", "limited", "single", "global", "pac"], weights=[78, 9, 4, 4, 5])[0],
            startup_exempt=code == "gem" and rng.random() < 0.6 or rng.random() < 0.15,
            surety_bond_allowed=rng.random() < 0.3,
        )
        score, _ = score_text(title, t.description)
        t.relevance_score = score if relevant else min(score, rng.randint(0, 12))
        t.content_hash = hashlib.sha256((ref + title + str(value)).encode()).hexdigest()
        db.add(t)
        out.append((t, product, relevant, qty))
        idx += 1
    db.flush()
    return out


def make_documents_and_extracted(db: Session, tenders: list[tuple[Tender, dict, bool, int]], users: list[User]) -> None:
    for t, product, relevant, qty in tenders:
        docs = [("NIT_" + (t.ref_no or "tender").replace("/", "_")[:40] + ".pdf", "nit", rng.randint(3, 12))]
        if rng.random() < 0.8:
            docs.append(("BOQ.pdf", "boq", rng.randint(1, 4)))
        if rng.random() < 0.6:
            docs.append(("Technical_Specifications.pdf", "bid_doc", rng.randint(4, 30)))
        if rng.random() < 0.3:
            docs.append(("ATC_Additional_Terms.pdf", "other", rng.randint(1, 6)))
        for name, kind, pages in docs:
            db.add(TenderDocument(org_id=ORG, tender_id=t.id, name=name, kind=kind, url=t.source_url, storage_key=f"demo/{t.id}/{name}",
                                  pages=pages, size_bytes=pages * rng.randint(40_000, 160_000), text_extracted=relevant, is_demo=True))
        if not relevant and rng.random() < 0.7:
            continue
        value = float(t.tender_value) if t.tender_value else None
        conf = round(rng.uniform(0.72, 0.97), 2)
        verified = rng.random() < 0.25
        db.add(ExtractedFields(
            org_id=ORG, tender_id=t.id, is_demo=True,
            emd=t.emd_amount, tender_value=t.tender_value,
            turnover_req=d(round_money(value * rng.choice([0.3, 0.5, 1.0]))) if value else None,
            experience_req=rng.choice([
                "At least one similar order of 80% of estimated value, or two of 50%, or three of 40% in the last 3 years.",
                "Minimum 3 years of experience in supply of similar items to Govt./PSU.",
                "Past performance: 30% of bid quantity supplied in any one of the last 3 financial years.",
            ]),
            oem_required=rng.random() < 0.5, msme_exemption=t.emd_exempt_msme, make_in_india_clause=rng.random() < 0.8,
            bid_validity_days=rng.choice([90, 120, 180]), performance_security_pct=rng.choice([3.0, 5.0, 5.0, 10.0]),
            boq_items=[{"item": product["item"], "qty": qty, "unit": product["unit"], "spec": f"As per technical specification, {rng.choice(['IS 16242', 'IEC 62040-3', 'IS 16270', 'MNRE 2024'])}"}]
            + ([{"item": "Installation & commissioning", "qty": 1, "unit": "Job", "spec": "Including cabling"}] if product["cat"] != "services" else []),
            key_dates={"prebid": t.prebid_at.isoformat() if t.prebid_at else None, "bid_end": t.bid_end_at.isoformat() if t.bid_end_at else None},
            eligibility_summary="Indian manufacturer/authorised dealer; similar work experience; turnover criterion; EMD or MSME exemption.",
            page_refs={"emd": rng.randint(1, 4), "tender_value": 1, "turnover_req": rng.randint(5, 9), "experience_req": rng.randint(5, 9),
                       "oem_required": rng.randint(6, 12), "bid_validity_days": rng.randint(2, 5), "performance_security_pct": rng.randint(8, 14)},
            confidence=conf, model="demo-seed",
            verified_by_user_id=users[2].id if verified else None, verified_at=NOW - timedelta(days=rng.randint(0, 20)) if verified else None,
        ))
    db.flush()


def make_corrigenda(db: Session, tenders: list[tuple[Tender, dict, bool, int]]) -> None:
    candidates = [t for t, *_ in tenders]
    for t in rng.sample(candidates, 46):
        n = 1 if rng.random() < 0.75 else 2
        for k in range(n):
            pub = (t.published_at or NOW) + timedelta(days=rng.randint(2, 6) + k * 3)
            if pub > NOW:
                pub = NOW - timedelta(hours=rng.randint(1, 20))
            kind = rng.choice(["deadline", "deadline", "emd", "qty", "prebid"])
            if kind == "deadline" and t.bid_end_at:
                old = t.bid_end_at - timedelta(days=rng.choice([3, 5, 7]))
                changes = [{"field": "Bid end date", "old": old.strftime("%d %b %Y, %I:%M %p"), "new": t.bid_end_at.strftime("%d %b %Y, %I:%M %p")}]
                title = "Extension of bid submission date"
            elif kind == "emd" and t.emd_amount:
                old_emd = float(t.emd_amount) * 1.5
                changes = [{"field": "EMD", "old": f"₹{old_emd:,.0f}", "new": f"₹{float(t.emd_amount):,.0f}"}]
                title = "Revision of EMD amount"
            elif kind == "qty":
                changes = [{"field": "BOQ quantity (item 1)", "old": str(rng.randint(5, 50)), "new": "As per revised BOQ"},
                           {"field": "Technical specification", "old": "Clause 4.2 (battery backup 30 min)", "new": "Clause 4.2 (battery backup 60 min)"}]
                title = "Amendment in BOQ and technical specification"
            else:
                changes = [{"field": "Pre-bid meeting", "old": "Physical", "new": "Online (VC link on portal)"}]
                title = "Change in pre-bid meeting mode"
            doc = TenderDocument(org_id=ORG, tender_id=t.id, name=f"Corrigendum_{k + 1}.pdf", kind="corrigendum", url=t.source_url,
                                 storage_key=f"demo/{t.id}/corrigendum_{k + 1}.pdf", pages=1, size_bytes=48_000, is_demo=True)
            db.add(doc)
            db.flush()
            db.add(Corrigendum(org_id=ORG, tender_id=t.id, published_at=pub, title=title, changes=changes, document_id=doc.id, is_demo=True))
    db.flush()


def make_results(db: Session, tenders: list[tuple[Tender, dict, bool, int]], comps: list[Bidder], us: Bidder) -> list[Tender]:
    past = [(t, p, rel, q) for t, p, rel, q in tenders if t.status == "closed"]
    rng.shuffle(past)
    # Relevant ones first so analytics have product price history.
    past.sort(key=lambda x: not x[2])
    awarded = past[:150]
    rest = past[150:]
    by_state: dict[str, list[Bidder]] = {}
    for c in comps:
        by_state.setdefault(c.state or "", []).append(c)
    for t, product, relevant, qty in awarded:
        n = rng.choices([2, 3, 4, 5], weights=[2, 4, 4, 3])[0]
        local = by_state.get(t.state or "", [])
        pool = list(dict.fromkeys((rng.sample(local, min(len(local), 3)) if local else []) + rng.sample(comps, 6)))
        chosen = pool[:n]
        if relevant and rng.random() < 0.42:
            chosen[rng.randrange(len(chosen))] = us
        est = float(t.tender_value) if t.tender_value else rng.uniform(*product["price"]) * qty
        price = est * rng.uniform(0.74, 0.99)
        prices = []
        for _ in chosen:
            prices.append(round_money(price))
            price *= rng.uniform(1.005, 1.09)
        rng.shuffle(chosen)
        # Enertech wins ~35% of the time it bids: bias its position.
        if us in chosen:
            i = chosen.index(us)
            target = 0 if rng.random() < 0.38 else rng.randint(1, len(chosen) - 1)
            chosen[i], chosen[target] = chosen[target], chosen[i]
        award = (t.bid_open_at or t.bid_end_at or NOW) + timedelta(days=rng.randint(7, 40))
        if award > NOW:
            award = NOW - timedelta(days=rng.randint(1, 5))
        dq = n >= 4 and rng.random() < 0.25
        rank = 1
        for i, (b, p) in enumerate(zip(chosen, prices, strict=True)):
            disq = dq and i == len(chosen) - 1
            db.add(BidResult(
                org_id=ORG, tender_id=t.id, bidder_id=b.id, rank=None if disq else rank, quoted_price=d(p) if not disq else None,
                technical_status="disqualified" if disq else "qualified", is_winner=(rank == 1 and not disq),
                awarded_value=d(p) if rank == 1 and not disq else None, award_date=award,
                source=rng.choice(["scraped", "scraped", "scraped", "manual", "apify"]), source_url=t.source_url, is_demo=True,
            ))
            if not disq:
                rank += 1
        t.status = "awarded"
    # A few cancelled / retendered among the rest.
    for t, *_ in rest[:8]:
        t.status = "cancelled"
    for t, *_ in rest[8:14]:
        t.status = "retendered"
    db.flush()
    return [t for t, *_ in rest[14:]]  # closed, no results yet


def make_queue(db: Session, closed_no_results: list[Tender], users: list[User]) -> None:
    for i, t in enumerate(closed_no_results[:17]):
        status = "pending" if i < 12 else ("captured" if i < 15 else "skipped")
        db.add(ResultsQueueItem(org_id=ORG, tender_id=t.id, url=t.source_url, reason="captcha" if i % 4 else "login", status=status,
                                assigned_to=users[2].id if i % 3 == 0 else None,
                                captured_at=NOW - timedelta(days=i) if status == "captured" else None, is_demo=True))
    db.flush()


def make_duplicates(db: Session, tenders: list[tuple[Tender, dict, bool, int]], portals: dict[str, SourcePortal]) -> None:
    """The same tender published on a state/agency portal AND on CPPP."""
    src = [t for t, *_ in tenders if t.status == "open" and portals["cppp"].id != t.portal_id and t.portal_id != portals["gem"].id][:8]
    for t in src:
        dup = Tender(
            org_id=ORG, portal_id=portals["cppp"].id, buyer_id=t.buyer_id, ref_no=t.ref_no, portal_tender_id=f"CPPP-{t.portal_tender_id}",
            title=t.title, description=t.description, category=t.category, product_tags=t.product_tags, tender_value=t.tender_value,
            emd_amount=t.emd_amount, emd_exempt_msme=t.emd_exempt_msme, doc_fee=t.doc_fee, published_at=(t.published_at or NOW) + timedelta(hours=6),
            bid_start_at=t.bid_start_at, bid_end_at=t.bid_end_at, bid_open_at=t.bid_open_at, prebid_at=t.prebid_at, location=t.location,
            state=t.state, district=t.district, status=t.status, source_url=f"{portals['cppp'].base_url}#demo-dup-{t.portal_tender_id}",
            relevance_score=t.relevance_score, fetched_at=t.fetched_at, last_verified_at=t.last_verified_at, is_demo=True,
        )
        db.add(dup)
        db.flush()
        db.add(TenderDuplicate(org_id=ORG, primary_id=t.id, duplicate_id=dup.id, reason="ref_no", similarity=1.0, is_demo=True))
    db.flush()


def make_tracking(db: Session, tenders: list[tuple[Tender, dict, bool, int]], users: list[User], us: Bidder) -> list[BidTracking]:
    open_rel = sorted([t for t, _, rel, _ in tenders if rel and t.status == "open"], key=lambda t: t.bid_end_at or NOW)
    closing = [t for t in open_rel if t.bid_end_at and t.bid_end_at < NOW + timedelta(days=7)]
    later = [t for t in open_rel if t not in closing]
    closed_rel = [t for t, _, rel, _ in tenders if rel and t.status == "closed"]
    us_results = db.scalars(select(BidResult).where(BidResult.bidder_id == us.id)).all()
    won = [r.tender_id for r in us_results if r.is_winner]
    lost = [r.tender_id for r in us_results if not r.is_winner]
    tmap = {t.id: t for t, *_ in tenders}

    # 25 tracked tenders: open ones for early stages (closing-soon first), closed ones for bid stages.
    used: set[uuid.UUID] = set()

    def take(n: int, *sources: list[Tender]) -> list[Tender]:
        out: list[Tender] = []
        for src in sources:
            for t in src:
                if len(out) == n:
                    return out
                if t.id not in used:
                    used.add(t.id)
                    out.append(t)
        return out

    any_open = open_rel + [t for t, *_ in tenders if t.status == "open"]
    any_closed = closed_rel + [t for t, *_ in tenders if t.status in ("closed", "awarded") and t.id not in set(won) | set(lost)]
    plan: list[tuple[str, Tender]] = []
    for stage, n, sources in [
        ("won", 2, [[tmap[i] for i in won]]), ("lost", 2, [[tmap[i] for i in lost]]),
        ("identified", 4, [closing[:2], later, any_open]), ("reviewing", 3, [closing, later, any_open]),
        ("go", 2, [closing, later, any_open]), ("preparing", 3, [closing, later, any_open]), ("no_go", 3, [later, any_open]),
        ("submitted", 3, [any_closed]), ("tech_eval", 2, [any_closed]), ("fin_eval", 1, [any_closed]),
    ]:
        plan += [(stage, t) for t in take(n, *sources)]
    rows = []
    for pos, (stage, t) in enumerate(plan):
        checklist = [dict(c) for c in DEFAULT_CHECKLIST]
        progress = {"identified": 0, "reviewing": 1, "go": 2, "no_go": 0, "preparing": 4, "submitted": 6, "tech_eval": 6, "fin_eval": 6, "won": 6, "lost": 6}[stage]
        for c in checklist[:progress]:
            c["done"] = True
        reason = None
        if stage == "no_go":
            reason = rng.choice(D.NO_GO_REASONS)
        elif stage == "lost":
            reason = rng.choice(D.LOSS_REASONS)
        elif stage == "won":
            reason = "L1 by a small margin"
        quote = None
        if stage in ("preparing", "submitted", "tech_eval", "fin_eval", "won", "lost") and t.tender_value:
            quote = d(round_money(float(t.tender_value) * rng.uniform(0.8, 0.95)))
            if stage in ("won", "lost"):
                r = db.scalar(select(BidResult).where(BidResult.tender_id == t.id, BidResult.bidder_id == us.id))
                quote = r.quoted_price if r else quote
        tr = BidTracking(org_id=ORG, tender_id=t.id, stage=stage, position=(pos + 1) * 1000, owner_user_id=rng.choice(users).id, our_quote=quote,
                         decision_reason=reason, notes=rng.choice([None, "Check BIS certificate validity before submission.", "Customer prefers modular UPS.",
                                                                  "Site visit planned next week.", "Ask OEM for revised price."]),
                         checklist=checklist, reminders={"days_before": [7, 3, 1], "sent": []}, is_demo=True)
        db.add(tr)
        rows.append(tr)
    db.flush()
    return rows


def make_profiles(db: Session, users: list[User]) -> list[KeywordProfile]:
    admin, manager, analyst = users
    specs = [
        (manager, "UPS & batteries — North & East India", ["UPS", "online UPS", "SMF", "VRLA", "battery"], ["street light"], "any",
         ["Uttar Pradesh", "Jharkhand", "Madhya Pradesh"], [], None, None, None, "instant", ["email", "in_app"]),
        (analyst, "Solar rooftop & off-grid", ["solar", "rooftop", "off-grid", "PCU", "hybrid inverter"], ["street light", "pump"], "any",
         [], [], None, None, None, "daily_digest", ["email", "in_app"]),
        (admin, "BESS & lithium (high value)", ["BESS", "energy storage", "lithium", "LiFePO4"], [], "any",
         [], [], 5_000_000, None, None, "weekly", ["email"]),
        (analyst, "GeM UPS bids under ₹25 L", ["UPS"], ["AMC", "maintenance"], "any", [], ["gem"], None, 2_500_000, 100_000, "daily_digest", ["email", "in_app"]),
    ]
    out = []
    for u, name, inc, exc, mode, states, portals, minv, maxv, maxemd, freq, ch in specs:
        p = KeywordProfile(org_id=ORG, user_id=u.id, name=name, include_keywords=inc, exclude_keywords=exc, match_mode=mode, states=states,
                           portals=portals, buyers=[], categories=[], min_value=d(minv) if minv else None, max_value=d(maxv) if maxv else None,
                           max_emd=d(maxemd) if maxemd else None, min_days_to_deadline=2 if freq == "instant" else None, frequency=freq,
                           channels=ch, recipients=[u.email], active=True, is_demo=True)
        db.add(p)
        out.append(p)
    db.flush()
    return out


def make_alert_log(db: Session, profiles: list[KeywordProfile], tenders: list[tuple[Tender, dict, bool, int]]) -> None:
    recent = [t for t, _, rel, _ in tenders if rel and t.published_at and t.published_at > NOW - timedelta(days=21)]
    seen: set[tuple[uuid.UUID, uuid.UUID]] = set()
    for _ in range(70):
        p = rng.choice(profiles)
        t = rng.choice(recent)
        if (p.id, t.id) in seen:
            continue
        seen.add((p.id, t.id))
        sent = min(NOW, (t.published_at or NOW) + timedelta(hours=rng.randint(1, 20)))
        status = "sent" if rng.random() > 0.05 else "failed"
        db.add(AlertLog(org_id=ORG, profile_id=p.id, tender_id=t.id, channel="email", kind="instant" if p.frequency == "instant" else "digest",
                        recipients=list(p.recipients), subject=f"TenderPulse: new tenders for “{p.name}”", sent_at=sent, status=status,
                        error="SMTP timeout (demo)" if status == "failed" else None,
                        opened_at=sent + timedelta(hours=rng.randint(1, 30)) if status == "sent" and rng.random() < 0.6 else None, is_demo=True))
    db.flush()


def make_notifications(db: Session, users: list[User], tracked: list[BidTracking], tenders: list[tuple[Tender, dict, bool, int]]) -> None:
    open_t = [t for t, _, rel, _ in tenders if rel and t.status == "open"]
    corr_t = [c.tender_id for c in db.scalars(select(Corrigendum)).all()]
    for u in users:
        items = []
        for t in rng.sample(open_t, 5):
            items.append(("alert", "New tender matches your alert", t.title, f"/tenders/{t.id}"))
        for tid in rng.sample(corr_t, min(3, len(corr_t))):
            items.append(("corrigendum", "Corrigendum published on a tracked tender", "Bid end date extended — see the diff.", f"/tenders/{tid}?tab=corrigenda"))
        for tr in rng.sample(tracked, 3):
            items.append(("deadline", "3 days left to bid", "Tracked tender deadline approaching.", f"/tenders/{tr.tender_id}"))
        items.append(("system", "Source health warning: JREDA", "0 items in the last 2 runs (demo).", "/sources"))
        items.append(("system", "Welcome to TenderPulse (DEMO data)", "All data you see is demo data for Phase 0.", "/help"))
        for i, (kind, title, body, link) in enumerate(items):
            db.add(Notification(org_id=ORG, user_id=u.id, kind=kind, title=title, body=body[:300], link=link,
                                read_at=None if i < 6 else NOW - timedelta(hours=i), is_demo=True,
                                created_at=NOW - timedelta(hours=i * 5 + rng.randint(0, 4))))
    db.flush()


def make_crawl_runs(db: Session, portals: dict[str, SourcePortal]) -> None:
    for code, p in portals.items():
        if p.family == "manual":
            continue
        health = {"jreda": "warning", "upneda": "down"}.get(code, "ok")
        for k in range(10):
            start = NOW - timedelta(hours=6 * (k + 1) + rng.randint(0, 3))
            zero = (code == "jreda" and k < 2) or (code == "upneda" and k < 3)
            failed = code == "upneda" and k < 3
            new, upd = (0, 0) if zero else (rng.randint(0, 14), rng.randint(0, 30))
            errs = rng.randint(5, 12) if failed else rng.choice([0, 0, 0, 1])
            log = (f"[DEMO] fetched listing pages; new={new} updated={upd} errors={errs}\n"
                   + ("ConnectTimeout: portal did not respond within 30s (x3)\n" if failed else "")
                   + ("Warning: 0 items parsed — selectors may need update\n" if zero and not failed else ""))
            db.add(CrawlRun(org_id=ORG, portal_id=p.id, started_at=start, finished_at=start + timedelta(minutes=rng.randint(1, 9)),
                            status="failed" if failed else "success", items_new=new, items_updated=upd, errors=errs, log=log, is_demo=True))
        p.health = health
        p.last_run_at = NOW - timedelta(hours=6)
        p.last_status = "failed" if code == "upneda" else "success"
        p.last_count = 0 if code in ("jreda", "upneda") else rng.randint(3, 40)
        if code == "gem":
            p.config = {"note": "requires Indian IP"}
    db.flush()


def make_misc(db: Session, users: list[User], tracked: list[BidTracking]) -> None:
    admin, manager, analyst = users
    open_ids = list(db.scalars(select(Tender.id).where(Tender.is_demo.is_(True), Tender.status == "open", Tender.relevance_score >= 60).limit(40)))
    for u in users:
        for tid in rng.sample(open_ids, min(6, len(open_ids))):
            db.add(TenderFavourite(org_id=ORG, user_id=u.id, tender_id=tid, is_demo=True))
    db.add(SavedView(org_id=ORG, user_id=analyst.id, name="UPS closing this week", page="tenders",
                     filters={"q": "UPS", "status": ["open"], "deadline_preset": "7d"}, columns=[], is_default=False, is_demo=True))
    db.add(SavedView(org_id=ORG, user_id=analyst.id, name="High relevance, MSME exempt", page="tenders",
                     filters={"relevance_min": 60, "msme_exempt": True, "status": ["open"]}, columns=[], is_default=False, is_demo=True))
    db.add(SavedView(org_id=ORG, user_id=manager.id, name="Solar > ₹50 L", page="tenders",
                     filters={"q": "solar", "min_value": 5_000_000}, columns=[], is_default=False, is_demo=True))
    for tr in tracked[:8]:
        db.add(TenderNote(org_id=ORG, tender_id=tr.tender_id, user_id=manager.id, body=rng.choice([
            "@Karan please check the OEM authorisation format in ATC.", "Spoke to the buyer — they are open to modular UPS.",
            "Last year L1 was 8% below estimate for the same item.", "EMD exemption: attach Udyam certificate."]), mentions=[str(analyst.id)], is_demo=True))
        db.add(AuditLog(org_id=ORG, user_id=manager.id, action="tracking.create", entity="tender", entity_id=str(tr.tender_id),
                        details={"stage": "identified"}, is_demo=True, created_at=NOW - timedelta(days=rng.randint(2, 20))))
        if tr.stage != "identified":
            db.add(AuditLog(org_id=ORG, user_id=analyst.id, action="tracking.stage", entity="tender", entity_id=str(tr.tender_id),
                            details={"from": "identified", "stage": tr.stage}, is_demo=True, created_at=NOW - timedelta(days=rng.randint(0, 2))))
    for u in users:
        db.add(AuditLog(org_id=ORG, user_id=u.id, action="auth.login", entity="user", entity_id=str(u.id), details={}, ip="127.0.0.1",
                        is_demo=True, created_at=NOW - timedelta(hours=rng.randint(1, 72))))
    settings_store.update(db, ORG, "company", {
        "company_name": "Enertech UPS Pvt Ltd (DEMO profile)",
        "turnover_per_year": [{"year": "2023-24", "amount": 380_000_000}, {"year": "2024-25", "amount": 452_000_000}, {"year": "2025-26", "amount": 515_000_000}],
        "years_in_business": 18, "msme_registered": True,
        "certifications": ["ISO 9001:2015", "ISO 14001", "BIS (IS 16242)", "MNRE empanelment"],
        "oem_authorisations": ["Own OEM — UPS & inverters", "LiFePO4 cells (authorised)"],
        "product_categories": ["UPS", "Batteries", "Lithium / BESS", "Solar inverters", "Solar systems"],
        "past_project_values": [12_500_000, 38_000_000, 6_400_000],
    }, is_demo=True)
    db.flush()


def write_sample_aoc(comps: list[Bidder], us: Bidder) -> Path | None:
    names = [comps[0].name, us.name, comps[4].name, "M/s " + comps[9].name.upper(), comps[13].name]
    prices = ["₹ 18,42,500.00", "Rs. 18,97,000", "19,25,300", "₹ 20.1 Lakh", "21,04,000/-"]
    rows = "\n".join(
        f"<tr><td>{i + 1}</td><td>{n}</td><td>{'Qualified' if i < 4 else 'Not Qualified'}</td><td>{p}</td><td>L{i + 1}</td></tr>"
        for i, (n, p) in enumerate(zip(names, prices, strict=True))
    )
    html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Award of Contract — Tender Status (DEMO SAMPLE)</title></head>
<body>
<h2>Tender Status — Financial Bid Opening Summary (DEMO SAMPLE)</h2>
<p>Tender ID: 2026_DEMO_123456_1 · Organisation: Demo Department</p>
<table border="1" cellpadding="4">
<tr><th>S.No</th><th>Bidder Name</th><th>Technical Status</th><th>Quoted Amount (INR)</th><th>Rank</th></tr>
{rows}
</table>
<p>This sample page is DEMO data for the TenderPulse results-queue upload flow.</p>
</body></html>
"""
    # Served by the web app at /samples/aoc-sample.html. Skipped inside the API container (no web folder there).
    web_public = REPO_ROOT / "apps" / "web" / "public"
    if not web_public.is_dir():
        return None
    target = web_public / "samples" / "aoc-sample.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(html, encoding="utf-8")
    return target


def run() -> dict[str, Any]:
    with SessionLocal() as db:
        wipe(db, reset_portals=False)
        portals = load_portals(db)
        users = make_users(db)
        buyers = make_buyers(db)
        comps, us = make_bidders(db)
        tenders = make_tenders(db, portals, buyers)
        make_documents_and_extracted(db, tenders, users)
        make_corrigenda(db, tenders)
        closed_no_results = make_results(db, tenders, comps, us)
        make_queue(db, closed_no_results, users)
        make_duplicates(db, tenders, portals)
        tracked = make_tracking(db, tenders, users, us)
        profiles = make_profiles(db, users)
        make_alert_log(db, profiles, tenders)
        make_notifications(db, users, tracked, tenders)
        make_crawl_runs(db, portals)
        make_misc(db, users, tracked)
        sample = write_sample_aoc(comps, us)
        db.commit()
    return {"sample_aoc": str(sample) if sample else None}


def main() -> None:
    from sqlalchemy import func

    out = run()
    with SessionLocal() as db:
        def c(model: Any) -> int:
            return db.scalar(select(func.count()).select_from(model).where(model.is_demo.is_(True))) or 0

        print("DEMO data loaded (is_demo = true):")
        for name, model in [("users", User), ("buyers", Organisation), ("competitors", Bidder), ("tenders", Tender),
                            ("documents", TenderDocument), ("corrigenda", Corrigendum), ("extracted", ExtractedFields),
                            ("bid results (rows)", BidResult), ("tracked", BidTracking), ("alert profiles", KeywordProfile),
                            ("alert log", AlertLog), ("results queue", ResultsQueueItem), ("notifications", Notification), ("crawl runs", CrawlRun)]:
            print(f"  {name:<20} {c(model)}")
        awarded = db.scalar(select(func.count(func.distinct(BidResult.tender_id))).where(BidResult.is_demo.is_(True)))
        print(f"  {'tenders with results':<20} {awarded}")
        print(f"Sample AOC page: {out['sample_aoc']}")
        print(f"Logins: admin@enertech.demo / manager@enertech.demo / analyst@enertech.demo  (password: {D.DEMO_PASSWORD})")


if __name__ == "__main__":
    main()
