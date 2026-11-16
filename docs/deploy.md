# Putting Privileged online (Fly.io)

The online version is the same app as on your laptop, run with `HOSTED=true` (D-052, D-056). Only people whose email you add can get in. Each gets their own account with a password they choose, and the role you give them (attorney or employee). Each person's chats and privilege log are private to them. Every sign-up, sign-in, failed attempt and sign-out is logged.

Expect about **$2–4 a month** for the server (one small machine with 512 MB and a 1 GB disk; it sleeps when nobody is using it). Claude usage comes on top: about **5–10 cents per two-minute walkthrough**.

## Before going live

- [ ] **Anthropic's terms (CLAUDE.md, fail-safe rules, `TODO(verify)`).** Read the current Commercial Terms and data-retention policy, and record the clauses you rely on in `docs/decisions.md`. The demo content is synthetic, but a public demo is the moment to have this on record.
- [ ] **A spend limit on the key.** In the [Anthropic Console](https://console.anthropic.com), set a monthly limit on the workspace the key belongs to ($10–20 is plenty). Then even a misused account can't run up your bill. Ideally create a separate key just for this deployment, so you can revoke it without touching anything else.

## One-time setup

You need to do these steps yourself: they involve your Fly account, a payment card, and your API key. Claude never handles the key.

1. **Install the Fly command line** and sign up (or log in). Fly asks for a card.

   ```bash
   brew install flyctl
   ```

   ```bash
   fly auth signup
   ```

2. **Choose the name.** The app name becomes the URL: `privileged-demo` → `https://privileged-demo.fly.dev`. It's set in `fly.toml` (`app = "…"`). Create the app; Fly says if the name is taken.

   ```bash
   fly apps create privileged-demo
   ```

3. **Create the disk** that holds the database (accounts, chats, taint, the privilege log, the sign-in log). Use the same region as `primary_region` in `fly.toml`.

   ```bash
   fly volumes create data --size 1 --region iad
   ```

4. **Set the secrets.** These live encrypted on Fly, never in the code or the image. Type the key yourself at the prompt so it doesn't land in your shell history:

   ```bash
   read -s "KEY?Anthropic API key: " && fly secrets set ANTHROPIC_API_KEY="$KEY" && unset KEY
   ```

   If you chose a different app name in step 2, also change `PUBLIC_URL` in `fly.toml` to match; it's the address the sign-up links point to.

5. **Deploy.**

   ```bash
   fly deploy
   ```

   Open `https://privileged-demo.fly.dev`. You should see the sign-in page.

6. **Add yourself first**, as an attorney, then open the link it prints and choose your password:

   ```bash
   fly ssh console -C "python -m app.accounts add you@example.com 'Your Name' attorney"
   ```

## Adding people

Add each email with a name and a role, `attorney` or `employee`:

```bash
fly ssh console -C "python -m app.accounts add pat@example.com 'Pat Lee' employee"
```

It prints a sign-up link that works once and lasts 7 days. Send it to them yourself, privately (a direct email or message, not a public channel). Having the link is what proves the email is theirs. They open it, see their email, choose a password of at least 12 characters, and they're in. After that they sign in at the site with email and password; a sign-in lasts 14 days on that browser.

An attorney can confirm counsel direction, release chats, and decide the "Ask a lawyer" requests that employees send. An employee sees the employee side. Everyone is only themselves: nobody can switch into another account or into the fictional demo people.

**See who has an account**, their role, and when each was last seen:

```bash
fly ssh console -C "python -m app.accounts list"
```

**See the sign-in log** (everyone, or one person):

```bash
fly ssh console -C "python -m app.accounts log"
```

```bash
fly ssh console -C "python -m app.accounts log pat@example.com"
```

**Forgotten password, or a link that expired:** make a new link. Any older link stops working. Using it sets a new password and signs them out everywhere else.

```bash
fly ssh console -C "python -m app.accounts link pat@example.com"
```

**Change a role** (takes effect on their next click):

```bash
fly ssh console -C "python -m app.accounts role pat@example.com attorney"
```

**Remove access** (at once, on every browser they used; `enable` undoes it):

```bash
fly ssh console -C "python -m app.accounts disable pat@example.com"
```

## Updating

After committing changes, run `fly deploy` again. The disk, and so the accounts, chats and logs, survive a deploy.

## A custom domain (optional)

If you buy a domain (about $10–15 a year), point it at the app:

```bash
fly certs add privileged.example.com
```

Fly prints the DNS records to add at your registrar, and issues the HTTPS certificate itself.

## What's different online

| | On your laptop | Online |
|---|---|---|
| Who can open it | Anyone at this computer | Only people whose email you added, with their own password |
| Who you are | Tom Becker by default; switch to anyone on the demo roster with the shared password | Only yourself, with the role you were given |
| Chats, privilege log | Shared by everyone using the app | Private to each account |
| Ask a lawyer | Goes to the demo attorneys | Goes to the people with attorney accounts |
| API key | In `.env`, changeable in the AI models dialog | A Fly secret; the dialog can't change it, and not even its last four characters reach the browser |
| AI models dialog, adding people | Attorneys can change them | Refused: managed on the server |
| Ollama models | Found by the server on this computer | Each visitor can opt in to their own, on their computer; the browser talks to them, the server never does |
| API docs pages (`/docs`) | Available | Off |
| Cookies | HttpOnly | HttpOnly and HTTPS-only |
| Requests per person | Unlimited | 60 checks and 20 sends a minute |
| Wrong passwords | — | 10 a minute per address and per email, then a pause |
| Sign-in log | — | Every sign-up, sign-in, failure and sign-out, with time and address |

The server also refuses to start online if any setting would be unsafe there: the test-only `AUTH_MODE=header`, demo mode (its one-call reset), the raw-text debug log, or a local classifier.

## Using models on your own computer

Online, a visitor can use the Ollama models installed on their own computer. It's off until they switch it on in **AI models → Ollama → Use models on this computer**, and the choice is remembered only in that browser.

How it works: the page asks `http://localhost:11434` (the visitor's Ollama) for its models, and those appear in the picker under "On your computer (Ollama)". When one is chosen, the server still runs the privilege check and decides the light. If the send is allowed, the server returns the prompt; the page sends it to the visitor's Ollama and posts the answer back so the chat and its taint stay complete. The server never connects to anyone's computer, and it never accepts a light or scores from the browser.

What a visitor has to do once:

1. Install and open Ollama, and download a model (for example `ollama pull llama3.2`).
2. Let the site talk to Ollama. Ollama only answers web pages it's told to trust. On a Mac: `launchctl setenv OLLAMA_ORIGINS https://<your-app>.fly.dev`, then quit and reopen Ollama. On Windows or Linux, set the `OLLAMA_ORIGINS` environment variable to the same address and restart Ollama. Use the site's exact address, never `*`, which would let any website use their models.
3. In Chrome or Edge, choose **Allow** when the browser asks to let the site access devices on the local network. Firefox doesn't ask. **Safari isn't supported**: it doesn't let an https site reach `http://localhost`.

If the models don't appear, the dialog shows these steps and a **Check again** button.

## If something goes wrong

- **Logs:** `fly logs`.
- **"Not safe to run online"** in the logs: the message names the setting to fix.
- **First load after a quiet spell is slow:** the machine was asleep. It wakes in a second or two; reload.
- **Turn it off entirely:** `fly scale count 0` stops the machine (the disk is kept; you pay a few cents a month for it). `fly scale count 1` brings it back.
