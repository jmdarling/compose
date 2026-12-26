# GEOFRONT

GEOFRONT runs Seerr on OrbStack. MAGI hosts Jellyfin for now and stores media.
Seerr talks to Jellyfin over HTTPS and needs no NAS mount. Arcane is managed
separately at ~/container/arcane so it can recover the other projects.

## First launch

Copy seerr/compose.yaml to ~/container/seerr/compose.yaml and run
`docker compose up -d --wait` from ~/container/seerr. Use this one working
copy in Arcane. Don't deploy another copy against the same SQLite volume.
Link the existing projects as described below once the services are running.

Open http://localhost:5055 on GEOFRONT. Select Jellyfin, enable SSL, set
the hostname to jellyfin.magi.nervhq.io and port to 443, and leave the base
path empty. Use the intended administrator account for initial setup.
Select libraries and verify a known title appears after sync. Confirm user
permissions before enabling any other access. Automated fulfillment requires
separate Radarr or Sonarr integrations.

Back up the geofront-seerr-config volume to private storage on MAGI while
Seerr is stopped. It contains the database and credentials. Test restoring
a copy into a separate volume before upgrades. Avoid deleting volumes
when recreating containers.

## Private HTTPS

Keep Arcane's host port on loopback for recovery. Set ARCANE_APP_URL to
https://arcane.geofront.nervhq.io and ARCANE_TRUSTED_PROXIES to the subnet
of its dedicated arcane_default network. Recheck it if the network changes.
Traefik reads routes.yaml without a Docker socket.
Cloudflare is only used for DNS-01 validation of *.geofront.nervhq.io.
The wildcard certificate is public in transparency logs. Keep the ACME
volume private and preserve it across redeployments.

1. Reserve GEOFRONT's Ethernet IPv4 address. Install Tailscale and NextDNS.
   Limit TCP 443 access to trusted LAN and tailnet clients.
2. Mirror the MAGI parent rewrite in each private DNS profile. Set
   geofront.nervhq.io to the Ethernet IP for LAN clients and GEOFRONT's
   Tailscale IPv4 for remote clients. Verify subdomains inherit the rewrite.
   Add each application as a Traefik route. No per-app records are needed.
3. Copy traefik/compose.yaml and routes.yaml into ~/container/traefik.
   Copy .env.example there as .env with mode 600. Set LAN_IP to the Ethernet
   address, ACME_EMAIL to the certificate contact, and CF_DNS_API_TOKEN to
   a Cloudflare token scoped to nervhq.io with Zone Read and DNS Edit.
4. Start Arcane, Seerr and Gatus first, then run `docker compose up -d` in ~/container/traefik.
   OrbStack publishes Ethernet 443 and loopback 10443. After checking
   `tailscale serve status` for existing port use, configure raw TCP once
   on the Mac with `tailscale serve --bg --tcp=443 tcp://127.0.0.1:10443`.
   Traefik terminates TLS for both paths. To retire the forward, run
   `tailscale serve --tcp=443 off` before repurposing the loopback port.
5. Test https://seerr.geofront.nervhq.io from another LAN device and a
   remote Tailscale client. A self-connection from GEOFRONT to its own
   Tailscale IPv4 can hit OrbStack's local listener and reset. Check from a
   separate peer. Confirm cellular without Tailscale cannot connect.
   Stop Traefik before removing any application network.

Review Renovate changes before deploying. Run the same Compose validation
as .github/workflows/validate.yml. Fixture values are for validation only.

## Deploy from GitHub

Use Arcane Git Sync in Pull mode with the public HTTPS repository and
branch `main`. Link each existing project by name. Keep automatic sync
and automatic redeployment off. Arcane itself stays independently managed.

| Project | Compose path | Sync files |
| --- | --- | --- |
| seerr | seerr/compose.yaml | No |
| gatus | gatus/compose.yaml | Yes, including config.yaml |
| traefik | traefik/compose.yaml | Yes, including routes.yaml |

Keep Traefik's real .env local and preserve a private copy before syncing.
Never commit tokens, application data, or certificates. Review changes in
a pull request and wait for Validate before merging. In Arcane, sync the
changed project, verify the commit and environment, then deploy it. Recreate
Traefik if the mounted routes file was replaced. Verify both HTTPS routes.
To roll back, revert the change in Git and repeat the sync and deployment.
Database upgrades may also require restoring a compatible volume backup.

## Monitoring

Copy gatus/compose.yaml and config.yaml into ~/container/gatus. Set LAN_IP in
its local .env to the same Ethernet address used by Traefik. Start Gatus
before Traefik so the geofront-gatus network exists. On an existing server,
redeploy Traefik to join that network and enable its internal ping endpoint.

Open https://status.geofront.nervhq.io or http://127.0.0.1:8088 on the host
if the proxy is down. Anyone with network access to the dashboard can read
the checks. No outbound notifications are configured. Every minute Gatus
checks Traefik ping, Arcane health, Seerr storage and Jellyfin health. HTTPS
checks also fail within seven days of certificate expiry. The GEOFRONT HTTPS
checks use the Ethernet IP with the correct hostnames for TLS, so they do
not test client DNS or Tailscale. A host outage also stops this dashboard.

SQLite history lives in geofront-gatus-data. After changing checks, sync
the full project and recreate Gatus to pick up a replaced config file.
