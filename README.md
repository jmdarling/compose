# Compose applications

Run a media request service, a monitoring dashboard and a private HTTPS
proxy as separate [Docker Compose](https://docs.docker.com/compose/) projects.
Each directory contains its Compose file, any companion configuration and
a non-secret example environment. No particular host OS or Git service is required.

| Project | Purpose | Private hostname | Local fallback |
| --- | --- | --- | --- |
| [Seerr](seerr/) | Media requests | `seerr.<BASE_DOMAIN>` | http://127.0.0.1:5055 |
| [Gatus](gatus/) | Service health and certificate checks | `status.<BASE_DOMAIN>` | http://127.0.0.1:8088 |
| [Traefik](traefik/) | HTTPS routing and certificate renewal | All routes | Depends on HTTPS binding below |

## Before deploying

Use a Docker engine running Linux containers with a recent Compose plugin.
The supplied integration assumes an existing Jellyfin HTTPS endpoint, an
[Arcane](https://getarcane.app/docs/get-started/installation) container
reachable as `arcane:3552` on a Docker network, and a domain managed by
Cloudflare. Arcane runs separately so it can recover these applications.
If you use a different DNS provider, adapt the Traefik DNS challenge and
credential settings before starting it.

**Upgrading an existing installation?** Record the current volume and
network names with `docker volume ls`, `docker network ls` and
`docker inspect`. Preserve project names, especially Traefik's project-scoped
ACME volume. Populate all new inputs before pulling the revised files.
Choosing new volume names starts with empty data. Back up state first.

## Configure the projects

For a fresh checkout, create private input files without replacing existing ones.

```sh
umask 077
for app in seerr gatus traefik; do
  test -e "$app/.env" || cp "$app/.env.example" "$app/.env"
done
```

Edit each local `.env`. The examples are validation fixtures. Replace all
example values and keep shared settings identical across projects.

| Input | What to supply |
| --- | --- |
| `BASE_DOMAIN` | DNS suffix such as `apps.example.org`, without a scheme or wildcard |
| `LAN_IP` | Gatus only. Private LAN address serving HTTPS on port 443 |
| `HTTPS_BIND_IP`, `HTTPS_PORT` | Traefik only. Choose one binding below |
| `ARCANE_NETWORK` | Existing Docker network containing the Arcane service |
| `SEERR_NETWORK`, `GATUS_NETWORK` | Distinct network names each application creates and Traefik joins |
| `SEERR_VOLUME`, `GATUS_VOLUME` | Stable, distinct named volumes for settings and history |
| `MEDIA_URL` | Jellyfin HTTPS origin without a trailing slash |
| `APP_GROUP`, `MEDIA_GROUP` | Monitor groups. Preserve existing labels to retain the same history keys. |
| `TZ` | IANA timezone for Seerr, defaulting to UTC |
| `ACME_EMAIL` | Certificate contact address |
| `CF_DNS_API_TOKEN` | Cloudflare token limited to DNS Edit and Zone Read on the relevant zone |

### Choose one HTTPS listener

**Migration required.** Replace `LAN_IP` in Traefik's environment with both
settings below before deploying. Keep Gatus's `LAN_IP` unchanged. The previous
dual publication is removed. Stop competing listeners before switching modes.

- **Host TCP proxy** (example settings). Use `HTTPS_BIND_IP=127.0.0.1` and
  `HTTPS_PORT=10443`. Configure a supervised host proxy to pass raw TCP from
  private clients on port 443 to `127.0.0.1:10443`. Restrict source and destination
  addresses, reject other connections and leave TLS termination to Traefik.
  The host proxy must be installed separately.
- **Direct LAN**. Set `HTTPS_BIND_IP` to the reserved LAN IPv4 address and
  `HTTPS_PORT=443`. Remote clients need a private route to that address.
  This mode has no separate loopback listener.

Never use a wildcard or public address. CI renders synthetic settings only.
Inspect the deployed bindings with `docker compose -f traefik/compose.yaml port traefik 8443`.
Verify HTTPS from LAN and remote clients and check that unintended interfaces
cannot reach the apps. Repeat after a reboot. To roll back, stop the new
listener and restore the previous Compose file, environment and forwarding rules.

Point private DNS for `*.<BASE_DOMAIN>` to the appropriate private address
for each network. Keep the dashboard and admin
service restricted to trusted clients. Gatus has no separate login here.
DNS-01 needs no public web listener. Certificate transparency logs include
the wildcard name.

## Start and verify

Start Arcane separately. Set its `ARCANE_APP_URL` to the HTTPS address
for `arcane.<BASE_DOMAIN>` and trust only its proxy network or proxy IP.
Then run from the repository root on the deployment host.

```sh
docker compose -f seerr/compose.yaml up -d --wait
docker compose -f gatus/compose.yaml up -d
docker compose -f traefik/compose.yaml up -d --wait
```

Complete Seerr onboarding with Jellyfin. Open all three HTTPS routes and
check the dashboard after a minute. Gatus probes Arcane, Seerr, Jellyfin
and Traefik. It checks certificate lifetime on HTTPS requests. Local
host overrides test the proxy independently of client DNS. An external
monitor is needed to detect complete host outages.

Seerr and Traefik have Docker health checks. The pinned Gatus image lacks a
shell and probe executable, so Traefik probes its `/health` endpoint.
Inspect `docker compose -f traefik/compose.yaml logs --tail 50` for routing
errors. Stop Traefik before taking down shared application networks.

## Optional backup monitoring

Gatus loads only `/config/config.yaml` by default. Deploy [backups.yaml](gatus/backups.yaml)
alongside it even if monitoring is disabled. To enable the Backups group, set
`GATUS_CONFIG_PATH=/config` and replace `BACKUP_TOKEN` in Gatus's local environment
with a unique random hex token. Never use the validation fixture token. Recreate
Gatus after updating its environment. An empty token prevents directory mode from starting.

Supply a separate reporter that checks the latest verified local and NAS backups
every five minutes. Send an authenticated POST for each result to
`http://127.0.0.1:8088/api/v1/endpoints/{key}/external?success=true` with
`Authorization: Bearer <token>` and keys `backups_local` and `backups_nas`.
Use `success=false` for missing, invalid or overdue records. Avoid putting
credentials in URLs or error messages. Gatus checks for missing reports every
15 minutes. The heartbeat tracks reporter availability independently of the
backup schedule. This configuration sends no notifications.

## Validate and update

Use Python 3.12 with Git and Docker Compose. CI reads `.python-version`.
Recreate older virtual environments with the 3.12 interpreter before updating
dependencies. Run the same validator as CI.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r requirements.txt
.venv/bin/python scripts/validate.py
```

The validator uses each project's own fixture, lints YAML, renders Compose,
checks repository conventions and companion references, and runs regression
tests. It does not start services or verify credentials. See [AGENT.md](AGENT.md)
for the field order and policy. Validate runs for pull requests and pushes
to main. Repository administrators can require this check before merging.

For optional [Arcane Git Sync](https://getarcane.app/docs/docker/git-sync),
link each existing project to its own `<project>/compose.yaml` on main in
Pull mode. Enable Sync Files for Traefik and Gatus. Keep automatic sync and
redeploy off. Preserve local environment values, pull the approved commit,
then recreate the changed services so replaced bind mounts are reloaded.

Keep backups of local inputs, Arcane's encryption key and application
volumes outside the checkout. Stop SQLite writers when copying their data.
Test restores on isolated volumes. To roll back, revert the Git change
and redeploy with the matching inputs. Database migrations may require
restoring a compatible backup. Never remove volumes during routine updates.

### Dependency updates

Renovate groups available updates to pathspec, PyYAML and yamllint in
`requirements.txt` into one **Compose validation dependencies** pull request,
including major upgrades. Review version compatibility with Python 3.12
and the CI result before merging. Automerge is disabled. Refresh the local
validation environment with the pip command above after pulling changes.
