# Production deployment: Hostinger VPS + RunPod GPU, deployed from GitHub

```
GitHub (push to main)
   |  GitHub Actions builds the backend and frontend images -> ghcr.io/<owner>/tsheet-backend, tsheet-frontend
   |  then SSHes into the VPS and runs deploy/scripts/update.sh
   v
Hostinger VPS (Docker)                                                        RunPod GPU
  Caddy (HTTPS) -> nginx (React app, /api proxy) -> FastAPI (4 workers) ---HTTPS--> vLLM: chat model (:8000)
                                                      |-> MySQL 8                          embedding model (:8001)
                                                      '-> Milvus
  nightly backup of MySQL + uploads -> deploy/backups
```
Voice dictation uses a hosted speech-to-text API (Gemini or ElevenLabs), not the GPU.

**Repository layout expected** (one repo): `backend/  frontend/  deploy/  .github/`. If your backend and frontend are
separate repos, keep `deploy/` and `.github/` in one of them and change the `context:` paths in
`.github/workflows/deploy.yml`.

**VPS size:** Hostinger **KVM 4** (4 vCPU, 16 GB RAM, 200 GB NVMe) for about 100 users / 20+ concurrent. KVM 2 (8 GB) works for a
pilot with `BACKEND_WORKERS=2`, `BACKEND_MEM=2g`, `MYSQL_MEM=3g`, `MILVUS_MEM=2g`. Choose Ubuntu 24.04 (plain OS, no panel)
and switch on Hostinger's weekly backups/snapshots as a second safety net.

---
## 1. One-time: the VPS

1. In hPanel create the VPS (Ubuntu 24.04), add your SSH key, note the IP.
2. DNS: an **A record** `tsheet.yourcompany.com -> <VPS IP>` (no proxying that blocks 80/443 while the first certificate is issued).
3. SSH in as root and run the setup script (installs Docker, creates the `deploy` user, firewall 22/80/443, fail2ban, auto security updates, swap):
   ```bash
   sudo bash deploy/scripts/server-setup.sh git@github.com:<owner>/<repo>.git
   ```
   It prints a **deploy key**: add it in GitHub -> repo -> Settings -> Deploy keys (read-only) when asked. The repo is cloned to `/opt/tsheet`.
   (If you can't fetch the script first, copy the file's contents into a new file on the server.)
4. Create the SSH key GitHub Actions will use to reach the server (on your own machine):
   ```bash
   ssh-keygen -t ed25519 -f tsheet_ci -N "" -C github-actions
   ssh-copy-id -i tsheet_ci.pub deploy@<VPS IP>        # or append the .pub to /home/deploy/.ssh/authorized_keys
   ```
   Keep `tsheet_ci` (private) for the GitHub secret below; delete it from your machine afterwards.
5. Hardening, once key login works: `PasswordAuthentication no` and `PermitRootLogin prohibit-password` in `/etc/ssh/sshd_config`, then `systemctl restart ssh`.

## 2. One-time: GitHub

Repo -> Settings -> Secrets and variables -> Actions -> **New repository secret**:

| Secret | Value |
|---|---|
| `VPS_HOST` | VPS IP or hostname |
| `VPS_USER` | `deploy` |
| `VPS_SSH_KEY` | contents of the private key `tsheet_ci` |
| `VPS_PORT` | only if SSH is not on 22 |

Create an **Environment** named `production` (Settings -> Environments); add yourself as a required reviewer if you want to
click "approve" before each deploy. Settings -> Actions -> General -> Workflow permissions: **Read and write**.

Push to `main` once so the first images are built (Actions tab). Then in GitHub -> Packages, either make
`tsheet-backend` and `tsheet-frontend` **public** (they contain no secrets) or keep them private and run
`docker login ghcr.io` on the VPS as `deploy` with a personal access token that has `read:packages`.

## 3. One-time: the GPU (RunPod)
Follow [runpod/README.md](runpod/README.md). You will end up with four values for the next step
(`AI_LLM_BASE_URL`, `AI_EMBED_BASE_URL` and the key). You can start without AI and add it later; everything else works.

## 4. First start (on the VPS, as `deploy`)

```bash
cd /opt/tsheet/deploy
cp .env.prod.example .env
nano .env                       # DOMAIN, GHCR_OWNER, passwords, secrets (openssl rand -hex 32), superuser, AI urls, Razorpay LIVE keys
chmod 600 .env
bash ./scripts/bootstrap.sh          # pulls images, creates the schema + first superuser, starts everything
```
Open `https://<DOMAIN>` and sign in as `INIT_SUPERUSER_EMAIL`. Plans, prices and the feature catalogue are loaded by `bootstrap.sh` (`scripts/seed.sh`; prices come from
`backend/scripts/set_pricing.py` - edit that file and run `bash ./scripts/seed.sh` again to change them). Then create the first organization, register licenses, and check **AI powered Search** by uploading a small document.
`ACTIVATION_CODE_SECRET` must match whatever signs your activation codes.

## 5. Every release
Merge to `main`. GitHub Actions builds, then runs `update.sh` on the server, which:
1. dumps the database to `backups/pre-update-<time>.sql.gz`,
2. pulls the new images,
3. runs any migration listed in `migrations.order` that has not run yet,
4. restarts, waits for the health checks, and **rolls back to the previous version automatically** if they fail.

When you add a `scripts/migrate_*.py` to the backend, append its module name (e.g. `migrate_bill_code_owner`) to
`deploy/migrations.order` in the same commit. A fresh install already has the newest schema and skips them.
Manual deploy or rollback: `TSHEET_TAG=<12-char commit> bash ./scripts/update.sh` (tags are shown in the Actions run and `docker images`).

## 6. Backups and restore
* Nightly (01:30 IST by default) the `backup` container writes `backups/tsheet-<date>.sql.gz` and `uploads-<date>.tar.gz`, keeping 14 days.
* **Copy `deploy/backups` off the server** daily: e.g. `rclone sync /opt/tsheet/deploy/backups remote:tsheet-backups` from a cron job
  (Google Drive, S3, Backblaze), plus Hostinger snapshots. A backup on the same disk is not a backup.
* Now: `bash ./scripts/backup-now.sh`   Restore: `bash ./scripts/restore.sh backups/tsheet-<date>.sql.gz [backups/uploads-<date>.tar.gz]`.
* **Test a restore** on a spare machine before you need it. After a restore, re-index documents in AI powered Search (vectors live in Milvus, not in the dump; or snapshot the `milvus_data` volume).

## 7. Day to day
| Task | Command (in `/opt/tsheet/deploy`) |
|---|---|
| Status | `docker compose -f docker-compose.prod.yml ps` |
| Logs | `bash ./scripts/logs.sh backend` (or `mysql`, `milvus`, `caddy`) |
| Restart the API | `docker compose -f docker-compose.prod.yml restart backend` |
| Disk | `df -h`, `docker system df` (keep under 80%) |
| Slow queries | `docker compose -f docker-compose.prod.yml exec mysql sh -c 'tail -50 /var/lib/mysql/*-slow.log'` |

Set an external uptime monitor on `https://<DOMAIN>/api/v1/health` style endpoint or the home page (UptimeRobot, Better Stack) and a disk-space alert.

## 8. Production checklist
- [ ] `.env` is `chmod 600`, not in git; all `change-me` values replaced; `ACTIVATION_CODE_SECRET` matches the code generator
- [ ] Superuser password is strong and not the repo default
- [ ] Razorpay is on **live** keys and the webhook/callback domain is the real domain
- [ ] SMTP works (send a password-reset mail)
- [ ] Firewall shows only 22/80/443 (`ufw status`); MySQL and Milvus are not published (they are not in the compose file)
- [ ] A backup exists off the server and a restore has been rehearsed
- [ ] GPU pod URL/key set; AI Search answers a question; stop/start behaviour of the pod understood (cost and URL)
- [ ] GitHub environment approval or branch protection on `main`

## 9. Behaviour notes
* **Workers:** one per core. Document-index resume on start now runs in a single worker (previously every worker could re-index the same document).
* **Rate limit:** counted per visitor address and per worker; the backend reads the real address from the proxy headers.
* **If the GPU is off:** Insights falls back to the built-in parser; document search answers and indexing return errors until it is back (indexing resumes on the next start or re-index).
* **Scaling later:** past ~50 concurrent users move MySQL (and Milvus) to their own machines (`MYSQL_HOST`, `RAG_MILVUS_URI`) and run two backends behind a load balancer.
