"""Run from any directory. Never load deployment .env files."""
import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

import yaml
from yamllint import config, linter

import policy as p

ROOT = Path(__file__).resolve().parents[1]


def inventory():
    raw = subprocess.check_output(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"])
    files = set(raw.decode().rstrip("\0").split("\0"))
    docs = {}
    rules = config.YamlLintConfig(file=".yamllint")
    for f in sorted(files):
        path = Path(f)
        p.require(path.is_file() and not path.is_symlink(), f"{f}: expected regular file")
        p.require(not re.search(r"(^|/)(\.env(?!\.example$)|secrets/)|\.(key|pem)$|acme\.json$", f),
                  f"{f}: remove private file from Git")
        if path.suffix not in (".yaml", ".yml") and f != ".yamllint":
            continue
        if re.fullmatch(r"(docker-)?compose([.-].*)?\.ya?ml", path.name):
            p.require(re.fullmatch(r"[a-z0-9-]+/compose\.yaml", f), f"{f}: use project/compose.yaml")
        text = path.read_text()
        issues = list(linter.run(text, rules))
        p.require(not issues, "\n".join(f"{f}:{i}" for i in issues))
        docs[f] = yaml.safe_load(text)
    json.loads(Path("renovate.json").read_text())
    return files, docs


def validate_project(f, files, docs, ports):
    project = Path(f).parent.name
    doc = docs[f]
    p.order(doc, p.ROOT_KEYS)
    fixture = Path(project) / ".env.example"
    values = p.inputs(doc, fixture.read_text() if str(fixture) in files else "")
    for name, service in doc["services"].items():
        try:
            p.service(project, name, service)
        except ValueError as exc:
            raise ValueError(f"{name}: {exc}") from exc
    # Keep the CLI discoverable but don't inherit shell or CI interpolation values.
    cmd = ["docker", "compose", "--env-file", str(fixture) if values else os.devnull,
           "-f", f, "config", "--no-path-resolution", "--format", "json"]
    env = {k: os.environ[k] for k in ("HOME", "PATH", "DOCKER_CONFIG") if k in os.environ}
    model = json.loads(subprocess.check_output(cmd, env=env))
    p.resources(project, model, files, ports)
    if project == "traefik":
        for addr, port in (("192.0.2.1", "443"), ("127.0.0.1", "10443")):
            render_env = dict(env, HTTPS_BIND_IP=addr, HTTPS_PORT=port)
            variant = json.loads(subprocess.check_output(cmd, env=render_env))
            p.resources(project, variant, files, set())
            binding = variant["services"]["traefik"]["ports"][0]
            p.require((binding["host_ip"], binding["published"]) == (addr, port),
                      "Traefik must honor both HTTPS settings")
    return values


def main():
    os.chdir(ROOT)
    files, docs = inventory()
    projects = sorted(f for f in docs if f.endswith("/compose.yaml"))
    p.require(projects, "no Compose projects found")
    ports, shared = set(), {}
    for f in projects:
        try:
            values = validate_project(f, files, docs, ports)
            for k, v in values.items():
                if k.endswith("_NETWORK") or k in {"LAN_IP", "BASE_DOMAIN"}:
                    p.require(shared.setdefault(k, v) == v, f"inconsistent fixture for {k}")
            print(f"OK {f}", flush=True)
        except (ValueError, TypeError, AttributeError, KeyError, subprocess.CalledProcessError) as exc:
            raise ValueError(f"{f}: {exc}") from exc
    p.companions(docs)
    print("OK Traefik routes and Gatus checks", flush=True)
    suite = unittest.defaultTestLoader.discover("scripts", pattern="test_*.py")
    return 0 if unittest.TextTestRunner().run(suite).wasSuccessful() else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, TypeError, AttributeError, KeyError, OSError, yaml.YAMLError) as error:
        sys.exit(f"Validation failed: {error}")
