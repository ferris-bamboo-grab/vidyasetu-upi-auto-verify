# VidyaSetu UPI Auto-Verify

Self-hosted UPI auto payment detection for VidyaSetu (Flask, Neon PostgreSQL, SQLAlchemy, Jinja, Render). Every file and folder uses a single-word name with no underscores (`_`), and you can drop these files into your existing VidyaSetu layout without changing existing fees code.

## Setup
1. **Environment variables (Render Web Service + Background Worker)**
   - `DATABASE_URL` — Neon PostgreSQL URL
   - `UPI_ENCRYPTION_KEY` — Generate with:
     ```bash
     python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
     ```
2. **Install dependencies**
   ```bash
   pip install cryptography qrcode[pil]
   ```
3. **Run additive migration**
   ```bash
   psql "$DATABASE_URL" -f migrations/upi.sql
   ```
4. **Register in `create_app()`**
   ```python
   from upi.hooks import InvoiceDTO, UpiHooks, register_upi_feature
   from upi.db import init_db

   init_db(app.config["SQLALCHEMY_DATABASE_URI"])
   register_upi_feature(app, hooks=UpiHooks(...))
   ```
5. **Add Pay Now button to your Student Fees template**
   ```jinja2
   {% include "partials/paybutton.html" %}
   ```
6. **Start Render Background Worker**
   ```bash
   python worker.py
   ```
7. **Run tests**
   ```bash
   pytest -v tests
   ```

## Separate Git Commits
```bash
git add migrations/ upi/db.py upi/models.py upi/security.py upi/forms.py upi/hooks.py
git commit -m "fix(upi): add payment models and migration" -m "Add additive PostgreSQL/SQLAlchemy tables for UPI settings, payment orders, email credits, and audit logs without altering existing fees tables."

git add upi/services/settlement.py upi/admin.py templates/admin/settings.html static/upi.css
git commit -m "fix(upi): add admin settings and toggle" -m "Add encrypted Gmail App Password storage, UPI ID/payee settings, CSRF protection, and ON/OFF toggle that hides Pay Now when disabled."

git add upi/services/orders.py upi/services/qr.py upi/student.py templates/student/ templates/partials/ static/upi.js
git commit -m "fix(upi): add unique amount order and QR page" -m "Create pending fee payment orders with unique paise amount, 15 minute expiry, dynamic UPI QR link, countdown timer, and optional student UTR form."

git add upi/services/poller.py worker.py
git commit -m "fix(upi): add gmail imap payment poller" -m "Poll Gmail IMAP INBOX and Spam every 10 seconds for whitelisted bank/FamPay credit emails and extract credited amount and UTR."

git add upi/services/matcher.py
git commit -m "fix(upi): add exact matching and duplicate UTR block" -m "Match exact unique payable amount with unused UTR to mark invoice paid, generate receipt, notify student, and route expired payments to LATE_PAID review."

git add templates/admin/payments.html templates/admin/detail.html README.md
git commit -m "fix(upi): add admin payments review pages" -m "Add status tabs, search, audit log detail view, and manual approve or reject actions for LATE_PAID orders."

git add tests/
git commit -m "fix(upi): add automated verification tests" -m "Cover unique paise allocation, exact email match, wrong amount rejection, duplicate UTR blocking, late payment admin review, and toggle OFF behavior."

git push
```
