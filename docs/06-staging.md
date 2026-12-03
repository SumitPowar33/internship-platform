# 06 · Staging (prepared 3 Dec 2026, not deployed)

Staging is a private copy of InternForge on a real server at `https://staging.internforge.in`, so Sumit
and a few testers can use it on their phones (including AR in the Concept Lab) before launch.

**Nothing here is deployed until Sumit approves it.** It needs money (a server and the domain),
which only Sumit can pay for.

## What Sumit needs to do (once)
1. **Buy the domain** `internforge.in`.
2. **Rent one small Linux server** (Ubuntu 24.04, 2 GB RAM, 1–2 vCPU, ~40 GB disk). Any provider
   with an Indian or Singapore region works; expect roughly ₹500–1,500 a month (check current prices).
   A free option is a free-tier platform (for example Render, used for the earlier project), but free
   databases there expire or sleep, so it suits a short demo, not testers.
3. **DNS**: add an `A` record `staging.internforge.in` → the server's IP address.
4. **Access**: give the deploy session an SSH key login for a non-root user with Docker rights,
   or run the steps below yourself.

## Deploy steps (on the server)
```bash
# 1. Docker
curl -fsSL https://get.docker.com | sh && sudo usermod -aG docker $USER   # log out and in again

# 2. Code
git clone https://github.com/SumitPowar33/internship-platform /opt/internforge
cd /opt/internforge && git checkout dev

# 3. Settings
cp deploy/.env.staging.example deploy/.env.staging
nano deploy/.env.staging          # fill every value; instructions are in the file

# 4. Start (first time also adds starter content)
./deploy/deploy.sh --seed

# 5. Daily backup at 03:15
(crontab -l 2>/dev/null; echo "15 3 * * * /opt/internforge/deploy/backup.sh >> /var/log/internforge-backup.log 2>&1") | crontab -
```
Firewall: allow only 22 (SSH), 80 and 443. The database has no public port.

## After the first deploy
- Create the first admin: `docker compose --env-file deploy/.env.staging -f deploy/docker-compose.staging.yml exec api python -c "..."`
  is error-prone, so instead sign up normally, then promote that account once:
  `docker compose ... exec db psql -U intern -d internship -c "UPDATE users SET role='admin' WHERE email='YOUR@EMAIL'"`.
- Check: sign up, take the skill test, open a 3D lesson and press **View in AR** on a phone.
- **Prove backups work**: run `./deploy/backup.sh`, then restore it into a scratch copy
  (`./deploy/backup.sh --restore deploy/backups/<file>` on a test server) before inviting testers.

## How staging differs from local
| | Local | Staging |
|---|---|---|
| HTTPS | no | automatic (Caddy, Let's Encrypt) |
| Access | anyone on your laptop | web pages behind a tester password; not indexed by search engines |
| `ENV` | dev (demo users) | staging (no demo users; strong `JWT_SECRET` required) |
| AI | mock | mock until a paid provider is approved |
| Payments | manual | manual |
| Backups | none | daily, 14 kept, restore script |

## Updating staging
`git pull && ./deploy/deploy.sh` (takes a backup first, rebuilds, runs migrations, waits for health).

## Still to do before production (R2)
Production compose without the tester password, Razorpay, legal pages reviewed by a lawyer and a CA,
uptime monitoring, off-server backup copies, refresh tokens in httpOnly cookies, and the login rate
limiter moved out of memory if more than one API process runs.
