# Standalone Flask UPI Auto-Verify

Free, self-hosted UPI auto payment detection system deployed separately on Render (no payment gateway, no app installation, no VidyaSetu dependency).

## Local Run
```bash
pip install -r requirements.txt
export SECRET_KEY="change-me"
export UPI_ENCRYPTION_KEY="$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
export ADMIN_USERNAME="admin"
export ADMIN_PASSWORD="your-strong-password"

python app.py        # Web app on http://localhost:5000
python worker.py     # Gmail IMAP poller (every 10 seconds)
```

## Deploy on Render
1. Push this repository to GitHub.
2. In Render Dashboard, click **New → Blueprint** and select this repo (`render.yaml` provisions the Web Service, Background Worker, and PostgreSQL database automatically).
3. Set `ADMIN_PASSWORD` when prompted, then sign in at `/auth/login` and configure your UPI ID, payee name, Gmail IMAP email, and Gmail App Password at `/admin/settings`.

## Run Tests
```bash
pytest -v tests
```

## Separate Git Commits
```bash
git add config.py extensions.py shared/ app.py requirements.txt Procfile render.yaml pytest.ini templates/base.html static/
git commit -m "feat(core): add standalone Flask app and Render config" -m "Bootstrap SQLAlchemy database, Fernet encryption, CSRF, rate limiting, sender whitelist, audit log, and Render web/worker deployment files."

git add features/auth/ templates/auth/
git commit -m "feat(auth): add admin login and session protection" -m "Add hashed admin user bootstrap, rate-limited CSRF-protected login/logout routes, and admin_required guard."

git add features/settings/ templates/settings/
git commit -m "feat(settings): add encrypted UPI and Gmail IMAP settings" -m "Store UPI ID, payee name, Gmail IMAP email, Fernet-encrypted App Password, ON/OFF toggle, and IMAP connection self-test."

git add features/orders/ templates/orders/
git commit -m "feat(orders): add unique paise orders and dynamic UPI QR" -m "Create pending payment orders with unique paise offset, 15 minute expiry, mobile QR code, upi://pay link, status polling, optional UTR entry, and printable receipt."

git add features/poller/ worker.py
git commit -m "feat(poller): add 10 second Gmail IMAP credit detector" -m "Poll Gmail INBOX and Spam every 10 seconds for whitelisted bank/FamPay credit emails, extract amount and UTR, match exact unique amounts, block duplicate UTRs, and flag late payments."

git add features/review/ templates/review/
git commit -m "feat(review): add admin payments review and CSV export" -m "Add Pending, Paid, Late, and Failed tabs with search, audit log detail view, manual approve/reject for late payments, and CSV export."

git add tests/ README.md
git commit -m "feat(tests): add end-to-end automated test suite" -m "Verify admin auth, encrypted settings, unique paise allocation, toggle OFF behavior, exact email matching, wrong amount rejection, duplicate UTR blocking, and late payment admin review."

git push
```
