# subflow-billing-engine
Automated Subscription Management &amp; Recurring Billing Engine built with Python OOP and an interactive Web Dashboard
# ⚡ SubFlow Pro — Subscription Management & Recurring Billing Engine

A full-featured **Subscription Management & Automated Recurring Billing System** built in Python using **Object-Oriented Programming (OOP)** principles, paired with a modern dark-themed local Web Dashboard (zero external dependencies).

---

## 🎯 Project Motive
To design and build a real-world SaaS billing backend—similar to **Netflix, Spotify, or Razorpay Subscriptions**—that handles customer payment vaults, automated billing cycles, 18% GST invoicing, failed-payment retries, and live revenue analytics.

---

## ✨ Key Features
- **Automated Recurring Billing Engine:** Runs scheduled billing cycles, advances `next_billing_date` using `timedelta`, and tracks revenue & MRR.
- **Secure Payment Vault:** Supports `CARD` & `UPI` with automatic masking (`****9876`, `ro***@okicici`) and card expiry validation.
- **18% GST Tax Invoicing:** Automatically calculates base amount, 18% GST, and total payable with printable tax receipts.
- **Smart Retry & Lifecycle Management:** Tracks failed payment attempts (`PAST_DUE` → auto `CANCELLED` after max retries), plus **Upgrade/Downgrade Plan**, **Pause**, **Resume**, and **Cancel**.
- **Interactive Web Dashboard:** Live KPIs, Plan-wise Revenue Bar Chart, Activity Stream, Search/Filter, **JSON Auto-Persistence**, and **CSV Export**.

---

## 🏗️ OOP Architecture (6 Core Classes)
1. **`PaymentMethod`** — Stores Card/UPI details, checks expiry, and handles sensitive data masking.
2. **`Plan`** — Manages pricing tiers, billing cycle days, features, daily unit cost, and active status.
3. **`Customer`** — Manages customer profiles and multiple saved payment methods (with default method logic).
4. **`Invoice`** — Generates itemized bills with 18% GST, `PAID`/`FAILED` states, and failure reasons.
5. **`Subscription`** — Links customers to plans, manages lifecycle states (`ACTIVE`, `PAUSED`, `PAST_DUE`, `CANCELLED`), and handles renewals.
6. **`BillingEngine`** — Central controller that orchestrates billing cycles, retry limits, and total revenue calculation.

---

## 🚀 How to Run Locally
> **No external libraries (`pip install`) required!** Runs purely on Python's standard library.

1. Download or clone this repository:
   ```bash
   git clone https://github.com/<your-username>/subflow-billing-engine.git
   cd subflow-billing-engine
