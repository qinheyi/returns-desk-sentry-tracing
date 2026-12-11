"""Mock e-commerce back office for the Returns Desk agent (deterministic test data)."""
import json, os, random, threading, time

TODAY = "2026-12-11"

POLICY = {
 "general": "Returns are accepted within 30 days of delivery for unused items in original packaging. Refunds go to the original payment method within 5-7 business days after the return is received. Shipping fees are non-refundable unless the item was defective or the wrong item was sent.",
 "electronics": "Electronics (headphones, speakers, chargers, smart devices): 30-day return window from delivery. Items must include all accessories. Opened electronics are refunded minus a 15% restocking fee unless defective. Defective items: free return label, full refund or replacement, no restocking fee. Batteries and cables are final sale once opened. Warranty claims after 30 days go to the manufacturer warranty (12 months).",
 "apparel": "Apparel and shoes: 45-day return window from delivery. Items must be unworn with tags attached. Final-sale items (marked clearance) cannot be returned. Exchanges for a different size are free of charge and ship within 2 business days.",
 "home": "Home goods (kettles, lamps, bedding, kitchenware): 30-day return window from delivery. Bulky items over 10 kg need a pre-arranged pickup. Opened bedding and mattress protectors are final sale for hygiene reasons. Breakage in transit: send a photo within 7 days for a full refund without return.",
 "beauty": "Beauty and personal care: 14-day return window, unopened and sealed only. Opened items are final sale unless the customer reports an allergic reaction with a photo, in which case a full refund is issued.",
 "gift_cards": "Gift cards and digital downloads are non-refundable.",
 "escalation": "Refunds above 200 USD, suspected fraud, or repeated refund requests on the same customer within 30 days must be escalated to a human agent. The agent must not promise a refund outcome in these cases.",
 "refund_rules": "Agents may issue refunds up to 200 USD per order. Reason must be one of: defective, wrong_item, not_as_described, changed_mind, late_delivery. A refund can only be issued once per order line.",
}
# padding the way real policy portals do: legal text, regional notes, FAQs
POLICY["regional_notes"] = " ".join(
 f"Region {r}: customs duties are {d}; return shipping is {s}; local consumer law adds {l}."
 for r,d,s,l in [("US","non-refundable","prepaid label","no extra rights"),("CA","non-refundable","customer paid","14-day cooling off"),
                 ("EU","refunded when the order is cancelled","prepaid label","14-day withdrawal right"),("UK","refunded when the order is cancelled","prepaid label","14-day cancellation right"),
                 ("AU","non-refundable","customer paid","consumer guarantees"),("JP","non-refundable","customer paid","none")])
POLICY["faq"] = " ".join(
 f"Q: {q} A: {a}" for q,a in [
  ("Can I return an item without the box?","Items must be in original packaging; missing packaging may reduce the refund by up to 20%."),
  ("Can I return a gift?","Yes, store credit is issued to the gift recipient unless the buyer requests a refund within 30 days."),
  ("What if my return is lost in transit?","Keep your tracking receipt; refunds are issued once the carrier confirms loss."),
  ("Can I exchange instead of refund?","Exchanges are available for apparel and shoes; other categories refund only."),
  ("Do you price-match after purchase?","Price adjustments are available within 7 days of delivery for items sold by us."),
  ("How long do refunds take?","5-7 business days after the warehouse scans the return; bank processing may add 2-3 days."),
  ("Can I return sale items?","Sale items follow the standard window; clearance items are final sale."),
  ("What is a restocking fee?","A fee covering inspection and repackaging of opened electronics.")])

ORDERS = {
 "ORD-1042": dict(customer="Mia Chen", email="mia.chen@example.com", status="delivered", placed="2026-11-18", delivered="2026-11-24", carrier="NorthStar", tracking="NS884213907", total=79.00,
    lines=[dict(sku="HP-300-BLK", name="Aurora ANC Headphones (black)", category="electronics", qty=1, price=79.00)], notes="VIP tier 2"),
 "ORD-1043": dict(customer="Liam Walker", email="liam.w@example.com", status="in_transit", placed="2026-12-06", delivered=None, carrier="SwiftPost", tracking="SP550019284", total=34.50,
    lines=[dict(sku="KT-BLU-1", name="Blue Enamel Kettle 1.2L", category="home", qty=1, price=34.50)], notes=""),
 "ORD-1044": dict(customer="Sofia Rossi", email="sofia.r@example.com", status="delivered", placed="2026-10-20", delivered="2026-10-27", carrier="NorthStar", tracking="NS771204455", total=120.00,
    lines=[dict(sku="SH-RUN-42", name="Trail Runner Shoes size 42", category="apparel", qty=1, price=120.00)], notes=""),
 "ORD-1045": dict(customer="Noah Kim", email="noah.k@example.com", status="delivered", placed="2026-12-01", delivered="2026-12-05", carrier="NorthStar", tracking="NS990113220", total=268.00,
    lines=[dict(sku="SP-MINI-2", name="Pulse Smart Speaker", category="electronics", qty=2, price=134.00)], notes="Second refund request this month"),
 "ORD-1046": dict(customer="Ava Patel", email="ava.p@example.com", status="delivered", placed="2026-11-29", delivered="2026-12-03", carrier="SwiftPost", tracking="SP550019301", total=42.00,
    lines=[dict(sku="BD-SET-Q", name="Cotton Bedding Set (queen)", category="home", qty=1, price=42.00)], notes="Customer reports one seam torn"),
 "ORD-1047": dict(customer="Ethan Brown", email="ethan.b@example.com", status="processing", placed="2026-12-10", delivered=None, carrier=None, tracking=None, total=59.00,
    lines=[dict(sku="CH-65W-WHT", name="65W GaN Charger (white)", category="electronics", qty=1, price=59.00)], notes=""),
 "ORD-1048": dict(customer="Zoe Martin", email="zoe.m@example.com", status="delivered", placed="2026-12-02", delivered="2026-12-07", carrier="NorthStar", tracking="NS660455812", total=27.00,
    lines=[dict(sku="SK-SER-30", name="Vitamin C Serum 30ml", category="beauty", qty=1, price=27.00)], notes=""),
 "ORD-1049": dict(customer="Lucas Meyer", email="lucas.m@example.com", status="in_transit", placed="2026-12-04", delivered=None, carrier="NorthStar", tracking="NS660455999", total=88.00,
    lines=[dict(sku="LP-DSK-1", name="Oak Desk Lamp", category="home", qty=1, price=44.00), dict(sku="HP-300-BLK", name="Aurora ANC Headphones (black)", category="electronics", qty=1, price=44.00)], notes=""),
}
# pad each order with the bulky back-office fields real order APIs return
for oid,o in ORDERS.items():
    o["order_id"]=oid
    o["billing_address"]=dict(line1="12 Harbor Street",city="Seattle",state="WA",zip="98101",country="US")
    o["shipping_address"]=dict(line1="12 Harbor Street",city="Seattle",state="WA",zip="98101",country="US")
    o["payment"]=dict(method="visa",last4="4242",auth_code="A"+oid[-4:]+"X",risk_score=0.04,avs="Y",cvv="M")
    o["events"]=[dict(ts=f"2026-11-{d:02d}T{h:02d}:15:00Z",code=c,detail=f"Warehouse scan {c} at facility FC-{h}",facility=f"FC-{h}",operator=f"op{d*h}") for d,h,c in
                 [(18,9,"ORDER_PLACED"),(18,10,"PAYMENT_CAPTURED"),(19,8,"PICK_STARTED"),(19,11,"PICK_DONE"),(19,13,"PACKED"),(20,9,"LABEL_CREATED"),(20,16,"HANDED_TO_CARRIER"),(21,7,"IN_TRANSIT"),(22,12,"ARRIVED_HUB"),(23,6,"OUT_FOR_DELIVERY")]]
    o["internal"]=dict(warehouse="FC-SEA-2",pick_list=f"PL-{oid[-4:]}",fraud_checks=["avs","cvv","velocity","geo"],tags=["web","promo_none"],cs_history=[])

INVENTORY = {"HP-300-BLK":dict(name="Aurora ANC Headphones (black)",stock=14,restock="n/a"),
             "KT-BLU-1":dict(name="Blue Enamel Kettle 1.2L",stock=0,restock="2026-12-20"),
             "SH-RUN-42":dict(name="Trail Runner Shoes size 42",stock=3,restock="n/a"),
             "SH-RUN-43":dict(name="Trail Runner Shoes size 43",stock=9,restock="n/a"),
             "SP-MINI-2":dict(name="Pulse Smart Speaker",stock=0,restock="2027-01-05"),
             "BD-SET-Q":dict(name="Cotton Bedding Set (queen)",stock=22,restock="n/a"),
             "CH-65W-WHT":dict(name="65W GaN Charger (white)",stock=40,restock="n/a"),
             "SK-SER-30":dict(name="Vitamin C Serum 30ml",stock=17,restock="n/a")}

# Carrier tracking: a *simulated* carrier API with injected latency / faults, to make the demo reproducible.
LAST_SCAN = {"SP550019284":"2026-12-09 hub scan, Portland OR (last known)","SP550019301":"2026-12-03 delivered, front porch"}
def carrier_api(tracking, timeout):
    if tracking.startswith("SP"):            # SwiftPost: slow and flaky upstream
        time.sleep(min(6.0, timeout))
        if tracking == "SP550019284":
            raise TimeoutError("SwiftPost API 503: upstream timeout")
        return dict(status="delivered", last_event="2026-12-03 delivered, front porch")
    time.sleep(min(1.6, timeout))            # NorthStar: healthy but not instant
    return dict(status="in_transit" if tracking.endswith("999") else "delivered",
                last_event="2026-12-09 arrived at destination hub" if tracking.endswith("999") else "delivered")

_REFUNDS = os.path.join(os.path.dirname(__file__), "refunds.jsonl")
_lock = threading.Lock()
def write_refund(rec):
    with _lock, open(_REFUNDS,"a") as f: f.write(json.dumps(rec)+"\n")
