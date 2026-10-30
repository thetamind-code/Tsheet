# Deploying TimeFlow to a Hostinger VPS with Docker

This assumes you already have a Hostinger VPS (any plan with at least
1 vCPU / 2GB RAM is comfortable for this stack) and a domain you can point
at it. Everything below runs over SSH.

## 0. What these files are

Drop these into your existing project so the layout looks like:

```
your-project/
  backend/
    Dockerfile                 <- new
    .dockerignore               <- new
    .env.production.example     <- new (copy to backend/.env, fill in real values)
    app/                        <- your existing backend code
    scripts/                    <- your existing backend code
    requirements.txt            <- your existing backend code
  frontend/
    Dockerfile                  <- new
    .dockerignore                <- new
    nginx.conf                   <- new
    src/                         <- your existing frontend code
    package.json                 <- your existing frontend code
  docker-compose.yml            <- new
  Caddyfile                      <- new
  .env.example                   <- new (copy to .env, fill in real values)
```

Nothing here touches your application code — these are purely the
container/deployment layer.

## 1. Point your domain at the VPS

In Hostinger's (or your registrar's) DNS settings, add an **A record**
pointing your domain/subdomain (e.g. `timeflow.yourdomain.com`) at your
VPS's public IPv4 address. This can take a few minutes to a few hours to
propagate — do this first since it's the longest pole in the tent, and
Caddy (step 5) won't be able to get a certificate until it resolves.

## 2. SSH in and install Docker

```bash
ssh root@your-vps-ip

# Docker's official convenience script (works on Ubuntu/Debian, which
# most Hostinger VPS templates use):
curl -fsSL https://get.docker.com | sh
systemctl enable --now docker

# Compose v2 ships as a Docker plugin already with the script above;
# confirm it's there:
docker compose version
```

## 3. Get your project onto the VPS

Either clone from your own git remote:

```bash
git clone <your-repo-url> /opt/timeflow
cd /opt/timeflow
```

...or upload the project as a zip and unpack it:

```bash
scp your-project.zip root@your-vps-ip:/opt/
ssh root@your-vps-ip "cd /opt && unzip your-project.zip -d timeflow"
```

Either way, copy these Docker files into place inside that project
directory as shown in the layout above.

## 4. Configure environment files

```bash
cd /opt/timeflow
cp .env.example .env
cp backend/.env.production.example backend/.env
```

Edit both:

- **`.env`** (repo root, read by docker-compose): set `DOMAIN` to your
  real domain, and set real MySQL credentials.
- **`backend/.env`**: set the *same* MySQL credentials as above (`MYSQL_USER`/
  `MYSQL_PASSWORD`/`MYSQL_DATABASE`), a real random `JWT_SECRET_KEY`
  (`openssl rand -hex 32`), and `FRONTEND_URL`/`CORS_ORIGINS`/
  `GOOGLE_REDIRECT_URI` to your real `https://your-domain.com` — not
  `localhost`.

**Do not commit either `.env` file** — they hold real secrets. Both are
already covered by the `.gitignore` patterns from the original project;
double-check that.

## 5. Bring it up

```bash
docker compose up -d --build
```

First run builds both images (a few minutes) and starts MySQL, the
backend, the frontend, and Caddy. Caddy will automatically request a
Let's Encrypt certificate for `DOMAIN` the first time it starts — watch
its logs to confirm:

```bash
docker compose logs -f caddy
```

## 6. Initialize the database schema (first time only)

The MySQL container applies `backend/app/db/schema_mysql.sql`
automatically on its very first boot (via `docker-entrypoint-initdb.d`),
so tables already exist. To also seed the demo accounts for a first look
around:

```bash
docker compose exec backend python -m scripts.init_db
```

**Do not run this again once you have real data** — it's meant as a
one-time convenience for demo/staging use; running it a second time
against a database that isn't empty is safe (it checks for existing users
and skips reseeding) — but this project's schema script itself does
`DROP TABLE` + `CREATE TABLE` unconditionally before that check runs,
which would destroy real data. If you want production data isolated from
day one, skip this step entirely and create your first real users through
`/api/v1/auth/register` instead.

## 7. Verify

```bash
curl https://your-domain.com/health          # -> {"status":"ok",...}
```

Then open `https://your-domain.com` in a browser and log in.

## 8. Update Google OAuth for the real domain

In [Google Cloud Console → Credentials](https://console.cloud.google.com/apis/credentials),
on the OAuth client you're using:

- **Authorized JavaScript origins**: add `https://your-domain.com`
- **Authorized redirect URIs**: add `https://your-domain.com/api/v1/auth/google/callback`
  (must match `GOOGLE_REDIRECT_URI` in `backend/.env` exactly)

Keep the old `localhost` entries too if you still develop locally — you
can have any number of registered origins/redirect URIs on one client.

## 9. Firewall

If Hostinger's panel or `ufw` is active, make sure 80 and 443 are open
(and that you didn't leave 8000/3306 published — this compose file
deliberately doesn't publish the backend or MySQL ports to the internet;
only Caddy's 80/443 are exposed):

```bash
ufw allow 80/tcp
ufw allow 443/tcp
ufw allow OpenSSH   # don't lock yourself out
ufw enable
```

## Common operations

```bash
# Logs for one service
docker compose logs -f backend

# Rebuild + restart after a code change
docker compose up -d --build backend
docker compose up -d --build frontend   # remember: frontend needs a
                                         # rebuild (not just a restart) if
                                         # VITE_API_URL changes, since Vite
                                         # inlines it at build time

# Stop everything (keeps volumes/data)
docker compose down

# Back up the database
docker compose exec db mysqldump -u root -p"$MYSQL_ROOT_PASSWORD" "$MYSQL_DATABASE" > backup.sql
```

## If you don't have a domain yet

You can skip Caddy and test over plain HTTP via the VPS's IP: remove the
`caddy` service, add `ports: ["80:80"]` under `frontend` instead, and
`docker compose up -d --build`. Add Caddy back (and switch to `expose`)
once you're ready to point a real domain at it and go HTTPS-only — Google
OAuth will also then need HTTPS to work correctly at all for a production
client (it tolerates plain `http://localhost` only for local development).
