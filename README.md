# StudyNearby — Phase 2 (MongoDB)

A multi-city assignment-help marketplace starter built with React + Vite, FastAPI and MongoDB. It includes student/helper accounts, profiles, assignment requests, helper deal proposals, upfront checkout, a server-calculated 2% commission, order delivery/confirmation and a payment-provider adapter.

## Stack
- React + Vite
- FastAPI + Python 3.11+
- MongoDB (PyMongo)
- JWT authentication + Argon2 password hashing
- Mock payment provider for local testing; Razorpay Route adapter for an approved live marketplace account

## Final business rules
- Student pays 100% of the accepted deal price upfront.
- StudyNearby deducts 2% from the helper's agreed price; it is not added to the student's bill.
- Helper's 98% share becomes payable after student confirmation, subject to provider settlement rules.
- All money is stored as integer paise.
- Never collect or hold marketplace money in an ordinary StudyNearby bank account and call it escrow.

## 1. Install and start MongoDB on Windows 11

You can use either MongoDB Community Server locally or MongoDB Atlas.

**Local MongoDB:** Install MongoDB Community Server and make sure the MongoDB service is running. The default connection URI is:

```text
mongodb://localhost:27017
```

**MongoDB Atlas:** Create a cluster, create a database user, allow your development IP in Network Access, and copy the application's connection string. Replace the password placeholder and URL-encode special characters in the password. Do not commit this URI to GitHub.

The backend reads `MONGODB_URI` and `MONGODB_DATABASE`; separate `MONGODB_USERNAME` or `MONGODB_PASSWORD` variables are not used to construct the URI. Keep the Atlas username/password inside `MONGODB_URI`, URL-encoding reserved password characters.

The application creates the `studynearby` database and its collections/indexes automatically when the API starts. No manual SQL database creation is required.

## 2. Backend setup (PowerShell)

Open VS Code in the extracted `studynearby-phase2` directory:

```powershell
cd backend
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `backend/.env`:

```env
MONGODB_URI=mongodb://localhost:27017
MONGODB_DATABASE=studynearby
SECRET_KEY=replace-this-with-a-long-random-secret
ACCESS_TOKEN_EXPIRE_MINUTES=60
FRONTEND_ORIGINS=http://localhost:5173
COMMISSION_RATE_PERCENT=2
PAYMENT_PROVIDER=mock
SUPPORT_ADMIN_EMAILS=admin@example.com
SUPPORT_SMTP_HOST=
SUPPORT_SMTP_PORT=587
SUPPORT_SMTP_USERNAME=
SUPPORT_SMTP_PASSWORD=
SUPPORT_SMTP_FROM=
SUPPORT_SMTP_USE_TLS=true
```

`COMMISSION_RATE_PERCENT=2` applies to newly accepted orders. Existing orders retain their recorded commission and payout amounts. If `COMMISSION_RATE_PERCENT` is already set in a local or deployment environment, update that value to `2` and restart/redeploy the backend.

For Atlas, use your Atlas connection URI as `MONGODB_URI`. Keep `PAYMENT_PROVIDER=mock` for local payments. To test Razorpay Checkout and see sandbox payments in the Razorpay dashboard, set `PAYMENT_PROVIDER=razorpay` and configure an `rzp_test_` key ID and its secret only in the backend `.env` or deployment secret manager. Helpers can chat and send test offers in this mode without Route onboarding; captured payments are recorded, but helper payout remains unavailable until Route is activated. Razorpay test payments do not move real money. Live payments and payouts require live credentials and Route approval.
Set `SUPPORT_ADMIN_EMAILS` to the comma-separated email addresses of your admin team. Each admin must first create a normal StudyNearby account with an allowlisted address. From the `backend` directory, grant access explicitly with `python -m app.support_admin_cli promote admin@example.com`. The account will then see the separate **Admin portal** link after signing in. Revoke access with `python -m app.support_admin_cli revoke admin@example.com`. Both the server-side email allowlist and the database grant are required; never grant admin access from a client-side role or user-editable profile field.

The admin portal has a case-by-case support inbox with private replies and status tracking, including user-submitted site change suggestions; searchable student/helper accounts with profile editing and suspend/reactivate controls; and a searchable read-only advertisement list. Account anonymization disables login, removes profile details, pauses open ads, and retains orders/payment history; it is blocked while the account has an active order. Support conversations remain in the case and are separate from regular Messages.

Configure the `SUPPORT_SMTP_*` values for support notifications and registration email OTPs. SMTP credentials belong only in the backend `.env` or deployment secret manager. Registration fails closed when email delivery is unavailable; support tickets remain available in the admin portal. Registration codes expire after 10 minutes, allow at most five attempts, and can be requested once per minute (five requests per hour).

The email's visible sender is `SUPPORT_SMTP_FROM`; SMTP authentication uses `SUPPORT_SMTP_USERNAME` and `SUPPORT_SMTP_PASSWORD`. For Gmail, use `smtp.gmail.com`, port `587`, your Gmail address as both username and sender, and a Google App Password (not your normal account password). Restart the backend after changing `.env`. Never share or commit SMTP credentials.

### Admin API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/admin/support/tickets` | Search and page through all support cases (admin only) |
| GET/PATCH | `/admin/support/tickets/{id}` | View a case or update its status (admin only) |
| GET | `/admin/users` | Search and page through student/helper accounts (admin only) |
| PATCH | `/admin/users/{id}` | Edit account/profile details (admin only) |
| PATCH | `/admin/users/{id}/status` | Suspend/reactivate an account (admin only) |
| DELETE | `/admin/users/{id}` | Anonymize and deactivate, retaining transaction records (admin only) |
| GET | `/admin/ads` | Search and page through advertisements (admin only) |

Start the API:

```powershell
uvicorn app.main:app --reload
```

- API: http://127.0.0.1:8000
- Swagger: http://127.0.0.1:8000/docs
- Health check: http://127.0.0.1:8000/health

On startup the app pings MongoDB and creates unique/query indexes. If startup fails, check that MongoDB is running and the URI/database user/network allow access.

## 3. Frontend setup (second PowerShell window)

```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```

Open http://localhost:5173.

## 4. Run with Docker Compose

Docker Compose runs the API and frontend containers; MongoDB remains external, so the existing Atlas cluster can be used. Configure `backend/.env` first. The backend container receives those settings at runtime, while the frontend API URL is baked into the static bundle at build time.

From the project root:

```powershell
docker compose up --build -d
docker compose ps
Invoke-WebRequest http://localhost:8000/health
```

Open http://localhost:8080. The default frontend API address is `http://localhost:8000`; when deploying, set `VITE_API_URL` to the public HTTPS API URL before building the frontend image. Set `FRONTEND_ORIGINS` in `backend/.env` to the exact public frontend origin(s), comma-separated.

Uploaded assignments are stored in the Compose `uploaded_files` volume so they survive container replacement. Do not use `docker compose down -v` unless you intend to delete that volume. For multi-instance production deployments, move private uploads to durable object storage instead of a container/host volume.

The `/health` endpoint now pings MongoDB and returns HTTP 503 when the database is unavailable; Compose uses it as the backend health check. Keep Atlas Network Access restricted to the deployment host's known egress IPs or use private connectivity. Never allow `0.0.0.0/0` for a production cluster.

The GitHub Actions workflow runs backend tests, builds the frontend, and builds both Docker images. It does not publish images or deploy them: that requires choosing a container registry and hosting provider, then adding provider-specific credentials as GitHub Actions secrets. Do not add `.env` files or credentials to the repository. If any real credential was ever committed, rotate it even if it is now ignored.

## 5. Test the complete marketplace flow

1. Register a student account.
2. Register a helper account in the same city (use another browser/incognito window).
3. Student posts an assignment request.
4. Helper proposes a price, scope and deadline. Helpers can also publish their skills, experience, availability and public portfolio on their profile.
5. Student accepts the deal; a full-price checkout order is created.
6. In mock mode, use the mock payment action/endpoint to simulate captured payment.
7. Helper marks the order started, can post progress updates, and uploads the completed assignment; the order moves to `submitted`.
8. Student reviews the uploaded file and confirms completion; the mock provider simulates releasing the helper payout.
9. If the student raises an assignment dispute from the order, the linked support case pauses payout until an admin resolves it.

Example for a ₹300 deal:
- Student pays: ₹300
- Platform commission (2%): ₹6
- Helper share (98%): ₹294

The amounts are stored as 30000, 600 and 29400 paise. Provider fees, applicable taxes, refunds and chargebacks are accounted for separately and are not included in this illustration.

## API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health` | API and MongoDB service health |
| POST | `/auth/register/send-otp` | Send a short-lived email verification code |
| POST | `/auth/register/verify-otp` | Verify registration email |
| POST | `/auth/register` | Register student/helper after email verification |
| POST | `/auth/login` | Login and receive JWT |
| GET | `/auth/me` | Current account |
| GET/PUT | `/profiles/me` | Read/update profile |
| GET | `/profiles/helpers/{id}` | View a helper's public profile, availability, portfolio and reviews |
| GET/POST | `/payout-onboarding` | Read helper payout status or submit details to Razorpay Route |
| POST | `/support/tickets` | Submit a private support case, including a site change suggestion; a student dispute linked to a paid deal pauses its payout |
| GET | `/support/tickets` | List the signed-in user's support cases |
| GET | `/support/tickets/{id}` | View one of the signed-in user's support cases |
| POST | `/support/tickets/{id}/messages` | Add a private reply to that case |
| POST | `/marketplace/requests` | Student creates assignment request |
| GET | `/marketplace/requests` | Student's open requests / helper's same-city requests |
| POST | `/marketplace/requests/{id}/deals` | Helper proposes a deal |
| GET | `/marketplace/deals` | List current user's deals |
| POST | `/marketplace/deals/{id}/accept` | Accept deal and create checkout |
| GET | `/marketplace/orders` | List orders |
| POST | `/marketplace/orders/{id}/start` | Helper marks a paid order as started |
| POST | `/marketplace/orders/{id}/progress` | Helper shares a progress note with the student |
| POST | `/marketplace/orders/{id}/deliver` | Helper uploads the completed assignment and marks the order submitted |
| GET | `/marketplace/orders/{id}/delivery` | Download the private submitted assignment (order participants only) |
| POST | `/marketplace/orders/{id}/confirm` | Student confirms and triggers payout release |
| GET | `/payments/config` | Payment mode and public checkout configuration |
| GET | `/payments/checkout/{id}` | Get checkout details |
| POST | `/payments/verify-checkout` | Verify Razorpay checkout signature and captured payment |
| POST | `/payments/webhooks/razorpay` | Verify/process Razorpay webhook |
| POST | `/payments/mock/complete/{id}` | Simulate payment in mock mode only |

Helper profiles support skills, experience, one of three availability states (`available_now`, `available_this_week`, `unavailable`), and up to 10 public portfolio links. Order history records acceptance, payment, work start, progress notes, submission, student confirmation and completion. Disputes remain a separate support status.

Users can choose **Suggest a site change** in Support, describe the requested improvement, and track/reply to the case there. Suggestions are emailed to the configured support team and appear in the admin portal support inbox.

## MongoDB collections

- `users`, `profiles`
- `assignment_requests`, `deals`, `marketplace_orders`
- `payment_records`, `provider_accounts`
- `ledger_entries`, `webhook_events`

Unique indexes protect email, one order per deal, provider IDs, linked accounts, ledger references and webhook event IDs. Order/payment updates use conditional atomic MongoDB updates for key state transitions. For multi-document transactional guarantees in production, deploy MongoDB as a replica set (Atlas clusters are replica-set based) and implement a transaction/outbox strategy for provider calls; never assume a local standalone MongoDB server supports multi-document transactions.

## Razorpay Route — only after written approval

1. Apply for the payment gateway and specifically marketplace/Route linked-account capability. Explain the exact StudyNearby flow: helpers provide services to students, platform commission is 2%, student pays upfront, and helper transfer is held until student confirmation. Obtain written provider approval for this business model and transfer timing. Start with Razorpay test credentials and switch to live credentials only after approval and end-to-end testing.
2. Complete merchant KYC and obtain Route approval. Helpers submit PAN and bank details from their profile; the backend forwards those details to Razorpay's Route linked-account API and stores only the linked-account ID and verification statuses. Details are not stored in StudyNearby. Once Razorpay accepts the linked-account submission, helpers can chat with students while verification is pending. Offers stay blocked until Razorpay reports both Route activation and settlement-account verification. Helpers can browse assignments and their uploaded files before onboarding.
3. Configure server-side environment variables: `PAYMENT_PROVIDER=razorpay`, `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`. Never expose secrets in React or commit `.env`.
4. Configure the webhook URL `/payments/webhooks/razorpay`, subscribe to `payment.captured`, and use the provider webhook signing secret. After capture, the app creates a helper transfer with `on_hold=true` for 98% of the order amount; the platform's 2% remains in the platform account. The held transfer is released only after the student confirms completion. Test payment capture, held transfer, release, refunds, reversals, chargebacks and reconciliation in test mode.
5. Provider transfer hold is a settlement timing control, not statutory escrow, not a guarantee of instant payout, and not a guarantee of ring-fenced funds. Provider eligibility and settlement rules control actual payouts.

## India compliance and launch checklist (get CA/legal advice)

- **RBI/payment handling:** Use an appropriately authorised payment provider. Do not independently pool/hold customer funds in an ordinary bank account or market this as escrow. Confirm the provider's approval for this precise marketplace funds flow.
- **GST:** Ask a CA to assess e-commerce operator registration, CGST Section 52 TCS/GSTR-8 applicability, supplier treatment, applicable notifications and GST invoicing for StudyNearby's commission. Do not hard-code a TCS rate without current advice.
- **DPDP/children:** School-age users may be under 18. Implement applicable verifiable parental/guardian consent, age-appropriate notices, data minimisation, retention/deletion controls and grievance/breach processes. Check phased commencement and applicable exemptions under the DPDP Act and 2025 Rules with counsel.
- **Consumer protection:** Publish transparent terms, total price and commission disclosure, cancellation/refund policy, grievance contact, helper verification standards and a fair complaint/dispute process.
- **Safeguarding/academic integrity:** Position the service as tutoring, guidance, feedback and creative assistance—not ghostwriting graded work for submission as the student's own. Do not expose exact home addresses or phone numbers; provide guardian-approved safety workflows.
- **Accounting:** Reconcile gross collection, platform commission, helper payable, provider fees, taxes, refunds and chargebacks separately. Maintain appropriate invoices/receipts and settlement records.

## Important production limitations

This is a development starter, not a production-ready financial marketplace. Before live launch add: robust transaction/outbox processing, webhook retry and concurrency tests, refund/cancellation/chargeback/dispute workflows, provider settlement reconciliation, admin audit tooling, notifications, rate limiting, backups, monitoring, security testing and privacy/guardian workflows. The current project has a mock payment provider enabled by default; live Razorpay onboarding and payouts require approved Route capabilities, valid credentials, SMTP for email OTP, and verification by Razorpay. Test-mode credentials do not guarantee that linked accounts or settlement accounts become activated.

The app's payment/provider integration and MongoDB schema have not been tested against your actual MongoDB Atlas/local deployment or live Razorpay account. Run the mock flow first and test provider sandbox flows before production.
