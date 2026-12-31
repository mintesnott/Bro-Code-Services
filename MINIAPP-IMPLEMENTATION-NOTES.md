# Bro Code Store Mini App implementation notes

## What this update adds

- A standalone `apps/miniapp` React + TypeScript + Vite customer app with a dark, mobile-first layout.
- Customer-session-protected `/api/v1/miniapp` adapters for profile, catalogue prefill, cart, saved recipients, checkout, orders, payment claims, wallet deposits/history, campaigns, rewards, milestones, lucky draws and referrals.
- The Mini App adapters derive Telegram identity from `CurrentMiniAppCustomer`; customer request schemas do not accept `telegram_id`.
- Wallet/payment request and response schemas omit payer name, payer phone, payer account and photo-proof fields. CBE receipt links remain supported as receipt evidence.
- The bot's Telegram menu button launches the Mini App when `MINIAPP_URL` is configured; otherwise it retains the existing command menu.
- A race-condition response for duplicate customer registration during concurrent first-time authentication.

The adapters delegate to existing bot route logic internally so pricing, reward eligibility, stock reservations, CBE verification, payment matching, wallet ledger entries, order expiry, and checkout atomicity remain owned by the existing implementation. The bot-key-protected `/bot` API is not exposed to the Mini App.

## Configuration

Backend `.env` (keep private; do not paste credentials into chat):

```dotenv
TELEGRAM_BOT_TOKEN=<the same Telegram bot token used by the bot>
FRONTEND_ORIGINS=http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174,https://<miniapp-domain>
```

Bot `.env.urbrocode`:

```dotenv
MINIAPP_URL=https://<miniapp-domain>
```

Mini App `apps/miniapp/.env` (copy from `.env.example` and adjust the API URL):

```dotenv
VITE_API_BASE_URL=https://<api-domain>/api/v1
VITE_TELEGRAM_BOT_USERNAME=urbrocodebot
```

`MINIAPP_URL` must be an HTTPS URL reachable by Telegram. The production app origin must also be included in backend `FRONTEND_ORIGINS`.

## Local commands

From `apps/miniapp`:

```powershell
npm.cmd install
npm.cmd run build
npm.cmd run dev
```

The Vite development server listens on port 5174. Opening it in an ordinary browser will not authenticate; the app requires Telegram's signed `initData`. Do not add a fake Telegram identity or bypass signature validation.

Backend validation commands from `apps/backend`:

```powershell
uv run python -m compileall -q app tests
uv run ruff check app/api/routes/miniapp.py app/schemas/miniapp.py app/services/customer_registration.py tests/test_telegram_miniapp.py
uv run pytest tests/test_telegram_miniapp.py
```

The uploaded audit snapshot did not include backend project metadata, the `bro_code_shared` package, installed virtual environments, or a PostgreSQL test database. Therefore a full backend pytest/Ruff run and the frontend npm build were not available in this inspection environment. Python syntax compilation, Mini App router registration, FastAPI OpenAPI generation, session-dependency coverage, and customer-facing schema field checks were performed successfully here.
