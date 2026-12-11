# Deploying KlipShort AI

The repository contains the working application and a validated Render blueprint.
Creating hosted resources can incur charges. No paid service is provisioned by
running the tests or building the frontend. Existing local secret files and
`start-local.bat` are preserved.

## Required owner setup

- A hosting account with enough CPU/RAM for Whisper and FFmpeg, or an always-on
  computer with a stable HTTPS tunnel. Keep API, worker and Redis available.
- The final public frontend domain and a stable backend HTTPS domain.
- Existing Firebase Admin and R2 credentials, entered privately in host settings.
- A real business/merchant name, a monitored support email and approved INR prices.
- A Razorpay merchant account: test keys first, KYC and live activation before
  accepting real payments. Do not send keys, passwords or OTPs in chat.

## Render

1. Push this repository to GitHub and open Render → New → Blueprint. Select the
   repository and root `render.yaml`. Review the cost estimate before creating it.
2. The blueprint defines an API web service, a single-concurrency media worker,
   private Key Value/Redis with `noeviction`, and a daily retention/refund-recovery
   cron. It uses `backend/Dockerfile` and `start-service.sh`. All services must use
   the same region and Firebase/R2 project.
3. Fill the prompted Firebase/R2 values privately. The worker and cron reference
   the API's values. Preserve a Firebase private key's real newlines or escaped
   `\n` characters; the initializer supports either form.
4. Set `ALLOWED_ORIGINS=https://YOUR-FRONTEND-DOMAIN` on the API, comma-separated
   for multiple explicitly trusted domains. Do not use `*`. The code normalizes
   a trailing slash. An API service does not load Whisper into memory; the worker
   does. The supplied worker allocation is a starting point, not a load guarantee.
5. Wait for the API, Redis and worker to be ready. `/health` must report Redis and
   Firebase connected. Check worker logs for `ready` and confirm queued jobs leave
   the queue. A web-service deployment alone does not start Celery.
6. Run `python scripts/configure_lifecycle.py --apply` from a configured backend
   environment once. It merges seven-day input/output expiration and incomplete
   multipart cleanup while preserving unrelated bucket rules. This has already
   been applied and read back on the currently configured bucket.
7. Add billing variables below only after test checkout passes. Deploying this
   blueprint does not automatically enable paid purchases.

Render's free web tier does not include a free background worker. Treat the
blueprint as a paid option; do not select it assuming the full stack is free.
See [Render Blueprints](https://render.com/docs/blueprint-spec) and
[free-tier limitations](https://render.com/docs/free).

## Railway

1. Create a project and add Redis plus three services from this GitHub repository.
2. For each code service choose root directory `backend` and the Dockerfile builder.
   The Dockerfile's command starts `start-service.sh`.
3. Set `SERVICE_ROLE=api`, `worker`, and `beat` on the respective services. Set
   `CELERY_CONCURRENCY=1` and `WHISPER_MODEL=base` on the worker. Only one beat
   scheduler should run. No public domain is needed for worker or beat.
4. Give all three the same private Redis connection URL as `REDIS_URL`, and the
   same Firebase and R2 variables. Configure Redis persistence and `noeviction`.
5. Generate a public HTTPS domain for the API and set its `ALLOWED_ORIGINS`.
   Choose resource limits based on the measured media workload and your budget.
6. Complete Vercel, Firebase and payment setup below.

Railway now recommends its project-level IaC flow; legacy `railway.json` files
are not a new-project deployment solution. These Docker services can be created
through its dashboard without an obsolete config file. See
[Railway IaC](https://docs.railway.com/infrastructure-as-code).

## Existing PC / self-hosting

`start-local.bat --check` verifies the existing Windows setup; the normal launcher
opens Redis, API, worker and frontend. Keep the computer awake while processing.
For a Linux/Docker host, `docker compose up -d --build` uses `compose.yaml` and
the existing `backend/.env` without copying it into the image. Pass the intended
production origin through the environment when deploying.

A stable named Cloudflare Tunnel can expose a local API without opening an
inbound router port. It still requires the computer, internet and tunnel process
to stay up. Temporary Quick Tunnels change URL and have no uptime guarantee, so
they are for demos rather than paid availability. Large uploads are also subject
to the tunnel/provider request-size and timeout limits; the app's 2 GB limit is
not a promise that every proxy accepts 2 GB requests.
[Cloudflare tunnel setup](https://developers.cloudflare.com/tunnel/get-started/).

## Vercel and Firebase

Check the current team plan before accepting paid customers: Vercel's Hobby
terms restrict it to personal/non-commercial use. This repository does not
change or purchase your Vercel plan. If it is Hobby, choose a commercial-eligible
host/plan before monetizing. See [Vercel terms](https://vercel.com/legal/terms).

1. Keep the linked frontend root as `frontend` and existing Vercel repo integration.
2. Set `NEXT_PUBLIC_API_URL=https://YOUR-BACKEND-DOMAIN` with no `/api/v1` suffix.
   Also retain the existing `NEXT_PUBLIC_FIREBASE_*` values. Never put Firebase
   Admin keys or Razorpay secrets in frontend variables.
3. Set `NEXT_PUBLIC_SUPPORT_EMAIL` and `NEXT_PUBLIC_BUSINESS_NAME` to real public
   merchant details, matching the backend `SUPPORT_EMAIL` and `BUSINESS_NAME`.
4. Redeploy: `NEXT_PUBLIC_*` values are compiled into the build. An environment
   edit alone does not update an already built frontend.
5. In Firebase Authentication, add the exact production frontend domain to
   Authorized Domains. Enable Email/Password and Google. Phone sign-in also needs
   its provider/SMS-region/billing setup and reCAPTCHA-compatible domains. Use
   Firebase test phone numbers before sending chargeable SMS.
6. Publish the existing Firestore rules. Payment collections remain server-only
   under their default deny rule. Add the declared composite index
   `jobs: userId ASC, createdAt DESC` from `infrastructure/firebase-rules/firestore.indexes.json`.
   `python scripts/configure_indexes.py --apply` adds it if the service account
   has index-creation permission. The current service account can inspect indexes
   but creation returned HTTP 403; the project owner can add it in Firebase Console.
   The dashboard already has an ownership-scoped fallback that sorts locally when
   this index is missing. The index limits reads as account histories grow.
7. Check `/about`, `/pricing`, `/terms`, `/privacy`, `/refunds`, `/support`, sign-in, upload, all clip
   previews/downloads, retained-source retry and a fresh preview-link refresh.

## Optional lower-cost commercial frontend: Netlify

Netlify currently allows commercial projects on its Free plan within its usage
credits. This is a frontend option; it does not run the long media pipeline.
The included `netlify.toml` selects base `frontend`, `npm run build`, `.next`
output and Node 22. Netlify's maintained Next.js adapter supports this version.

1. Connect the existing GitHub repository in your Netlify account and import the
   configuration. No paid plan is selected by this file.
2. Set the same `NEXT_PUBLIC_FIREBASE_*`, `NEXT_PUBLIC_API_URL`,
   `NEXT_PUBLIC_SUPPORT_EMAIL` and `NEXT_PUBLIC_BUSINESS_NAME` build variables.
3. Add the resulting frontend domain to Firebase Authorized Domains and backend
   `ALLOWED_ORIGINS`; redeploy the frontend after changing build variables.
4. Keep the worker/API on your chosen host or PC. Review Netlify's current usage
   credit limits before launch. No Netlify account or site has been provisioned
   automatically by this work.

References: [commercial use](https://www.netlify.com/solutions/web-applications/)
and [Next.js deployment](https://docs.netlify.com/build/frameworks/framework-setup-guides/nextjs/overview/).

## Billing: test mode, then live mode

1. Follow `backend/billing.env.example`; it contains no actual keys or approved
   pricing. Choose final credit-pack prices. `amount` is integer INR paise.
2. On the API set `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`,
   `RAZORPAY_WEBHOOK_SECRET`, `CREDIT_PACKS_JSON`, `SUPPORT_EMAIL`, `BUSINESS_NAME`
   and `PAYMENTS_ENABLED=true`. Leave `PAYMENTS_LIVE_ENABLED=false` during tests.
3. In Razorpay configure automatic capture and the webhook URL
   `https://YOUR-BACKEND-DOMAIN/api/v1/billing/webhook`. Subscribe to
   `payment.captured`, `order.paid`, and `refund.processed`. Configure the same
   webhook secret on the API. Never use the API key secret as the webhook secret.
4. Use test-mode Checkout from the dashboard. Verify a success, cancellation,
   failed payment, closed-tab recovery, repeated webhook and a provider refund.
   Only a captured payment matching the stored owner/order/amount/currency earns
   credits; frontend success alone never grants credits.
5. A pack grants finite credits and watermark-free exports. It does not set the
   old `isPaid` flag, which means unlimited access in this application. One credit
   covers one accepted upload and up to three usable clips. Refunds reconcile
   against the same ledger without duplicate grants or reversals.
6. Complete Razorpay KYC/website activation, publish your real support/merchant
   details and approve pricing. Replace test keys with live keys, configure a live
   webhook secret, then explicitly set `PAYMENTS_LIVE_ENABLED=true`. Do not switch
   modes while test orders still need reconciliation. No live debit is made by
   automated repository tests.
7. Run `python scripts/check_production.py` in the hosted API environment. A green
   configuration report is followed by an actual public checkout/upload test;
   it does not replace that test. Check provider fees, compute/storage/SMS costs
   and expected clip usage before fixing commercial prices.

Reference: [Razorpay Standard Checkout](https://razorpay.com/docs/payments/payment-gateway/web-integration/standard/integration-steps/).

## Verification commands

From the repository root in PowerShell:

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
.\backend\venv\Scripts\python.exe -m unittest discover -s backend\tests -v
node --test frontend/tests/*.test.cjs
$env:NEXT_BUILD_DIR = '.next-verification'
npm --prefix frontend run build
.\backend\venv\Scripts\python.exe -m pip check
.\start-local.bat --check
```

Native FFmpeg tests cover complete packets, corrupt payload rejection, 25 fps
timing, full-width chart edges, Unicode ASS and the music/caption stages.
Cloud, SMS and merchant calls are not made by unit tests. An opt-in disposable
Firebase/R2/Celery run is available in `backend/scripts/verify_live_pipeline.py`;
it requires its own worker on local Redis database 13 and a valid spoken fixture.
Run `--cleanup` after `--keep-for-browser` to remove only that disposable account
and its test objects. Do not commit generated credentials or media from `tmp/`.
