#PROJECT --- SUBFLOW-BILLING-ENGINE
from datetime import date, timedelta
import csv
import io
import json
import os
import threading
import webbrowser

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse


class PaymentMethod:
    def __init__(self , method_id , method_type , masked_details , expiry_date=None , is_default=False):
        self.method_id = method_id
        self.method_type = method_type
        self.masked_details = masked_details
        self.expiry_date = expiry_date
        self.is_default = is_default

    def is_expired(self):
        if self.expiry_date is None:
            return False
        return date.today() > self.expiry_date

    def mask_details(self):
        m_type = self.method_type.upper()
        if m_type == "CARD":
            return f"****{self.masked_details[-4:]}"

        elif m_type == "UPI":
            if "@" in self.masked_details:
                user, bank = self.masked_details.split("@" , 1)
                return f"{user[:2]}***@{bank}"
            return "Invailed UPI ID"

        else:
            return "Invailed payment method type"

class Plan:
    def __init__(self , plan_id, name , price, billing_cycle_days, features=None , is_active=True):
        self.plan_id = plan_id
        self.name = name
        self.price = price
        self.billing_cycle_days = billing_cycle_days
        self.features = features
        self.is_active = is_active
        if features is None:
            self.features = []
        else:
            self.features = features
        self.is_active = is_active


    def get_daily_cost(self):
        daily = self.price / self.billing_cycle_days
        return round(daily, 2)

    def deactivate(self):
        self.is_active = False

    def activate(self):
        self.is_active = True

    def __str__(self):
        return f"Name:{self.name} |Price:{self.price} |Bill-Days: {self.billing_cycle_days} |Active: {self.is_active}"

class Customer:
    def __init__(self, customer_id, name , email):
        self.customer_id = customer_id
        self.name = name
        self.email = email
        self.payment_methods = []

    def add_payment_method(self, method):
        if method.is_default == True:
            for pm in self.payment_methods:
                pm.is_default = False
        self.payment_methods.append(method)

    def get_default_payment_method(self):
        for m in self.payment_methods:
            if m.is_default == True:
                return m
            
        return None

    def remove_payment_method(self, method_id):
        for pm in self.payment_methods:
            if pm.method_id == method_id:
                self.payment_methods.remove(pm)
                return True
        return False

    def __str__(self):
        return f"Customer ID: {self.customer_id} | Name: {self.name} | Email: {self.email} | Method: {len(self.payment_methods)}"

class Invoice:
    def __init__(self, invoice_id , subscription_id , customer_id , amount , billing_date , tax_rate=0.18):
        self.invoice_id = invoice_id
        self.subscription_id = subscription_id
        self.customer_id = customer_id
        self.amount = amount
        self.billing_date = billing_date
        self.tax_amount = round(amount * tax_rate, 2)
        self.total_amount = round(amount + self.tax_amount , 2)
        self.status = "PENDING"
        self.failure_reason = None
        self.paid_date = None

    def mark_paid(self, paid_date=None):
        self.status = "PAID"
        self.failure_reason = None
        if paid_date is None:
            self.paid_date = date.today()
        else:
            self.paid_date = paid_date

    def mark_failed(self, reason):
        self.status = "FAILED"
        self.failure_reason = reason

    def __str__(self):
        return f"Invoice ID: {self.invoice_id} | Customer ID: {self.customer_id} | Total amount: {self.total_amount} | Billing Date: {self.billing_date} | Status: {self.status}"

class Subscription:
    def __init__(self, sub_id , customer , plan , start_date=None):
        self.sub_id = sub_id
        self.customer = customer
        self.plan = plan
        self.start_date = start_date
        if self.start_date is None:
            self.start_date = date.today()
        
        self.next_billing_date = self.start_date + timedelta(days=self.plan.billing_cycle_days)
        self.status = "ACTIVE"
        self.auto_renew = True
        self.failed_attempts = 0

    def is_due_for_billing(self , current_date):
        if self.status in ["ACTIVE" , "PAST_DUE"] and  self.auto_renew  == True and current_date>=self.next_billing_date:
            return True
        else:
            return False

    def renew(self , current_date):
        self.next_billing_date = current_date + timedelta(days=self.plan.billing_cycle_days)
        self.status = "ACTIVE"
        self.failed_attempts = 0

    def change_plan(self, new_plan):
        if self.status == "CANCELLED":
            return False
        else:
            self.plan = new_plan
            return True

    def pause(self):
        if self.status == "ACTIVE":
            self.status = "PAUSED"
        
    def resume(self):
        if self.status == "PAUSED":
            self.status = "ACTIVE"

    def cancel(self):
        self.status = "CANCELLED"
        self.auto_renew = False

    def __str__(self):
        return f"Sub ID: {self.sub_id} | Customer Name: {self.customer.name} | Plan Name: {self.plan.name} | Status: {self.status} | Bill date {self.next_billing_date}"

class BillingEngine:
    def __init__(self, max_retries=3):
        self.plans = {}
        self.customers = {}
        self.subscriptions = {}
        self.invoices = []
        self.max_retries = max_retries
        self.invoice_counter = 1

    def add_plan(self, plan):
        self.plans[plan.plan_id] = plan

    def register_customer(self, customer):
        self.customers[customer.customer_id] = customer

    def create_subscription(self, sub_id, customer_id, plan_id, start_date=None):
        if customer_id not in self.customers or plan_id not in self.plans:
            print("Invalid customer or plan")
            return None

        customer = self.customers[customer_id]
        plan = self.plans[plan_id]

        if not plan.is_active:
            print("Plan is inactive")
            return None

        sub = Subscription(sub_id, customer, plan, start_date)
        self.subscriptions[sub_id] = sub
        return sub

    def run_billing_cycle(self, current_date=None):
        if current_date is None:
            current_date = date.today()

        for sub in self.subscriptions.values():
            if sub.is_due_for_billing(current_date):
                inv_id = f"INV-{self.invoice_counter}"
                self.invoice_counter += 1

                invoice = Invoice(
                    inv_id,
                    sub.sub_id,
                    sub.customer.customer_id,
                    sub.plan.price,
                    current_date
                )

                pm = sub.customer.get_default_payment_method()
                if pm is not None and not pm.is_expired():
                    invoice.mark_paid(current_date)
                    sub.renew(current_date)
                else:
                    invoice.mark_failed("No valid payment method / Expired")
                    sub.failed_attempts += 1
                    if sub.failed_attempts >= self.max_retries:
                        sub.status = "CANCELLED"
                        sub.auto_renew = False
                    else:
                        sub.status = "PAST_DUE"

                self.invoices.append(invoice)

    def get_total_revenue(self):
        total = 0
        for inv in self.invoices:
            if inv.status == "PAID":
                total += inv.total_amount
        return round(total, 2)


DATA_FILE = "subflow_data.json"
LOCK = threading.Lock()
ENGINE = BillingEngine(max_retries=3)
LOGS = []


def add_log(msg, kind="info"):
    LOGS.append({"time": str(date.today()), "msg": msg, "kind": kind})
    if len(LOGS) > 40:
        LOGS.pop(0)


def load_demo():
    global ENGINE
    ENGINE = BillingEngine(max_retries=3)
    p1 = Plan("P01", "Starter Monthly", 199, 30, ["HD Streaming", "1 Screen", "Mobile App"])
    p2 = Plan("P02", "Pro Monthly", 499, 30, ["4K Ultra HD", "4 Screens", "Offline Mode"])
    p3 = Plan("P03", "Enterprise Annual", 4999, 365, ["4K HDR", "Unlimited", "Priority API"])
    for p in (p1, p2, p3):
        ENGINE.add_plan(p)

    c1 = Customer("C01", "Aarav Sharma", "aarav@techmail.in")
    c1.add_payment_method(PaymentMethod("M01", "CARD", "4111222233339876", date(2028, 12, 31), True))
    c1.add_payment_method(PaymentMethod("M02", "UPI", "aarav@okaxis", None, False))

    c2 = Customer("C02", "Priya Verma", "priya@design.in")
    c2.add_payment_method(PaymentMethod("M03", "CARD", "5500111122224321", date(2023, 5, 1), True))

    c3 = Customer("C03", "Rohan Gupta", "rohan@startup.io")
    c3.add_payment_method(PaymentMethod("M04", "UPI", "rohan@okicici", None, True))

    for c in (c1, c2, c3):
        ENGINE.register_customer(c)

    past = date.today() - timedelta(days=30)
    ENGINE.create_subscription("S01", "C01", "P02", past)
    ENGINE.create_subscription("S02", "C02", "P01", past)
    ENGINE.create_subscription("S03", "C03", "P03", past)
    LOGS.clear()
    add_log("SubFlow Pro Engine initialized with demo cohorts.", "info")


def save_state():
    data = {
        "invoice_counter": ENGINE.invoice_counter,
        "max_retries": ENGINE.max_retries,
        "plans": [
            {"plan_id": p.plan_id, "name": p.name, "price": p.price, "billing_cycle_days": p.billing_cycle_days, "features": p.features, "is_active": p.is_active}
            for p in ENGINE.plans.values()
        ],
        "customers": [
            {
                "customer_id": c.customer_id, "name": c.name, "email": c.email,
                "payment_methods": [
                    {"method_id": pm.method_id, "method_type": pm.method_type, "masked_details": pm.masked_details, "expiry_date": pm.expiry_date.isoformat() if pm.expiry_date else None, "is_default": pm.is_default}
                    for pm in c.payment_methods
                ],
            }
            for c in ENGINE.customers.values()
        ],
        "subscriptions": [
            {
                "sub_id": s.sub_id, "customer_id": s.customer.customer_id, "plan_id": s.plan.plan_id,
                "start_date": s.start_date.isoformat(), "next_billing_date": s.next_billing_date.isoformat(),
                "status": s.status, "auto_renew": s.auto_renew, "failed_attempts": s.failed_attempts,
            }
            for s in ENGINE.subscriptions.values()
        ],
        "invoices": [
            {
                "invoice_id": i.invoice_id, "subscription_id": i.subscription_id, "customer_id": i.customer_id,
                "amount": i.amount, "billing_date": i.billing_date.isoformat(), "status": i.status,
                "failure_reason": i.failure_reason, "paid_date": i.paid_date.isoformat() if i.paid_date else None,
            }
            for i in ENGINE.invoices
        ],
    }
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def load_state():
    global ENGINE
    if not os.path.exists(DATA_FILE):
        return False
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        ENGINE = BillingEngine(max_retries=data.get("max_retries", 3))
        ENGINE.invoice_counter = data.get("invoice_counter", 1)
        for p in data.get("plans", []):
            ENGINE.add_plan(Plan(p["plan_id"], p["name"], p["price"], p["billing_cycle_days"], p.get("features", []), p.get("is_active", True)))
        for c in data.get("customers", []):
            cust = Customer(c["customer_id"], c["name"], c["email"])
            for pm in c.get("payment_methods", []):
                exp = date.fromisoformat(pm["expiry_date"]) if pm["expiry_date"] else None
                cust.add_payment_method(PaymentMethod(pm["method_id"], pm["method_type"], pm["masked_details"], exp, pm["is_default"]))
            ENGINE.register_customer(cust)
        for s in data.get("subscriptions", []):
            sub = ENGINE.create_subscription(s["sub_id"], s["customer_id"], s["plan_id"], date.fromisoformat(s["start_date"]))
            if sub:
                sub.next_billing_date = date.fromisoformat(s["next_billing_date"])
                sub.status = s["status"]
                sub.auto_renew = s["auto_renew"]
                sub.failed_attempts = s["failed_attempts"]
        for i in data.get("invoices", []):
            inv = Invoice(i["invoice_id"], i["subscription_id"], i["customer_id"], i["amount"], date.fromisoformat(i["billing_date"]))
            inv.status = i["status"]
            inv.failure_reason = i["failure_reason"]
            inv.paid_date = date.fromisoformat(i["paid_date"]) if i["paid_date"] else None
            ENGINE.invoices.append(inv)
        add_log("Loaded saved state from subflow_data.json.", "info")
        return True
    except Exception:
        return False


def get_snapshot():
    total_rev = ENGINE.get_total_revenue()
    mrr = round(sum((s.plan.price / s.plan.billing_cycle_days) * 30 for s in ENGINE.subscriptions.values() if s.status == "ACTIVE"), 2)
    active_subs = sum(1 for s in ENGINE.subscriptions.values() if s.status == "ACTIVE")
    total_inv = len(ENGINE.invoices)
    paid_inv = sum(1 for i in ENGINE.invoices if i.status == "PAID")
    rate = round((paid_inv / total_inv) * 100) if total_inv else 100

    rev_by_plan = {p.name: 0.0 for p in ENGINE.plans.values()}
    for inv in ENGINE.invoices:
        if inv.status == "PAID":
            sub = ENGINE.subscriptions.get(inv.subscription_id)
            if sub:
                rev_by_plan[sub.plan.name] = round(rev_by_plan.get(sub.plan.name, 0.0) + inv.total_amount, 2)

    return {
        "kpis": {
            "total_revenue": total_rev,
            "mrr": mrr,
            "active_subs": active_subs,
            "total_subs": len(ENGINE.subscriptions),
            "customers": len(ENGINE.customers),
            "success_rate": rate,
            "paid_invoices": paid_inv,
            "failed_invoices": total_inv - paid_inv,
        },
        "rev_by_plan": rev_by_plan,
        "plans": [
            {"plan_id": p.plan_id, "name": p.name, "price": p.price, "days": p.billing_cycle_days, "daily_cost": p.get_daily_cost(), "features": p.features, "is_active": p.is_active}
            for p in ENGINE.plans.values()
        ],
        "customers": [
            {
                "customer_id": c.customer_id, "name": c.name, "email": c.email,
                "methods": [
                    {"method_id": pm.method_id, "type": pm.method_type, "masked": pm.mask_details(), "expired": pm.is_expired(), "is_default": pm.is_default}
                    for pm in c.payment_methods
                ],
            }
            for c in ENGINE.customers.values()
        ],
        "subscriptions": [
            {
                "sub_id": s.sub_id, "customer_id": s.customer.customer_id, "customer_name": s.customer.name,
                "plan_id": s.plan.plan_id, "plan_name": s.plan.name, "price": s.plan.price,
                "status": s.status, "next_billing_date": str(s.next_billing_date),
                "failed_attempts": s.failed_attempts, "max_retries": ENGINE.max_retries,
            }
            for s in ENGINE.subscriptions.values()
        ],
        "invoices": [
            {
                "invoice_id": i.invoice_id, "subscription_id": i.subscription_id, "customer_id": i.customer_id,
                "customer_name": ENGINE.customers[i.customer_id].name if i.customer_id in ENGINE.customers else i.customer_id,
                "amount": i.amount, "tax_amount": i.tax_amount, "total_amount": i.total_amount,
                "billing_date": str(i.billing_date), "status": i.status, "failure_reason": i.failure_reason or "-",
            }
            for i in reversed(ENGINE.invoices)
        ],
        "logs": list(reversed(LOGS)),
        "today": str(date.today()),
    }


HTML_UI = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>SubFlow Pro • Billing & Revenue OS</title>
<style>
  :root {
    --bg: #060913; --surface: #0d1424; --card: #111a2e; --border: rgba(148,163,184,0.14);
    --text: #f8fafc; --muted: #94a3b8; --cyan: #22d3ee; --indigo: #6366f1;
    --emerald: #10b981; --amber: #f59e0b; --rose: #f43f5e; --violet: #a855f7;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Segoe UI', system-ui, -apple-system, sans-serif; }
  body { background: radial-gradient(circle at top right, #17153b 0%, var(--bg) 45%); color: var(--text); display: flex; min-height: 100vh; }
  .sidebar { width: 250px; background: rgba(10, 15, 30, 0.92); border-right: 1px solid var(--border); padding: 24px 16px; display: flex; flex-direction: column; position: fixed; height: 100vh; }
  .brand { padding: 0 10px 22px; border-bottom: 1px solid var(--border); margin-bottom: 18px; }
  .brand h1 { font-size: 20px; font-weight: 800; background: linear-gradient(90deg, var(--cyan), var(--indigo)); -webkit-background-clip: text; -webkit-text-fill-color: transparent; letter-spacing: 0.5px; }
  .brand p { font-size: 11px; color: var(--muted); margin-top: 3px; }
  .nav-btn { width: 100%; text-align: left; padding: 12px 14px; margin-bottom: 6px; border: none; border-radius: 10px; background: transparent; color: var(--muted); font-size: 14px; font-weight: 600; cursor: pointer; transition: all 0.2s; display: flex; align-items: center; gap: 10px; }
  .nav-btn:hover { background: rgba(99,102,241,0.12); color: var(--text); }
  .nav-btn.active { background: linear-gradient(90deg, rgba(99,102,241,0.28), rgba(34,211,238,0.14)); color: #fff; border: 1px solid rgba(99,102,241,0.45); box-shadow: 0 0 18px rgba(99,102,241,0.2); }
  .sidebar-foot { margin-top: auto; padding-top: 14px; border-top: 1px solid var(--border); }
  .main { margin-left: 250px; flex: 1; padding: 28px 34px; max-width: 1400px; }
  .page { display: none; animation: fadeIn 0.25s ease; }
  .page.active { display: block; }
  @keyframes fadeIn { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: translateY(0); } }
  .hdr { display: flex; justify-content: space-between; align-items: center; margin-bottom: 22px; }
  .hdr h2 { font-size: 24px; font-weight: 700; }
  .hdr p { color: var(--muted); font-size: 13px; margin-top: 3px; }
  .kpi-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin-bottom: 20px; }
  .kpi { background: linear-gradient(145deg, rgba(17,26,46,0.95), rgba(13,20,36,0.9)); border: 1px solid var(--border); border-radius: 14px; padding: 18px 20px; position: relative; overflow: hidden; }
  .kpi::before { content: ""; position: absolute; top: 0; left: 0; right: 0; height: 3px; background: var(--accent, var(--cyan)); }
  .kpi .lbl { font-size: 12px; color: var(--muted); font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; }
  .kpi .val { font-size: 28px; font-weight: 800; margin: 8px 0 4px; color: var(--text); }
  .kpi .sub { font-size: 12px; color: var(--accent, var(--cyan)); }
  .card { background: var(--card); border: 1px solid var(--border); border-radius: 14px; padding: 20px; margin-bottom: 18px; box-shadow: 0 10px 30px rgba(0,0,0,0.25); }
  .card-title { font-size: 15px; font-weight: 700; margin-bottom: 14px; color: #e2e8f0; display: flex; justify-content: space-between; align-items: center; }
  .grid-2 { display: grid; grid-template-columns: 1.15fr 0.85fr; gap: 18px; }
  .form-row { display: flex; flex-wrap: wrap; gap: 10px; align-items: end; }
  .field { display: flex; flex-direction: column; gap: 5px; }
  .field label { font-size: 11px; color: var(--muted); font-weight: 600; }
  input, select { background: #0a1020; border: 1px solid var(--border); color: var(--text); padding: 9px 12px; border-radius: 8px; font-size: 13px; outline: none; }
  input:focus, select:focus { border-color: var(--cyan); box-shadow: 0 0 0 2px rgba(34,211,238,0.15); }
  .btn { padding: 9px 16px; border-radius: 8px; border: none; font-size: 13px; font-weight: 600; cursor: pointer; transition: 0.2s; color: white; display: inline-flex; align-items: center; gap: 6px; }
  .btn-primary { background: linear-gradient(135deg, var(--indigo), #4f46e5); }
  .btn-primary:hover { filter: brightness(1.12); transform: translateY(-1px); }
  .btn-cyan { background: linear-gradient(135deg, #0891b2, var(--cyan)); color: #04131c; }
  .btn-emerald { background: var(--emerald); }
  .btn-amber { background: var(--amber); color: #1a1002; }
  .btn-rose { background: var(--rose); }
  .btn-ghost { background: rgba(148,163,184,0.12); color: var(--text); border: 1px solid var(--border); }
  .btn-sm { padding: 5px 10px; font-size: 11px; border-radius: 6px; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th { text-align: left; padding: 11px 12px; color: var(--cyan); font-size: 11px; text-transform: uppercase; letter-spacing: 0.6px; border-bottom: 1px solid var(--border); background: rgba(15,23,42,0.6); }
  td { padding: 12px; border-bottom: 1px solid rgba(148,163,184,0.08); color: #e2e8f0; }
  tr:hover td { background: rgba(99,102,241,0.06); }
  .badge { padding: 4px 10px; border-radius: 999px; font-size: 11px; font-weight: 700; display: inline-block; }
  .b-green { background: rgba(16,185,129,0.16); color: #34d399; border: 1px solid rgba(16,185,129,0.3); }
  .b-red { background: rgba(244,63,94,0.16); color: #fda4af; border: 1px solid rgba(244,63,94,0.3); }
  .b-amber { background: rgba(245,158,11,0.16); color: #fcd34d; border: 1px solid rgba(245,158,11,0.3); }
  .b-blue { background: rgba(34,211,238,0.14); color: var(--cyan); border: 1px solid rgba(34,211,238,0.3); }
  .bar-row { margin-bottom: 14px; }
  .bar-top { display: flex; justify-content: space-between; font-size: 12px; margin-bottom: 5px; }
  .bar-track { height: 10px; background: #0a1020; border-radius: 999px; overflow: hidden; border: 1px solid var(--border); }
  .bar-fill { height: 100%; border-radius: 999px; background: linear-gradient(90deg, var(--indigo), var(--cyan)); transition: width 0.5s ease; }
  .log-item { padding: 8px 10px; border-left: 3px solid var(--cyan); background: rgba(15,23,42,0.55); border-radius: 0 8px 8px 0; margin-bottom: 8px; font-size: 12px; }
  .log-item.warn { border-left-color: var(--rose); }
  .log-item.ok { border-left-color: var(--emerald); }
  .toast { position: fixed; bottom: 24px; right: 24px; background: #1e293b; border: 1px solid var(--cyan); color: white; padding: 12px 18px; border-radius: 10px; font-size: 13px; font-weight: 600; box-shadow: 0 10px 30px rgba(0,0,0,0.5); display: none; z-index: 99; }
  .modal-bg { position: fixed; inset: 0; background: rgba(0,0,0,0.72); display: none; align-items: center; justify-content: center; z-index: 100; backdrop-filter: blur(4px); }
  .modal { background: var(--card); border: 1px solid var(--cyan); border-radius: 16px; width: 440px; padding: 24px; box-shadow: 0 20px 50px rgba(0,0,0,0.6); }
</style>
</head>
<body>
  <aside class="sidebar">
    <div class="brand">
      <h1>⚡ SUBFLOW PRO</h1>
      <p>Automated Revenue & Billing OS</p>
    </div>
    <button class="nav-btn active" onclick="showPage('dashboard', this)">📊 Executive Overview</button>
    <button class="nav-btn" onclick="showPage('plans', this)">💎 Pricing Plans</button>
    <button class="nav-btn" onclick="showPage('customers', this)">🔐 Customer Vault</button>
    <button class="nav-btn" onclick="showPage('subscriptions', this)">🔄 Subscriptions</button>
    <button class="nav-btn" onclick="showPage('invoices', this)">🧾 Tax & Invoices</button>
    <div class="sidebar-foot">
      <button class="btn btn-ghost" style="width:100%; justify-content:center;" onclick="resetDemo()">↺ Reset Demo Data</button>
      <p style="font-size:11px; color:var(--muted); text-align:center; margin-top:10px;">6-Class OOP Engine • Auto-Saved</p>
    </div>
  </aside>

  <main class="main">
    <section id="dashboard" class="page active">
      <div class="hdr">
        <div><h2>Executive Revenue Snapshot</h2><p>Real-time recurring billing analytics, MRR & retry automation</p></div>
        <div class="form-row">
          <input type="date" id="billDate">
          <button class="btn btn-ghost" onclick="fastForward()">+30 Days</button>
          <button class="btn btn-cyan" onclick="runBilling()">▶ Run Billing Cycle</button>
        </div>
      </div>
      <div class="kpi-grid">
        <div class="kpi" style="--accent:var(--cyan)"><div class="lbl">Collected Revenue</div><div class="val" id="kRev">₹0</div><div class="sub">Includes 18% GST</div></div>
        <div class="kpi" style="--accent:var(--emerald)"><div class="lbl">Active MRR</div><div class="val" id="kMrr">₹0</div><div class="sub" id="kSubs">0 Active Plans</div></div>
        <div class="kpi" style="--accent:var(--indigo)"><div class="lbl">Vault Customers</div><div class="val" id="kCust">0</div><div class="sub">Masked Card & UPI</div></div>
        <div class="kpi" style="--accent:var(--rose)"><div class="lbl">Payment Success</div><div class="val" id="kRate">100%</div><div class="sub" id="kInvCount">0 Invoices</div></div>
      </div>
      <div class="grid-2">
        <div class="card">
          <div class="card-title"><span>Revenue Breakdown by Plan</span><span class="badge b-blue">LIVE</span></div>
          <div id="planChart"></div>
        </div>
        <div class="card">
          <div class="card-title"><span>Billing Engine Activity Stream</span></div>
          <div id="logStream" style="max-height:260px; overflow-y:auto;"></div>
        </div>
      </div>
    </section>

    <section id="plans" class="page">
      <div class="hdr"><div><h2>Pricing & Plan Catalog</h2><p>Manage subscription tiers, features & daily unit economics</p></div></div>
      <div class="card">
        <div class="card-title">Create New Plan</div>
        <div class="form-row">
          <div class="field"><label>Plan ID</label><input id="pId" placeholder="P04" style="width:90px"></div>
          <div class="field"><label>Plan Name</label><input id="pName" placeholder="Gold Monthly" style="width:170px"></div>
          <div class="field"><label>Price (₹)</label><input id="pPrice" type="number" placeholder="799" style="width:100px"></div>
          <div class="field"><label>Days</label><input id="pDays" type="number" placeholder="30" style="width:80px"></div>
          <div class="field"><label>Features (comma separated)</label><input id="pFeat" placeholder="4K, 2 Screens" style="width:200px"></div>
          <button class="btn btn-primary" onclick="addPlan()">+ Add Plan</button>
        </div>
      </div>
      <div class="card"><table><thead><tr><th>ID</th><th>Name</th><th>Price</th><th>Cycle</th><th>Daily Cost</th><th>Features</th><th>Status</th><th>Action</th></tr></thead><tbody id="plansBody"></tbody></table></div>
    </section>

    <section id="customers" class="page">
      <div class="hdr"><div><h2>Customer Payment Vault</h2><p>Register users, attach masked Card/UPI & remove old methods</p></div></div>
      <div class="grid-2" style="grid-template-columns:1fr 1.3fr;">
        <div class="card">
          <div class="card-title">Register Customer</div>
          <div class="form-row">
            <div class="field"><label>ID</label><input id="cId" placeholder="C04" style="width:80px"></div>
            <div class="field"><label>Name</label><input id="cName" placeholder="Neha Singh" style="width:140px"></div>
            <div class="field"><label>Email</label><input id="cEmail" placeholder="neha@mail.in" style="width:160px"></div>
            <button class="btn btn-emerald" onclick="addCustomer()">+ Register</button>
          </div>
        </div>
        <div class="card">
          <div class="card-title">Attach Payment Method</div>
          <div class="form-row">
            <div class="field"><label>Cust ID</label><input id="pmCid" placeholder="C04" style="width:70px"></div>
            <div class="field"><label>Method ID</label><input id="pmId" placeholder="M05" style="width:70px"></div>
            <div class="field"><label>Type</label><select id="pmType"><option>CARD</option><option>UPI</option></select></div>
            <div class="field"><label>Card / UPI</label><input id="pmDet" placeholder="4111... or id@upi" style="width:140px"></div>
            <div class="field"><label>Expiry</label><input id="pmExp" type="date" style="width:130px"></div>
            <button class="btn btn-primary" onclick="addPM()">+ Save</button>
          </div>
        </div>
      </div>
      <div class="card">
        <div class="card-title"><span>Registered Customers</span><input id="custSearch" placeholder="🔍 Search name or ID..." oninput="render()" style="width:220px"></div>
        <table><thead><tr><th>ID</th><th>Customer</th><th>Email</th><th>Saved Payment Methods (Click × to remove)</th></tr></thead><tbody id="custBody"></tbody></table>
      </div>
    </section>

    <section id="subscriptions" class="page">
      <div class="hdr"><div><h2>Subscription Lifecycle</h2><p>Enroll plans, upgrade/downgrade tiers, pause/resume & retry tracking</p></div></div>
      <div class="card">
        <div class="card-title">Enroll New Subscription</div>
        <div class="form-row">
          <div class="field"><label>Sub ID</label><input id="sId" placeholder="S04" style="width:90px"></div>
          <div class="field"><label>Customer ID</label><input id="sCid" placeholder="C01" style="width:110px"></div>
          <div class="field"><label>Plan ID</label><input id="sPid" placeholder="P02" style="width:110px"></div>
          <button class="btn btn-emerald" onclick="createSub()">+ Enroll</button>
        </div>
      </div>
      <div class="card"><table><thead><tr><th>Sub ID</th><th>Customer</th><th>Current Plan</th><th>Status</th><th>Next Bill</th><th>Retries</th><th>Lifecycle Actions</th></tr></thead><tbody id="subsBody"></tbody></table></div>
    </section>

    <section id="invoices" class="page">
      <div class="hdr">
        <div><h2>Tax & Invoice Ledger</h2><p>18% GST automated invoicing, filtering & downloadable CSV reports</p></div>
        <div class="form-row">
          <select id="invFilter" onchange="render()"><option value="ALL">All Status</option><option value="PAID">PAID Only</option><option value="FAILED">FAILED Only</option></select>
          <a href="/api/export-csv" class="btn btn-cyan" style="text-decoration:none;">⬇ Export CSV</a>
        </div>
      </div>
      <div class="card"><table><thead><tr><th>Invoice</th><th>Customer</th><th>Base</th><th>GST 18%</th><th>Total</th><th>Date</th><th>Status</th><th>Reason</th><th>Receipt</th></tr></thead><tbody id="invBody"></tbody></table></div>
    </section>
  </main>

  <div class="modal-bg" id="receiptModal" onclick="if(event.target===this)this.style.display='none'">
    <div class="modal">
      <h3 style="color:var(--cyan); margin-bottom:14px;">⚡ SUBFLOW PRO • TAX INVOICE</h3>
      <div id="receiptBody" style="font-size:13px; line-height:1.9; color:#e2e8f0;"></div>
      <button class="btn btn-primary" style="margin-top:16px; width:100%; justify-content:center;" onclick="document.getElementById('receiptModal').style.display='none'">Close Receipt</button>
    </div>
  </div>
  <div class="toast" id="toast"></div>

<script>
let STATE = null;
function toast(msg) {
  const t = document.getElementById('toast');
  t.innerText = msg; t.style.display = 'block';
  setTimeout(() => t.style.display = 'none', 3000);
}
function showPage(id, btn) {
  document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.nav-btn').forEach(b => b.classList.remove('active'));
  document.getElementById(id).classList.add('active');
  btn.classList.add('active');
}
async function api(path, body=null) {
  const res = await fetch(path, body ? {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)} : {});
  const data = await res.json();
  if (!res.ok) { toast('⚠️ ' + (data.error || 'Action failed')); return null; }
  STATE = data; render(); return data;
}
function render() {
  if (!STATE) return;
  const k = STATE.kpis;
  if (!document.getElementById('billDate').value) document.getElementById('billDate').value = STATE.today;
  document.getElementById('kRev').innerText = '₹' + k.total_revenue;
  document.getElementById('kMrr').innerText = '₹' + k.mrr;
  document.getElementById('kSubs').innerText = `${k.active_subs} Active / ${k.total_subs} Total`;
  document.getElementById('kCust').innerText = k.customers;
  document.getElementById('kRate').innerText = k.success_rate + '%';
  document.getElementById('kInvCount').innerText = `${k.paid_invoices} Paid • ${k.failed_invoices} Failed`;

  const maxRev = Math.max(...Object.values(STATE.rev_by_plan), 100);
  document.getElementById('planChart').innerHTML = Object.entries(STATE.rev_by_plan).map(([name, val]) => `
    <div class="bar-row">
      <div class="bar-top"><span>${name}</span><strong style="color:var(--cyan)">₹${val}</strong></div>
      <div class="bar-track"><div class="bar-fill" style="width:${Math.round((val/maxRev)*100)}%"></div></div>
    </div>`).join('');

  document.getElementById('logStream').innerHTML = STATE.logs.map(l =>
    `<div class="log-item ${l.kind}"><b>[${l.time}]</b> ${l.msg}</div>`).join('');

  document.getElementById('plansBody').innerHTML = STATE.plans.map(p => `
    <tr>
      <td><b>${p.plan_id}</b></td><td>${p.name}</td><td>₹${p.price}</td><td>${p.days}d</td><td>₹${p.daily_cost}/day</td>
      <td>${(p.features||[]).map(f => `<span class="badge b-blue" style="margin:2px">${f}</span>`).join('')}</td>
      <td><span class="badge ${p.is_active?'b-green':'b-red'}">${p.is_active?'ACTIVE':'INACTIVE'}</span></td>
      <td><button class="btn btn-sm ${p.is_active?'btn-rose':'btn-emerald'}" onclick="api('/api/toggle-plan',{plan_id:'${p.plan_id}'})">${p.is_active?'Deactivate':'Activate'}</button></td>
    </tr>`).join('');

  const q = document.getElementById('custSearch').value.toLowerCase();
  document.getElementById('custBody').innerHTML = STATE.customers
    .filter(c => c.name.toLowerCase().includes(q) || c.customer_id.toLowerCase().includes(q))
    .map(c => `<tr>
      <td><b>${c.customer_id}</b></td><td>${c.name}</td><td style="color:var(--muted)">${c.email}</td>
      <td>${c.methods.map(m => `<span class="badge ${m.expired?'b-red':'b-green'}" style="margin:2px">
        ${m.is_default?'★ ':''}${m.type} ${m.masked} ${m.expired?'(Exp)':''}
        <span style="cursor:pointer;margin-left:6px" onclick="api('/api/remove-pm',{customer_id:'${c.customer_id}',method_id:'${m.method_id}'})">×</span>
      </span>`).join('') || '<span style="color:var(--muted)">None</span>'}</td>
    </tr>`).join('');

  const planOpts = STATE.plans.filter(p => p.is_active).map(p => `<option value="${p.plan_id}">${p.name} (₹${p.price})</option>`).join('');
  document.getElementById('subsBody').innerHTML = STATE.subscriptions.map(s => {
    const cls = s.status==='ACTIVE'?'b-green':(s.status==='CANCELLED'?'b-red':'b-amber');
    return `<tr>
      <td><b>${s.sub_id}</b></td><td>${s.customer_name}</td><td>${s.plan_name} (₹${s.price})</td>
      <td><span class="badge ${cls}">${s.status}</span></td><td>${s.next_billing_date}</td>
      <td>${s.failed_attempts} / ${s.max_retries}</td>
      <td style="display:flex;gap:5px;flex-wrap:wrap">
        <select onchange="if(this.value)api('/api/change-plan',{sub_id:'${s.sub_id}',plan_id:this.value})" style="padding:4px 6px;font-size:11px"><option value="">Switch Plan...</option>${planOpts}</select>
        <button class="btn btn-sm btn-amber" onclick="api('/api/sub-action',{sub_id:'${s.sub_id}',action:'pause'})">Pause</button>
        <button class="btn btn-sm btn-emerald" onclick="api('/api/sub-action',{sub_id:'${s.sub_id}',action:'resume'})">Resume</button>
        <button class="btn btn-sm btn-rose" onclick="api('/api/sub-action',{sub_id:'${s.sub_id}',action:'cancel'})">Cancel</button>
      </td></tr>`;
  }).join('');

  const f = document.getElementById('invFilter').value;
  document.getElementById('invBody').innerHTML = STATE.invoices
    .filter(i => f==='ALL' || i.status===f)
    .map(i => `<tr>
      <td><b>${i.invoice_id}</b></td><td>${i.customer_name}</td><td>₹${i.amount}</td><td>₹${i.tax_amount}</td><td><b>₹${i.total_amount}</b></td>
      <td>${i.billing_date}</td><td><span class="badge ${i.status==='PAID'?'b-green':'b-red'}">${i.status}</span></td>
      <td style="color:var(--muted)">${i.failure_reason}</td>
      <td><button class="btn btn-sm btn-ghost" onclick='openReceipt(${JSON.stringify(i)})'>View</button></td>
    </tr>`).join('');
}
function openReceipt(i) {
  document.getElementById('receiptBody').innerHTML = `
    <div><b>Invoice ID:</b> ${i.invoice_id} &nbsp;|&nbsp; <b>Date:</b> ${i.billing_date}</div>
    <div><b>Customer:</b> ${i.customer_name} (${i.customer_id})</div>
    <div><b>Subscription:</b> ${i.subscription_id}</div>
    <hr style="border-color:var(--border); margin:12px 0">
    <div>Base Plan Amount: <span style="float:right">₹${i.amount}</span></div>
    <div>GST (18%): <span style="float:right">₹${i.tax_amount}</span></div>
    <div style="font-size:16px; color:var(--cyan); margin-top:6px"><b>Total Payable:</b> <b style="float:right">₹${i.total_amount}</b></div>
    <hr style="border-color:var(--border); margin:12px 0">
    <div><b>Status:</b> ${i.status} &nbsp;|&nbsp; <b>Note:</b> ${i.failure_reason}</div>`;
  document.getElementById('receiptModal').style.display = 'flex';
}
async function runBilling() { const d = document.getElementById('billDate').value; if (await api('/api/run-billing',{date:d})) toast('⚡ Billing Cycle Executed!'); }
function fastForward() {
  const el = document.getElementById('billDate');
  const dt = new Date(el.value || new Date()); dt.setDate(dt.getDate() + 30);
  el.value = dt.toISOString().slice(0,10);
}
async function addPlan() {
  const feats = document.getElementById('pFeat').value.split(',').map(x=>x.trim()).filter(Boolean);
  if (await api('/api/add-plan',{plan_id:pId.value, name:pName.value, price:pPrice.value, days:pDays.value, features:feats})) toast('✅ Plan Created!');
}
async function addCustomer() { if (await api('/api/add-customer',{customer_id:cId.value, name:cName.value, email:cEmail.value})) toast('✅ Customer Registered!'); }
async function addPM() { if (await api('/api/add-pm',{customer_id:pmCid.value, method_id:pmId.value, type:pmType.value, details:pmDet.value, expiry:pmExp.value})) toast('🔐 Payment Method Attached!'); }
async function createSub() { if (await api('/api/create-sub',{sub_id:sId.value, customer_id:sCid.value, plan_id:sPid.value})) toast('🎉 Subscription Enrolled!'); }
async function resetDemo() { if (await api('/api/reset',{})) toast('↺ Demo Data Reset!'); }
api('/api/state');
</script>
</body>
</html>"""


class AppHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _send_json(self, code, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            body = HTML_UI.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == "/api/state":
            with LOCK:
                self._send_json(200, get_snapshot())
        elif path == "/api/export-csv":
            with LOCK:
                buf = io.StringIO()
                w = csv.writer(buf)
                w.writerow(["Invoice ID", "Sub ID", "Customer ID", "Base", "GST 18%", "Total", "Date", "Status", "Reason"])
                for i in ENGINE.invoices:
                    w.writerow([i.invoice_id, i.subscription_id, i.customer_id, i.amount, i.tax_amount, i.total_amount, i.billing_date, i.status, i.failure_reason or ""])
                body = buf.getvalue().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="subflow_invoices.csv"')
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_error(404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        data = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
        path = urlparse(self.path).path
        with LOCK:
            try:
                if path == "/api/run-billing":
                    dt = date.fromisoformat(data["date"]) if data.get("date") else date.today()
                    before = len(ENGINE.invoices)
                    ENGINE.run_billing_cycle(dt)
                    new_invs = ENGINE.invoices[before:]
                    for inv in new_invs:
                        add_log(f"{inv.invoice_id} ({inv.customer_id}) -> ₹{inv.total_amount} [{inv.status}]", "ok" if inv.status == "PAID" else "warn")
                    if not new_invs:
                        add_log(f"Cycle {dt}: No subscriptions due.", "info")
                elif path == "/api/add-plan":
                    ENGINE.add_plan(Plan(data["plan_id"].strip(), data["name"].strip(), float(data["price"]), int(data["days"]), data.get("features", [])))
                    add_log(f"Plan {data['plan_id']} added.", "ok")
                elif path == "/api/toggle-plan":
                    p = ENGINE.plans.get(data["plan_id"])
                    if p:
                        p.deactivate() if p.is_active else p.activate()
                elif path == "/api/add-customer":
                    ENGINE.register_customer(Customer(data["customer_id"].strip(), data["name"].strip(), data["email"].strip()))
                    add_log(f"Customer {data['name']} registered.", "ok")
                elif path == "/api/add-pm":
                    c = ENGINE.customers.get(data["customer_id"].strip())
                    if not c:
                        return self._send_json(400, {"error": "Customer ID not found"})
                    exp = date.fromisoformat(data["expiry"]) if data.get("expiry") else None
                    c.add_payment_method(PaymentMethod(data["method_id"].strip(), data["type"], data["details"].strip(), exp, True))
                    add_log(f"Added {data['type']} to {c.name}.", "ok")
                elif path == "/api/remove-pm":
                    c = ENGINE.customers.get(data["customer_id"])
                    if c:
                        c.remove_payment_method(data["method_id"])
                        add_log(f"Removed method {data['method_id']} from {c.name}.", "warn")
                elif path == "/api/create-sub":
                    sub = ENGINE.create_subscription(data["sub_id"].strip(), data["customer_id"].strip(), data["plan_id"].strip())
                    if not sub:
                        return self._send_json(400, {"error": "Invalid Customer/Plan ID or Plan is Inactive"})
                    add_log(f"Subscription {sub.sub_id} enrolled for {sub.customer.name}.", "ok")
                elif path == "/api/change-plan":
                    sub = ENGINE.subscriptions.get(data["sub_id"])
                    np = ENGINE.plans.get(data["plan_id"])
                    if sub and np and not sub.change_plan(np):
                        return self._send_json(400, {"error": "Cannot switch a CANCELLED subscription"})
                    add_log(f"{sub.sub_id} switched to {np.name}.", "info")
                elif path == "/api/sub-action":
                    sub = ENGINE.subscriptions.get(data["sub_id"])
                    if sub:
                        act = data["action"]
                        if act == "pause": sub.pause()
                        elif act == "resume": sub.resume()
                        elif act == "cancel": sub.cancel()
                        add_log(f"Subscription {sub.sub_id} -> {sub.status}.", "info")
                elif path == "/api/reset":
                    load_demo()
                save_state()
                self._send_json(200, get_snapshot())
            except Exception as e:
                self._send_json(400, {"error": str(e)})


if __name__ == "__main__":
    if not load_state():
        load_demo()
        save_state()
    server = ThreadingHTTPServer(("127.0.0.1", 0), AppHandler)
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}"
    print(f"\n⚡ SubFlow Pro Web App running at: {url}")
    print("   (Press Ctrl+C in terminal to stop)\n")
    threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")