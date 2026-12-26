"""Repository conventions for long-running Compose applications."""
import re
from pathlib import PurePosixPath
from urllib.parse import urlsplit

ROOT_KEYS = "name services networks volumes configs secrets"
SERVICE_KEYS = (
    "image platform pull_policy init restart depends_on user read_only security_opt "
    "cap_drop cap_add tmpfs entrypoint command environment secrets configs extra_hosts "
    "networks expose ports volumes healthcheck logging deploy labels stop_grace_period"
)
HEALTH_KEYS = "test interval timeout retries start_period start_interval"
SECRET = re.compile(r"(PASSWORD|PASSWD|TOKEN|SECRET|API_KEY|PRIVATE_KEY)$", re.I)
VARIABLE = re.compile(r"\$\{([A-Z][A-Z0-9_]*)(?::[?-][^}]+|:-)?\}")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def order(mapping, keys):
    expected = [k for k in keys.split() if k in mapping]
    unknown = set(mapping) - set(expected)
    require(not unknown, f"review unsupported fields {sorted(unknown)} in scripts/policy.py")
    require(list(mapping) == expected, f"expected field order: {', '.join(expected)}")


def strings(obj):
    if isinstance(obj, dict):
        obj = obj.values()
    elif isinstance(obj, str):
        yield obj
        return
    elif not isinstance(obj, list):
        return
    for value in obj:
        yield from strings(value)


def inputs(doc, fixture):
    values = {}
    for line in fixture.splitlines():
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        require(sep and re.fullmatch("[A-Z][A-Z0-9_]*", key) and value.strip(), "invalid fixture entry")
        require(key not in values and not key.startswith("COMPOSE_"), f"duplicate or reserved input {key}")
        require(not SECRET.search(key) or value == "validation-only", f"{key} must be validation-only")
        values[key] = value
    refs = set()
    for s in strings(doc):
        for match in VARIABLE.finditer(s):
            if match[0].endswith(":-}"):
                require(match[1] == "BACKUP_TOKEN", "empty default only allowed for optional backup token")
            refs.add(match[1])
            require(":" in match[0], f"use a required input or default for {match[1]}")
        require(not re.search(r"\$[A-Za-z_{]", VARIABLE.sub("", s.replace("$$", ""))),
                "use ${VAR:?message} or ${VAR:-default}")
    require(refs == set(values), f".env.example mismatch: {sorted(refs ^ set(values))}")
    return values


def service(project, name, s):
    order(s, SERVICE_KEYS)
    image = s.get("image", "")
    require(re.search(r"(:v?\d+\.\d+\.\d+[\w.-]*|@sha256:[a-f0-9]{64})$", image),
            "pin image to a full release or sha256 digest")
    require(s.get("restart") == "unless-stopped", "restart must be unless-stopped")
    require(not s.get("cap_add"), "additional capabilities require review")
    require(isinstance(s.get("depends_on", {}), dict), "use health-gated dependency mappings")
    for dep, cfg in s.get("depends_on", {}).items():
        require(cfg.get("condition") == "service_healthy", f"wait for {dep} health")
    env = s.get("environment", {})
    require(isinstance(env, dict), "use mapping-style environment")
    require(list(env) == sorted(env), "sort environment names")
    for k, v in env.items():
        require(isinstance(v, str), f"set {k} to an explicit string")
        # Gatus loads only config.yaml by default. In directory mode an empty
        # token makes Gatus reject the external endpoints at startup.
        if project == name == "gatus" and k == "BACKUP_TOKEN":
            require(v == "${BACKUP_TOKEN:-}", "external backup token must default to empty")
        elif SECRET.search(k):
            require(re.fullmatch(r"\$\{[A-Z][A-Z0-9_]*:\?[^}]+\}", v), f"require {k} externally")
    # This exact scratch image has no probe binary. The route check is mandatory below.
    if (project, name, image) == ("gatus", "gatus", "ghcr.io/twin/gatus:v5.38.0"):
        require("healthcheck" not in s, "review the Gatus probe exception before adding a command")
        return
    h = s.get("healthcheck", {})
    require(set(HEALTH_KEYS.split()[:5]) <= set(h), "missing healthcheck or timing fields")
    order(h, HEALTH_KEYS)
    test = h["test"]
    require(isinstance(test, list) and len(test) > 1 and test[0] in ("CMD", "CMD-SHELL")
            and test[1].strip() not in ("", "true", "/bin/true", "exit 0"), "invalid healthcheck test")
    require(1 <= h["retries"] <= 10, "use 1–10 healthcheck retries")
    for k in set(h) - {"test", "retries"}:
        require(re.fullmatch(r"[1-9]\d*(ms|s|m|h)", h[k]), f"invalid healthcheck {k}")


def resources(project, model, files, ports):
    for name, s in model["services"].items():
        if project == name == "traefik":
            bindings = s.get("ports", [])
            require(len(bindings) == 1, "Traefik requires exactly one HTTPS binding")
            binding = bindings[0]
            pair = binding.get("host_ip"), binding.get("published")
            require(pair in {("127.0.0.1", "10443"), ("192.0.2.1", "443")}
                    and binding.get("target") == 8443 and binding.get("protocol") == "tcp",
                    "invalid HTTPS binding in validation fixture")
        for p in s.get("ports", []):
            addr = p.get("host_ip")
            require(addr in ("127.0.0.1", "::1") or
                    (project == name == "traefik" and addr == "192.0.2.1" and p.get("published") == "443"),
                    f"{name}: publish on loopback or the approved proxy interface")
            key = addr, p.get("published"), p["protocol"]
            require(key not in ports, f"duplicate published port {key}")
            ports.add(key)
        for v in s.get("volumes", []):
            source = v.get("source", "")
            target = PurePosixPath(v["target"])
            require(target.is_absolute() and ".." not in target.parts and target.suffix != ".sock",
                    f"{name}: invalid or socket mount target")
            if v["type"] == "volume":
                require(source and source in model.get("volumes", {}), "declare named volumes for state")
            else:
                path = PurePosixPath(source)
                require(v["type"] == "bind" and source.startswith("./") and ".." not in path.parts
                        and v.get("read_only") and f"{project}/{path}" in files,
                        f"{name}: bind only existing project files read-only")


def companions(docs):
    # Companion files are expanded by the applications, after Compose.
    for app, filename in (("gatus", "backups.yaml"), ("gatus", "config.yaml"), ("traefik", "routes.yaml")):
        service_config = docs[f"{app}/compose.yaml"]["services"][app]
        require(any(v.startswith(f"./{filename}:") and v.endswith(":ro")
                    for v in service_config["volumes"]), f"{app}: missing companion mount")
        for value in strings(docs[f"{app}/{filename}"]):
            refs = re.findall(r'\$\{(\w+)\}|\{\{ env "(\w+)" \}\}', value)
            for variable, template in refs:
                require((variable or template) in service_config["environment"],
                        f"{app}: undeclared companion variable {variable or template}")
    http = docs["traefik/routes.yaml"]["http"]
    routes = http["routers"]
    backends = http["services"]
    proxy = docs["traefik/compose.yaml"]["services"]["traefik"]
    hosts = set()
    for name, route in routes.items():
        order(route, "entryPoints rule middlewares service tls")
        require(route["entryPoints"] == ["private"] and route["tls"]["certResolver"] == "dns",
                f"{name}: require private TLS")
        require(route["tls"]["domains"] == [{"main": '*.{{ env "BASE_DOMAIN" }}'}],
                f"{name}: use the shared wildcard")
        require('{{ env "BASE_DOMAIN" }}' in route["rule"], f"{name}: use BASE_DOMAIN")
        rule = route["rule"].replace('{{ env "BASE_DOMAIN" }}', "example.org")
        require(re.fullmatch(r"Host\(`[a-z0-9-]+\.example\.org`\)", rule) and rule not in hosts,
                f"{name}: invalid or duplicate hostname")
        hosts.add(rule)
        backend = route["service"]
        require(backend == name, f"{name}: wrong route service")
        require(backend in backends and backend in proxy["networks"], f"{name}: missing service or network")
        servers = backends[backend]["loadBalancer"]["servers"]
        require(servers, f"{name}: missing servers")
        for server in servers:
            url = urlsplit(server["url"])
            require(url.scheme == "http" and url.hostname == backend and url.port, f"{name}: invalid upstream")
    require(set(backends) == {r["service"] for r in routes.values()}, "unused Traefik backend")
    probe = backends["gatus"]["loadBalancer"].get("healthCheck", {})
    require(probe == {"path": "/health", "interval": "30s", "timeout": "5s"},
            "Gatus requires the Traefik /health probe")
    for app in ("seerr", "gatus"):
        name = docs[f"{app}/compose.yaml"]["networks"]["default"]["name"]
        shared = docs["traefik/compose.yaml"]["networks"][app]
        require(shared.get("external") and shared["name"] == name, f"{app}: inconsistent network")
    require(docs["gatus/compose.yaml"]["services"]["gatus"]["environment"].get("GATUS_CONFIG_PATH")
            == "${GATUS_CONFIG_PATH:-/config/config.yaml}", "backup monitors must be opt-in")
    require(docs["gatus/backups.yaml"] == {"external-endpoints": [
        {"name": name, "group": "Backups", "token": "${BACKUP_TOKEN}", "heartbeat": {"interval": "15m"}}
        for name in ("Local", "NAS")
    ]}, "require both authenticated backup heartbeats")
    config = docs["gatus/config.yaml"]
    order(config, "ui storage alerting endpoints")
    seen = set()
    for e in config["endpoints"]:
        order(e, "name group url interval conditions alerts")
        require(e["name"] not in seen, "duplicate monitor")
        seen.add(e["name"])
        require(e["interval"] and "[STATUS] == 200" in e["conditions"], "missing monitor status check")
        if "${BASE_DOMAIN}" in e["url"]:
            host = urlsplit(e["url"].replace("${BASE_DOMAIN}", "example.org")).hostname
            require(f"Host(`{host}`)" in hosts, f"{host}: monitor has no route")
        if e["url"] != "http://traefik:8082/ping":
            require(e["url"].startswith(("https://", "${MEDIA_URL}/")) and
                    any(c.startswith("[CERTIFICATE_EXPIRATION] > ") for c in e["conditions"]),
                    "require HTTPS and certificate checks")
    require({"Arcane", "Jellyfin", "Seerr", "Traefik"} <= seen, "missing core monitor")
