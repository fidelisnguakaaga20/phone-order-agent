# Deploy to AWS (step by step, from a Windows PC)

This puts the Phone Order Agent on one small AWS server with a free HTTPS address.
Everything is done in the web browser: no SSH keys or extra software needed on Windows.

**What runs on the server:** the app, a PostgreSQL database and Caddy (automatic HTTPS),
all started with Docker by one script.

**Time:** about 20–30 minutes the first time.

---

## Before you start

You need:

- An **AWS account** (https://aws.amazon.com → *Create an AWS Account*). AWS asks for a card
  to verify the account. New accounts usually come with free credits; check the current
  offer on the sign-up page.
- Your **.env values**: Twilio Account SID + Auth Token, Groq (or OpenAI) API key, SMTP details.
- Access to the code: the GitHub repository URL, and a GitHub **personal access token**
  if the repository is private (step 6).

---

## 1. Choose the region

In the AWS Console (https://console.aws.amazon.com), top-right corner, select
**US East (N. Virginia) us-east-1**.
It is close to Twilio's US infrastructure, which keeps call replies fast.

## 2. Launch the server (EC2)

1. Search for **EC2** in the top search bar and open it.
2. Click **Launch instance**.
3. **Name:** `phone-order-agent`
4. **Application and OS Images:** choose **Ubuntu**, then **Ubuntu Server 24.04 LTS**.
5. **Instance type:** `t3.small` (2 GB memory). `t3.micro` also works but is tight.
6. **Key pair:** choose **Proceed without a key pair** (we use the browser terminal).
7. **Network settings → Edit:**
   - Keep **Allow SSH traffic** (set *Source* to **My IP** for safety).
   - Tick **Allow HTTPS traffic from the internet**.
   - Tick **Allow HTTP traffic from the internet** (needed to get the HTTPS certificate).
8. **Configure storage:** 20 GiB.
9. Click **Launch instance**.

## 3. Give the server a fixed address (Elastic IP)

Without this, the address changes every time the server restarts and Twilio would lose it.

1. EC2 menu (left) → **Network & Security → Elastic IPs** → **Allocate Elastic IP address** → **Allocate**.
2. Select the new address → **Actions → Associate Elastic IP address**.
3. **Instance:** choose `phone-order-agent` → **Associate**.
4. Write the address down, e.g. `3.85.12.34`.

## 4. Open the browser terminal

1. EC2 → **Instances** → tick `phone-order-agent` → **Connect** (top).
2. Tab **EC2 Instance Connect** → **Connect**.
3. A black terminal opens in a new tab. All following commands are typed there.

> Tip: paste in this terminal with **Ctrl+Shift+V** (or right-click → Paste).

## 5. Install Git

```bash
sudo apt-get update && sudo apt-get install -y git
```

## 6. Download the code

```bash
git clone https://github.com/<github-user>/phone-order-agent.git
cd phone-order-agent
```

If the repository is **private**, Git asks for a username and password:

- **Username:** your GitHub username
- **Password:** a GitHub **personal access token**, not your password. Create one at
  https://github.com/settings/personal-access-tokens → *Generate new token* →
  *Repository access: Only select repositories* → `phone-order-agent` →
  *Permissions → Contents: Read-only* → *Generate token*. Copy it and paste it as the password.

## 7. Create the settings file

```bash
cp .env.example .env
nano .env
```

Fill in (use the arrow keys to move):

| Setting | Value |
|---|---|
| `DB_PASSWORD` | a long random password (letters and numbers) |
| `DOMAIN`, `PUBLIC_BASE_URL` | **leave empty**: the setup script fills them in |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` | from the Twilio Console |
| `TWILIO_WHATSAPP_FROM` | `+14155238886` for the Sandbox, or your approved WhatsApp sender |
| `GROQ_API_KEY` (or `LLM_PROVIDER=openai` + `OPENAI_API_KEY`) | your AI key |
| `SMTP_*` | the email account that sends confirmed orders to the restaurant |

Save: **Ctrl+O**, **Enter**, then exit: **Ctrl+X**.

## 8. Start everything

```bash
bash deploy/setup-server.sh
```

The first run installs Docker and builds the app (a few minutes). At the end it prints:

```
==> Running: https://3.85.12.34.sslip.io/health

Twilio webhooks:
  WhatsApp (Sandbox settings, 'When a message comes in'): https://3.85.12.34.sslip.io/twilio/whatsapp/incoming
  Voice (phone number, 'A call comes in'):                https://3.85.12.34.sslip.io/twilio/voice/incoming
```

`sslip.io` is a free service that turns the server's IP address into a web address, so you
don't need to buy a domain. Caddy gets a real HTTPS certificate for it automatically.

## 9. Point Twilio at the server

**WhatsApp:** Twilio Console → Messaging → Try it out → Send a WhatsApp message →
**Sandbox settings** → *When a message comes in*: paste the WhatsApp URL, method **POST** → **Save**.

**Phone calls:** Twilio Console → Phone Numbers → Manage → **Active numbers** → click your number →
*Voice Configuration* → *A call comes in*: **Webhook**, paste the Voice URL, **HTTP POST** → **Save configuration**.

## 10. Test

1. WhatsApp: send `hi` to the Sandbox number. The agent answers and takes your order.
2. Phone: call your Twilio number and order by voice. The summary arrives on WhatsApp; reply **YES**.
3. The restaurant email arrives with the order as text and a JSON file.

---

## Everyday commands (in the project folder on the server)

| What | Command |
|---|---|
| See live logs | `sudo docker compose -f docker-compose.prod.yml logs -f app` |
| Restart | `sudo docker compose -f docker-compose.prod.yml restart app` |
| Update to the latest code | `git pull && sudo docker compose -f docker-compose.prod.yml up -d --build` |
| Change settings | `nano .env`, then `sudo docker compose -f docker-compose.prod.yml up -d` |
| Back up the database | `sudo docker compose -f docker-compose.prod.yml exec -T db pg_dump -U postgres phone_order_agent > backup.sql` |
| Stop everything | `sudo docker compose -f docker-compose.prod.yml down` (data is kept) |

## Costs

You pay AWS for the server while it exists (running or stopped storage) and for the Elastic IP.
To avoid charges when you no longer need it: EC2 → Instances → **Terminate** the instance, and
Elastic IPs → **Release** the address. Check current prices on the AWS pricing pages.

## Troubleshooting

- **The script says "Not reachable yet":** check that ports 80 and 443 are open (step 2.7):
  EC2 → Instances → your instance → *Security* tab → security group → *Inbound rules*.
- **WhatsApp gets no answer:** `sudo docker compose -f docker-compose.prod.yml logs app`.
  A `403` means the Twilio Auth Token in `.env` is wrong or the webhook URL differs from `PUBLIC_BASE_URL`.
- **AI errors:** check `GROQ_API_KEY` / `OPENAI_API_KEY` in `.env`, then restart.
