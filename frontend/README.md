# StudyNearby frontend

React + Vite frontend matched to the supplied FastAPI/MongoDB backend.

## Run locally

1. Extract this folder beside your backend (or replace your existing `frontend` folder).
2. Open a terminal in this folder.
3. Run `npm install`.
4. Copy `.env.example` to `.env` and set `VITE_API_URL=http://127.0.0.1:8000`.
5. Run `npm run dev`.
6. Open the Vite URL (normally http://localhost:5173).

Build check: `npm run build`.

## Deploy to Vercel

Set `frontend` as the Vercel project root so it applies `vercel.json` and serves the React app for client-side routes such as `/helpers/{id}`. Configure `VITE_API_URL` to the deployed backend URL.

## Implemented backend routes

- Auth: `POST /auth/register`, `POST /auth/login`, `GET /auth/me`
- Profiles: `GET/PUT /profiles/me`
- Ads: `GET/POST /ads`, `GET /ads/my`, `GET/PUT /ads/{id}`, `PATCH /ads/{id}/status`
- Attachments: `POST /ads/{id}/attachments`
- Conversations: `POST/GET /conversations`, `GET /conversations/{id}`, `PATCH /conversations/{id}/close`
- Chat: WebSocket `/ws/chat/{conversation_id}?token=...`, history and read receipts
- Deals: `/marketplace/conversations/{id}/deals`, `/marketplace/deals...`
- Orders: `/marketplace/orders...`
- Payments: `/payments/config`, checkout, verify, mock completion

## Important backend limitations discovered

This frontend uses the API contract in the supplied backend archive. It cannot repair backend-side logic. Before enabling real payments or production use, fix and test these backend issues:

1. `services/commerce.py` records successful payment as `payment_status="captured"`, but `marketplace.py`'s delivery endpoint checks `payment_status="paid"`. Those states do not currently match, so a paid order may not be deliverable.
2. The `confirm_completion` route checks for a transfer ID and payout state `held`, but the supplied payment capture path does not itself show a transfer being created. Confirm the transfer/onboarding flow before using payout release.
3. `attachments.py` uses `db` in its handler without declaring or assigning it in that function; upload requests may fail with `NameError`. Add `db=Depends(get_db)` and use the appropriate sync/async database calls consistently.
4. The WebSocket route supports a query-string token as a compatibility fallback. For production, prefer secure cookie authentication or another protected WebSocket authentication design.
5. Your backend CORS `frontend_origins` must include the exact Vite origin, e.g. `http://localhost:5173`.

The UI supports the configured `mock` payment flow and Razorpay Checkout when configured. Never use mock payments as real payment evidence.
