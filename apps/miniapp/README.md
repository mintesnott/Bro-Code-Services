# Bro Code Store Telegram Mini App

Standalone React + TypeScript + Vite customer app. It uses the existing FastAPI backend and Telegram Web App `initData` authentication; it does not provide a browser-only authentication bypass.

## Local development

1. Install Node.js (the repository workflow uses `npm.cmd` in PowerShell).
2. From this directory run `npm.cmd install`.
3. Set `VITE_API_BASE_URL` if the backend is not at `http://127.0.0.1:8000/api/v1`.
4. Set `VITE_TELEGRAM_BOT_USERNAME` to the bot username (without `@`) if it differs from `urbrocodebot`.
5. Run `npm.cmd run dev`.

The development server listens on port 5174. A browser opened directly will show a secure sign-in prompt because Telegram `initData` is required. This is intentional; do not add a mock customer ID or disable signature validation.

## Telegram launch

Host the production build over HTTPS. Configure the backend `TELEGRAM_BOT_TOKEN` privately and include the hosted app origin in `FRONTEND_ORIGINS`. Configure `MINIAPP_URL` in the bot environment to the HTTPS app URL. The bot will then set its Telegram menu button to launch the Mini App.

Build with `npm.cmd run build`; Vite outputs `dist/`.
