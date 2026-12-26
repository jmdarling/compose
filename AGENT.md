# Working in this repository

This is a collection of independent Docker Compose applications. Git holds
portable definitions and examples. The deployment host owns secrets and
state. Keep the management plane independently recoverable.

## Change checklist

1. Read the project, its consumers, local instructions and existing diff.
   Work on a branch. Keep machine names, site domains, user paths, real IPs,
   tokens and live data out of tracked files and PR descriptions.
2. Use one lowercase directory per application with `compose.yaml`.
   Put companion files beside it and document their purpose. Use relative,
   read-only binds for configuration. Use stable named volumes for data.
   Never change a live project, network, or volume identity accidentally.
3. Use Python 3.12 from `.python-version` for validation. Run
   `.venv/bin/python scripts/validate.py` as described in the README.
   Review `git diff --check` and inspect the staged paths for secrets.
   Add a passing example and a failing regression case for new rules.
4. Review the rendered model with safe examples before suggesting rollout.
   Check the exact image architecture, health command, startup grace period,
   data migrations, backup and rollback. Explain any runtime tests you
   could not perform. Never claim a successful render proves availability.
5. Keep publication and deployment within the user's requested scope.
   Preserve manual pull-only syncs. On deployment verify volume identities,
   Docker health, authenticated routes, monitoring history and rollback.
   Never print expanded credentials or use a production .env in CI.

## Conventions

The order constants in [scripts/policy.py](scripts/policy.py) are canonical.
Use two-space YAML indentation. Skip fields that do not apply.

- Root order is name, services, networks, volumes, configs, secrets.
- Begin services with image and runtime controls. Follow with dependencies,
  security settings, command, environment, networking, mounts, health,
  logging and resource controls. Review new fields explicitly.
- Pin full releases or image digests. Use `restart: unless-stopped` for
  daemons. Review one-shot jobs separately. Gate dependencies on readiness.
- Use sorted environment mappings with explicit strings. Use required
  interpolation for credentials and explicit defaults for optional values.
  Mirror inputs in each project's .env.example with synthetic values only.
- Keep host ports on loopback except the designated private HTTPS listener.
  Review privileges, drop capabilities and use read-only filesystems where
  compatible. Avoid host sockets, privileged mode and implicit host paths.
- Define a meaningful probe with test, interval, timeout, retries and
  start_period. Prefer exec form. For minimal images, test an external
  probe and document a narrow exception with regression coverage.
- When adding a route, check its private entry point, TLS, service address,
  shared network and matching monitor. Test negative paths in isolation.
  For image updates, revisit image-specific exceptions before merging.

Docker Compose defines the supported configuration model. These extra
conventions are repository policy. When an application needs a different
pattern, document it and extend the validator and tests together.
