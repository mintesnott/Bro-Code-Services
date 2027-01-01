# Bro Code Store Telegram Mini App

Standalone React + TypeScript + Vite customer app. Telegram launches use the existing signed Web App `initData` authentication. An explicitly enabled, loopback-only development preview can authenticate as one existing customer configured by the backend; it is unavailable in production.

## Local development

1. Install Node.js (the repository workflow uses `npm.cmd` in PowerShell).
2. From this directory run `npm.cmd install`.
3. Set `VITE_API_BASE_URL` if the backend is not at `http://127.0.0.1:8000/api/v1`.
4. Set `VITE_TELEGRAM_BOT_USERNAME` to the bot username (without `@`) if it differs from `urbrocodebot`.
5. For browser-only local preview, enable `VITE_MINIAPP_DEV_AUTH_ENABLED=true` in the Vite process environment. Keep it `false` for normal use.
6. In the repository-root backend `.env`, set `DEBUG=true`, `MINIAPP_DEV_AUTH_ENABLED=true`, and `MINIAPP_DEV_AUTH_CUSTOMER_ID` to the UUID of one existing, unblocked customer with a linked Telegram ID.
7. Run `npm.cmd run dev`.

The browser preview endpoint is hidden from the API schema, accepts no customer identity from the browser, requires loopback access, and issues the same customer-scoped Mini App token used by Telegram. It is disabled by default and also requires backend debug mode. Telegram `initData` always takes precedence when present, and the production `/miniapp/auth` signature validation is unchanged. Do not enable the backend preview flag on a publicly reachable server.

The development server listens on port 5174. The backend CORS configuration must allow the Vite origin (the default settings already include `localhost:5174` and `127.0.0.1:5174`).

## Telegram launch

Host the production build over HTTPS. Configure the backend `TELEGRAM_BOT_TOKEN` privately and include the hosted app origin in `FRONTEND_ORIGINS`. Configure `MINIAPP_URL` in the bot environment to the HTTPS app URL. The bot will then set its Telegram menu button to launch the Mini App.

Build with `npm.cmd run build`; Vite outputs `dist/`.
