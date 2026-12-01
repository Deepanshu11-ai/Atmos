# Atmos

> 🌿 **Technical guide** — run, configure, integrate, test, and deploy the Atmos climate-accounting workspace.

Atmos is a climate-accounting workspace for teams. It lets organizations upload operational bills, estimate carbon emissions from the bill evidence, manage prepaid analysis credits, and generate department reports.

The application consists of a FastAPI backend, a Vite frontend, and a PostgreSQL database. Production Docker builds serve both the API and the compiled frontend from one container.

```text
  📄 Source bills  ──▶  ✨ AI analysis  ──▶  🌍 CO2e insight  ──▶  📊 Report
        │                     │                    │                    │
        └─────────────────────┴──── department-scoped workspace ────────┘
```

<p align="center">⎯⎯⎯&nbsp;&nbsp; 🌱 &nbsp;&nbsp;⎯⎯⎯</p>

## ✨ What it does

- 👥 **Account and team management** — public owner registration, login sessions, departments, and role-based team access.
- 📄 **Bill management** — choose a PDF from your device (up to 10 MB), review the filename and size, then upload it to Stored bills.
- ✨ **Emissions analysis** — admins and Compliance Managers can analyze uploaded bills with Azure AI Foundry and view estimated CO2e, category, confidence, and reduction suggestions.
- 💳 **Prepaid credits** — purchase credit packs through Razorpay, verify payments server-side, spend credits on analysis, and transfer credits between departments.
- 🌱 **Land credit marketplace** — independent landowners can list part of an issued carbon-credit holding and track purchase requests and completed sales.
- 📊 **Reports** — download or email a department PDF summary of bills, emissions, credits, and verified payments.
- 🛡️ **Safe in-app help** — a constrained, role-aware helper for product guidance; it cannot access data, perform actions, or process secrets.

## 👥 Roles

| Role | Access |
| --- | --- |
| `admin` | Creates and manages owned departments, members, credit purchases/transfers, bills, and reports. Can browse the marketplace and request land credits. Default sign-up role. |
| `data_officer` | Uploads and views bills for their department. |
| `compliance_manager` | Views emissions analytics and generates reports for their department. |
| `landowner_seller` | Signs up independently of a department. Publishes or withdraws their own land-credit listings and manages purchase requests on those listings. |

<p align="center">⎯⎯⎯&nbsp;&nbsp; 🗂️ &nbsp;&nbsp;⎯⎯⎯</p>

## 🗂️ Project structure

```text
project/
├── app/                 # FastAPI routes, database models, integrations
├── frontend/            # Vite single-page application
├── tests/               # Backend workflow tests
├── Dockerfile           # Production frontend build + FastAPI runtime image
├── compose.yaml         # Local Docker Compose configuration
└── render.yaml          # Render deployment blueprint
```

## 🧰 Prerequisites

- Python 3.12+
- Node.js 22+ and npm (for frontend development)
- PostgreSQL database, such as Neon
- Docker Desktop (optional, for the production-like local setup)

<p align="center">⎯⎯⎯&nbsp;&nbsp; 🔐 &nbsp;&nbsp;⎯⎯⎯</p>

## 🔐 Configure environment variables

Create `project/.env`. It is intentionally ignored by Git. At minimum, configure a PostgreSQL connection string:

```dotenv
NEON_DATABASE_URL=postgresql://USER:PASSWORD@HOST/DATABASE?sslmode=require
```

`DATABASE_URL` is also accepted as an alternative name. Atmos initializes/upgrades its tables when the API starts.

### 🔌 Optional integrations

| Feature | Variables |
| --- | --- |
| Razorpay credit checkout | `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET` |
| Emissions forecast | `CARBON_FORECAST_URL`, `CARBON_FORECAST_API_KEY` |
| Razorpay Route marketplace checkout | `MARKETPLACE_PAYMENTS_MODE`, `MARKETPLACE_RAZORPAY_WEBHOOK_SECRET`, `MARKETPLACE_ROUTE_ACCOUNTS`, plus the Razorpay keys above |
| Azure AI Foundry bill analysis | `AZURE_AI_PROJECT_ENDPOINT`, `AZURE_AI_API_KEY`, `AZURE_AI_MODEL` |
| Welcome emails, receipts, emailed reports | `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_USE_TLS`, `SMTP_USE_SSL` |

Never commit `.env`, API keys, database passwords, payment secrets, or SMTP credentials.

<p align="center">⎯⎯⎯&nbsp;&nbsp; 🚀 &nbsp;&nbsp;⎯⎯⎯</p>

## 🚀 Run locally

### 01 — 🐍 Backend

From `project/`:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --reload-dir app
```

The API runs at `http://127.0.0.1:8000`. Health check:

```bash
curl http://127.0.0.1:8000/health
```

### 02 — ⚡ Frontend development server

In a second terminal:

```bash
cd frontend
npm ci
npm run dev
```

Open `http://127.0.0.1:5173`. Vite forwards browser requests from `/api/*` to `http://127.0.0.1:8000/*`.

### 03 — 🐳 Run the full production-style stack with Docker

From `project/`:

```bash
docker compose up --build
```

Open `http://127.0.0.1:8000`. The Docker image builds the frontend and FastAPI serves it along with the API on the same origin. Compose publishes the port on loopback only. Stop it with:

```bash
docker compose down
```

<p align="center">📄 &nbsp;→&nbsp; ✨ &nbsp;→&nbsp; 🌍 &nbsp;→&nbsp; 📊</p>

## 🌍 Typical user workflow

1. ✨ Register an owner account from the app or `POST /auth/register`.
2. 🧩 Sign in and create a department.
3. 👥 Invite a **Data Officer** to upload source PDF bills and/or a **Compliance Manager** to review emissions.
4. 💳 Purchase a credit pack (admin only) and complete Razorpay checkout.
5. 🌍 Upload bills, analyze pending bills, and review estimated emissions and suggestions.
6. 📊 Download or email the department report.

### Selling land carbon credits

1. Choose **Landowner Seller** at sign-up. No department is needed.
2. Enter the project name, region, registry reference, number of credits you want to sell, and asking price per credit (INR). Only list issued credits you have the right to sell.
3. The workspace admin requests a quantity. The seller checks availability and approves to reserve that quantity and create a Razorpay order. The parties can use the contact details on the request to exchange the destination registry account and verify the credits before payment.
4. The buyer pays in Razorpay Checkout. Once Razorpay confirms capture, the buyer sees **Paid, awaiting delivery** in their Marketplace credit balance and the seller sees the gross payment under **Held for delivery** in their wallet. An authorization, failed payment, or unopened checkout does not affect either balance. Use **Check payment status** if Checkout closed before Atmos received confirmation.
5. The seller transfers the credits in the issuing registry and records the transfer reference. The buyer checks receipt in their registry account and selects **Confirm receipt and release settlement**. Atmos moves the credits to **Delivered** and releases the Route settlement hold. The seller can use **Check bank settlement** to differentiate funds released for settlement from funds Razorpay reports as settled.

Listings and registry references are seller-reported; Atmos does not verify ownership or execute registry transfers. Marketplace credits are account-level and separate from prepaid workspace credits. The seller wallet reports gross transaction amounts, not withdrawable stored value or net bank deposits; bank settlement is handled by Razorpay.

#### Configure Razorpay Route for the marketplace

**Direct test checkout (no Route required):** Use a test database and Razorpay test keys, set `MARKETPLACE_PAYMENTS_MODE=test` and `MARKETPLACE_TEST_DIRECT=true`, and restart Atmos. After the seller approves, the buyer pays the approved quantity times the listed unit price in Razorpay Checkout. Verified capture marks the request **Purchased**, adds the quantity to the marketplace portion of **Total credit balance**, and adds the amount to the **Seller wallet → Test payment balance**. This does not transfer money, deliver registry credits, or create a withdrawable balance. The signed test webhook is optional; if checkout closes early, use **Check payment status**. Direct test checkout cannot run with live credentials.

The buyer’s **Total credit balance** shows purchased marketplace credits plus prepaid credits in the selected department. The breakdown identifies marketplace credits still awaiting registry delivery. Only prepaid credits can be used for analysis.

**Route checkout:** Leave `MARKETPLACE_TEST_DIRECT` unset (or set it to `false`) to use the registry delivery and bank settlement workflow above.

1. Use a Razorpay account with **Route** and automatic payment capture enabled. Start with a separate test deployment/database and `MARKETPLACE_PAYMENTS_MODE=test`, `RAZORPAY_KEY_ID=rzp_test_…`, and `RAZORPAY_KEY_SECRET`. An existing `Test_API_Key` and `Test_Key_Secret` pair also works if the `RAZORPAY_KEY_*` variables are unset. Checkout is disabled unless the payment mode is set and the key matches it.
2. Onboard and verify the seller's Route linked account in Razorpay. Set `MARKETPLACE_ROUTE_ACCOUNTS` to a JSON object keyed by Atmos seller `user_id` (from `/users/me`), for example `{"42":"acc_Example123"}`. Only an operator should assign linked accounts. Never accept account IDs or bank credentials from a buyer or a seller form.
3. Set `MARKETPLACE_RAZORPAY_WEBHOOK_SECRET` to a separate secret and configure the public HTTPS webhook at `/api/marketplace/webhooks/razorpay` for `payment.captured`, `refund.processed`, and `payment.dispute.created`. Both Checkout and the webhook verify against Razorpay; repeated callbacks do not create additional sales or wallet entries.
4. Before switching to `live`, verify the full flow with your Route account, confirm Razorpay supports your marketplace and seller onboarding, and establish procedures for refunds, chargebacks, tax and fees, and provider reconciliation. Live mode requires live keys, live linked accounts, and a live webhook. Do not reuse the test database.

For local Docker, add these settings to `project/.env` and run `docker compose up -d --build` from `project/` to recreate the service with the new configuration. Razorpay cannot reach a webhook URL on `localhost`; use a test deployment with a public HTTPS endpoint. Store secret values in environment settings, not in source control or chat.

**Operations:** Pending requests can be declined before approval. Approved but unpaid Razorpay orders are reused for retries; their reserved quantities are not automatically returned to inventory, because an outstanding order may still be payable. Handle abandoned checkouts, refunds, disputes, and delivery exceptions with Razorpay and the registry before freeing those credits. Process refunds and resolve disputes in Razorpay; Atmos marks reported refunds/disputes and excludes those orders from active balances without automatically relisting the credits. Existing sales recorded before this integration stay in the buyer's delivered balance but are not treated as Razorpay seller proceeds.

## 🔗 API overview

The browser uses `/api/...` in production. FastAPI accepts the equivalent routes without `/api` as well.

| Area | Key endpoints |
| --- | --- |
| Health | `GET /health` |
| Authentication | `POST /auth/register`, `POST /auth/login`, `POST /auth/logout`, `GET /users/me` |
| Departments and team | `POST/GET /admin/departments`, `POST/GET /admin/users`, `DELETE /admin/users/{user_id}?department_id=…` (revokes staff access, preserves records) |
| Credits | `GET /credits/plans`, `GET /credits/balance`, `POST /admin/credits/purchases`, `POST /admin/credits/purchases/verify`, `POST /credits/spend`, `POST /admin/credits/transfers` |
| Land credit marketplace | `GET /marketplace/`, `GET /marketplace/balance`, `GET /marketplace/seller-wallet`, `POST /marketplace/listings`, `POST /marketplace/listings/{id}/requests`, `POST /marketplace/listings/{id}/requests/{request_id}/{approve\|declined}`, `POST /marketplace/orders/{request_id}/{checkout\|verify\|sync-payment\|delivery\|confirm\|sync-settlement}`, `POST /marketplace/webhooks/razorpay` |
| Bills | `GET/POST /bills`, `GET /bills/{bill_id}/file`, `GET /bills/google-drive/config` |
| Emissions | `GET /emissions`, `POST /emissions/analyze` |
| Reports | `GET /reports/download`, `POST /reports/email` |
| Help | `POST /support/chat` |

Authenticated endpoints require the bearer token returned by `/auth/login`:

```http
Authorization: Bearer <access_token>
```

<p align="center">⎯⎯⎯&nbsp;&nbsp; 💳 &nbsp;&nbsp;⎯⎯⎯</p>

## 💳 Payments and credits

The current catalog is configured in `app/credits.py`:

- `starter`: 100 credits for ₹1
- `growth`: 500 credits for ₹10
- `scale`: 2,000 credits for ₹20

Razorpay orders are created at the server-defined price. The backend verifies the checkout signature and payment before adding credits, preventing client-side price manipulation and duplicate crediting.

## ✨ Azure AI Foundry setup

Set these server-side values to enable bill analysis:

```dotenv
AZURE_AI_PROJECT_ENDPOINT=https://YOUR-RESOURCE.services.ai.azure.com/api/projects/YOUR-PROJECT
AZURE_AI_API_KEY=your-api-key
AZURE_AI_MODEL=your-model-deployment
```

Atmos extracts readable PDF text and sends it to the configured model for a structured estimate. Scanned/image-only PDFs require OCR before upload. Results are decision-support estimates and should be reviewed before formal reporting.

<p align="center">⎯⎯⎯&nbsp;&nbsp; 🧪 &nbsp;&nbsp;⎯⎯⎯</p>

## 🧪 Test and verify

```bash
# Backend workflow tests
pytest

# Frontend syntax check and API tests
cd frontend
npm run check
npm test

# Production health endpoint after Docker starts
curl http://localhost:8000/health
```

## Share a demo with ngrok

Use the Docker stack above, not the Vite development server. One HTTPS tunnel serves both the frontend and `/api/...`; no frontend environment or CORS changes are needed.

1. Configure `project/.env` with a **demo PostgreSQL database**, then start Atmos from `project/`:

   ```bash
   docker compose up --build -d
   curl --fail http://127.0.0.1:8000/health
   ```

2. Install the [ngrok CLI](https://ngrok.com/download), create an ngrok account, and configure the agent once with the authtoken from your ngrok dashboard. In another terminal, start the tunnel:

   ```bash
   ngrok config add-authtoken YOUR_NGROK_AUTHTOKEN
   ngrok http http://127.0.0.1:8000 --inspect=false
   ```

3. Share the **HTTPS Forwarding URL** shown by ngrok. Open it in a browser (free endpoints may show a one-time warning), then verify the API:

   ```bash
   curl --fail https://YOUR-NGROK-HOST/api/health
   # Expected: {"status":"ok"}
   ```

   To reuse an ngrok domain assigned to your account, pass `--url https://YOUR-NGROK-HOST` to `ngrok http`.

The tunnel is public, including Atmos registration. Use demo data and test payment credentials; add ngrok access controls if the demo is invite-only. Keep Docker and ngrok running while sharing. Stop ngrok with `Ctrl+C`, then run `docker compose down` from `project/` to stop Atmos.

## ☀️ Deploy to Render

`render.yaml` defines a Docker web service. If this repository contains `project/` as a subdirectory, set Render's **Root Directory** to `project`.

1. Create a Render Web Service from the repository using Docker.
2. Ensure the Dockerfile path is `./Dockerfile` relative to the root directory.
3. Add `NEON_DATABASE_URL` as a secret environment variable.
4. Add only the optional integration variables for enabled features.
5. Deploy and verify `GET /health` returns `{"status":"ok"}`.

The container honors Render's `PORT` environment variable. The Docker image does not copy your local `.env` file.


<p align="center">⎯⎯⎯&nbsp;&nbsp; 🛡️ &nbsp;&nbsp;⎯⎯⎯</p>

## 🛡️ Security notes

- Passwords are stored as Argon2 hashes.
- Sessions are bearer tokens stored as hashes server-side and can be revoked on logout.
- Credit verification, payment secrets, SMTP credentials, database URLs, and Azure API keys stay on the server.
- Bill access, team management, analysis, and reports are role- and department-scoped.
- The in-app help endpoint rejects sensitive credentials, prompt-injection patterns, oversized messages, and excessive requests.
