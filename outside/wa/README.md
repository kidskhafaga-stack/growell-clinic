# WhatsApp relay (Cloudflare Worker)

Meta delivers the clinic's WhatsApp webhooks here, because the program inside
the clinic has no public address. The relay keeps each delivery **untouched**
(raw bytes + `X-Hub-Signature-256`) for up to 7 days; the program collects
them every minute, checks the signature itself with the App Secret in its own
settings, then clears them here. The relay never holds the WhatsApp token or
the App Secret. See `docs/plans/CONNECTHUB_PLAN.md` §13.

## Setting it up (the clinic's owner, once)

1. Copy `wrangler.toml.template` to `wrangler.toml`. The queue is the
   Worker's own Durable Object (SQLite) — nothing to create first. (Not KV:
   the free plan's daily KV «list» and write allowance is shared by the
   whole account and runs out.)
2. `npx wrangler deploy`.
3. Put the key yourself — nobody else types or sees it:
   `npx wrangler secret put WA_RELAY_KEY` (24+ characters), or the Worker's
   «Settings → Variables and Secrets» in Cloudflare's dashboard.
4. In the program's `data/clinic.env`:

       WA_RELAY_URL=https://<the Worker's address>
       WA_RELAY_KEY=<the same key>

   and restart the program.
5. In the program: Messages → «Connecting» → press «Test» once (it hands the
   relay the verify token). Then in Meta's app → WhatsApp → Configuration →
   Webhook: Callback URL `https://<the Worker's address>/meta`, Verify token
   = the program's verify token, and subscribe to **messages**.

## Routes

| Route | Who | What |
|---|---|---|
| `GET /meta` | Meta | the `hub.challenge` handshake |
| `POST /meta` | Meta | a delivery, kept as it came (403 without a signature header). Only Meta's own networks (AS32934, AS63293, AS54115) use the main queue; anything else waits in a small side lane (50 waiting, 10 a minute from one address), so fake deliveries can't fill the queue |
| `GET /api/events` | program (key) | what waits, oldest first, 200 at a time |
| `POST /api/events/done` | program (key) | `{ids}` — kept there, so deleted here |
| `PUT /api/config` | program (key) | `{verify_token}` |
| `GET /api/ping` | program (key) | alive, and how many wait |
| `GET /connect?app=&config=` | the owner | Meta's Embedded Signup for a number already on the WhatsApp Business app; shows the account and number ids to copy (both ids in the address are public) |

Tests: `node test/worker.test.mjs`.
