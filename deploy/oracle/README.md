# Deploying Mero Sahara on Oracle Cloud (free) with a free domain

Everything runs on **one Oracle "Always Free" Arm server**, under **one domain** — below, the free **`merosahara.duckdns.org`** (swap in your own name everywhere):

```
https://merosahara.duckdns.org/            → web dashboard (staff)
https://$DOMAIN/api/v1/    → backend API (mobile app + dashboard)
https://merosahara.duckdns.org/merosahara/ → uploaded photos & documents (MinIO)

browser / phone ──HTTPS──► host nginx (Let's Encrypt) ──► Docker: nginx → Django (uWSGI)
                                                                  ├─ PostGIS   ├─ Redis
                                                                  ├─ MinIO     ├─ Celery worker (push, reminders)
                                                                  └─ Celery beat (every-minute jobs)
```

Files in this folder:

| File | Runs where | What it does |
|---|---|---|
| `server-setup.sh` | server, once | Docker, nginx, Certbot, firewall, swap, folders |
| `nginx-merosahara.conf` | server | Host nginx site (HTTPS added by Certbot) |
| `docker-compose.oracle.yml` | server | Arm-compatible PostGIS, Firebase key mount, localhost-only nginx |
| `env.oracle.sample` | server | Production `.env` template (domain filled in from `DOMAIN`) |
| `deploy-backend.sh` | your laptop | Upload code, build, start, migrate, seed catalog |
| `deploy-frontend.sh` | your laptop | Build the dashboard and upload it |
| `backup.sh` | server, nightly | Database dump + uploaded files, keeps 14 days |

The domain is never hard-coded: every script takes `DOMAIN=...`. Set it once in your shell:

```bash
export DOMAIN=merosahara.duckdns.org      # or merosahara.com.np later
export SERVER=ubuntu@<PUBLIC_IP>          # after step 2
```

---

## 1. Get a free domain (DuckDNS) — 2 minutes

1. Go to **https://www.duckdns.org** and sign in with Google or GitHub.
2. Type `merosahara` (or any free name) in *sub domain* → **add domain**. You now own `merosahara.duckdns.org`.
3. Leave the IP for now — you paste the server's IP in step 4.

That's all: free, no documents, free HTTPS works. Keep the DuckDNS **token** (top of the page) private.

> **Later: your own domain.** `merosahara.com.np` is free for Nepali citizens / registered organisations at https://register.com.np (documents + 1–3 days approval; use Cloudflare's free DNS for the nameservers). To switch: point it at the same IP, run Certbot for it, change `DOMAIN`/`ALLOWED_HOSTS`/the URLs in the server's `.env` and the nginx `server_name`, and rebuild the app with the new `API_BASE`.

## 2. Create the Oracle server — free

1. Sign up at **https://signup.oracle.com** (a card is needed for identity verification; Always Free resources are not charged). Pick a **home region** near Nepal — *India West (Mumbai)* or *India South (Hyderabad)*. It cannot be changed later.
2. Console → **Compute → Instances → Create instance**
   - **Image:** Canonical **Ubuntu 24.04** (the aarch64 one is chosen automatically for Arm).
   - **Shape:** *Ampere* → **VM.Standard.A1.Flex**, **4 OCPU, 24 GB RAM** (the whole free allowance). 2 OCPU / 12 GB also works.
   - **Networking:** keep the default new VCN, **Assign a public IPv4 address: yes**.
   - **SSH keys:** *Upload public key* → your `~/.ssh/id_ed25519.pub` (create one with `ssh-keygen -t ed25519` if you have none).
   - **Boot volume:** set **100 GB** (free up to 200 GB total).
   - *Create*. If it says **"Out of capacity"**, try another *Availability domain*, a smaller shape, or again in a few hours.
3. **Keep the IP fixed:** Instance → *Attached VNICs* → VNIC → *IPv4 addresses* → edit → **Reserved public IP** (one is free).
4. **Open ports 80 and 443:** Instance → *Subnet* → *Security Lists* → *Default* → **Add Ingress Rules**:
   source `0.0.0.0/0`, TCP, destination port **80**; and the same for **443**.
5. Test: `ssh ubuntu@<PUBLIC_IP>`

> Tip: idle Always-Free instances can be reclaimed. Upgrading the account to *Pay As You Go* stops that and still costs nothing as long as you stay within the free limits — set a budget alert to be safe.

## 3. Prepare the server (once)

From the backend repo on your laptop:

```bash
export SERVER=ubuntu@<PUBLIC_IP>
scp deploy/oracle/server-setup.sh deploy/oracle/nginx-merosahara.conf $SERVER:~
ssh $SERVER "DOMAIN=$DOMAIN bash server-setup.sh"
```

Then log out and back in once (`ssh $SERVER exit`) so Docker works without `sudo`.
`http://<PUBLIC_IP>` should now show "Coming soon".

## 4. Point the domain at the server

On **duckdns.org**, next to `merosahara`, put the server's **public IP** in *current ip* → **update ip**.

Check from your laptop: `dig +short $DOMAIN` → your IP (usually within a minute).

## 5. HTTPS (free, Let's Encrypt)

```bash
ssh $SERVER
sudo certbot --nginx -d merosahara.duckdns.org --redirect \
     -m your-email@example.com --agree-tos
```

Certificates renew automatically. `https://merosahara.duckdns.org` now shows "Coming soon" with a padlock.

## 6. Deploy the backend

```bash
deploy/oracle/deploy-backend.sh
```

The **first** run stops and creates `/srv/merosahara/backend/.env` from the template. Fill it in:

```bash
ssh $SERVER
openssl rand -base64 48 | tr -d '/+=' | cut -c1-50   # run 3× → SECRET_KEY, POSTGRES_PASSWORD, MINIO password
nano /srv/merosahara/backend/.env
```

Replace every `CHANGE-ME`: `SECRET_KEY`, `POSTGRES_PASSWORD`, `MINIO_ROOT_PASSWORD` **and** `MINIO_SECRET_KEY` (same value), and the email settings (for Gmail: an *App password* from your Google account → Security). Then run the deploy again — the first build takes ~10 minutes on the Arm server.

It uploads the Firebase key (`secrets/firebase-service-account.json`) automatically, runs migrations and seeds the catalog.

Check: `curl https://$DOMAIN/health/ready/` → `{"status":"ready", ...}`

## 7. Create your staff login

```bash
ssh $SERVER
cd /srv/merosahara/backend
docker compose -f docker-compose.yml -f deploy/oracle/docker-compose.oracle.yml \
  exec web python manage.py create_staff --email you@example.com --name "Your Name" --role "Super Administrator"
```

It prompts for a password.

## 8. Deploy the web dashboard

```bash
deploy/oracle/deploy-frontend.sh
```

Open **https://merosahara.duckdns.org** and sign in. Then, in the dashboard:
- **Service catalog → Services → Rates:** set an hourly rate for each service (needed for suggested prices and quotes).
- **Platform settings:** tax, invoice due days, max assistant price increase.

## 9. Build the mobile app for production

```bash
cd ../mero-sahara-mobile
flutter build apk --release --dart-define=API_BASE=https://$DOMAIN
# → build/app/outputs/flutter-apk/app-release.apk
```

Share that APK for testing (install with `adb install` or send the file). Push notifications use the same Firebase project — nothing to change.

For Google Play you will additionally need your own signing key (the release build is currently signed with the debug key) — see https://docs.flutter.dev/deployment/android#sign-the-app.

## 10. Backups

On the server, once:

```bash
chmod +x /srv/merosahara/backend/deploy/oracle/backup.sh
(crontab -l 2>/dev/null; echo '30 2 * * * /srv/merosahara/backend/deploy/oracle/backup.sh >> /srv/merosahara/backups/backup.log 2>&1') | crontab -
```

Backups land in `/srv/merosahara/backups` (same disk!). Copy them off the server regularly, e.g. from your laptop:
`rsync -az $SERVER:/srv/merosahara/backups/ ~/merosahara-backups/`

Restore a database dump: `docker compose ... exec -T db pg_restore -U merosahara -d merosahara --clean < db-YYYY-MM-DD-HHMM.dump`

---

## Updating

Same commands as the first time — they are safe to repeat:

```bash
deploy/oracle/deploy-backend.sh     # backend changes (migrations run automatically)
deploy/oracle/deploy-frontend.sh    # dashboard changes
```

## Useful commands (on the server)

```bash
cd /srv/merosahara/backend
alias dc='docker compose -f docker-compose.yml -f deploy/oracle/docker-compose.oracle.yml'
dc ps                      # what's running
dc logs -f web             # API logs   (also /srv/merosahara/backend/logs/uwsgi.log)
dc logs -f worker          # push notifications & reminders
dc exec web python manage.py shell
dc restart web worker beat
```

MinIO console (files admin), over an SSH tunnel only:
`ssh -L 9090:127.0.0.1:8883 $SERVER` → open `http://localhost:9090/console/`

## Troubleshooting

| Symptom | Fix |
|---|---|
| Browser can't reach the IP at all | Security List rules (step 2.4) **and** VM firewall (`server-setup.sh` opens it; check `sudo iptables -L INPUT -n --line-numbers`) |
| Certbot fails | DNS not pointing yet (`dig +short $DOMAIN` must show the server IP) |
| 502 Bad Gateway | Backend not up: `dc ps`, `dc logs web` |
| Photos/documents fail with *SignatureDoesNotMatch* | `MINIO_PUBLIC_ENDPOINT` must be exactly `https://<your domain>` |
| No push notifications | Firebase key missing in `/srv/merosahara/backend/secrets/`; check `dc logs worker` |
| "Out of capacity" creating the VM | Other availability domain / smaller shape / retry later |

## Before real users: still to decide

- **SMS for OTP codes.** `SMS_BACKEND=console` only writes codes to the log, so phone-number sign-up verification won't reach users. Pick an SMS provider in Nepal (e.g. Sparrow SMS, Aakash SMS) — it's a ~15-line class in `apps/notifications/channels.py`.
- **Email** must be configured (password reset, email OTP).
- **Map tiles:** the apps use OpenStreetMap's free tile/geocoding servers, whose policy doesn't allow production app traffic. Switch to a provider (e.g. MapTiler or Stadia free tiers) before launch.
- **Android signing key** for Play Store (step 9).
- Optional hardening: `ALLOWED_SUPERUSER_IPS` in `.env`, HSTS header in the nginx file once HTTPS is stable.
