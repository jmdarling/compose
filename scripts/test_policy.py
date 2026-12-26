import unittest
from pathlib import Path

import yaml

import policy as p


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.docs = {str(f): yaml.safe_load(f.read_text()) for f in Path(".").glob("*/*.yaml")}
        self.s = self.docs["seerr/compose.yaml"]["services"]["seerr"]

    def reject(self, message):
        with self.assertRaisesRegex(ValueError, message):
            p.service("seerr", "seerr", self.s)

    def test_missing_restart(self):
        del self.s["restart"]
        self.reject("restart")

    def test_floating_tag(self):
        self.s["image"] = "example:latest"
        self.reject("pin image")

    def test_order(self):
        self.s["image"] = self.s.pop("image")
        self.reject("order")

    def test_disabled_probe(self):
        self.s["healthcheck"]["test"] = ["NONE"]
        self.reject("invalid healthcheck")

    def test_missing_probe(self):
        del self.s["healthcheck"]
        self.reject("missing healthcheck")

    def test_fixture_gap(self):
        with self.assertRaisesRegex(ValueError, "mismatch"):
            p.inputs({"a": "${HOST:?missing}"}, "OTHER=example")

    def test_unset_variable(self):
        with self.assertRaisesRegex(ValueError, "required"):
            p.inputs({"a": "${HOST}"}, "HOST=x")

    def test_literal_secret(self):
        self.s["environment"]["API_TOKEN"] = "bad"
        self.s["environment"] = dict(sorted(self.s["environment"].items()))
        self.reject("externally")

    def test_bind_mounts(self):
        for src, ro in (("../bad", True), ("./bad", False), ("/var/run/docker.sock", True)):
            mount = dict(type="bind", source=src, target="/config", read_only=ro)
            with self.assertRaisesRegex(ValueError, "bind only"):
                p.resources("app", {"services": {"app": {"volumes": [mount]}}}, {"app/bad"}, set())

    def test_https_bindings(self):
        def validate(*ports):
            model = {"services": {"traefik": {"ports": list(ports)}}}
            p.resources("traefik", model, set(), set())

        local = dict(host_ip="127.0.0.1", published="10443", target=8443, protocol="tcp")
        direct = dict(local, host_ip="192.0.2.1", published="443")
        validate(local)
        validate(direct)
        for ports in [(), (direct, local), (dict(local, host_ip="0.0.0.0"),),
                      (dict(local, published="443"),), (dict(local, target=8082),),
                      (dict(local, protocol="udp"),)]:
            with self.subTest(ports=ports), self.assertRaisesRegex(ValueError, "HTTPS binding"):
                validate(*ports)

    def test_public_port(self):
        with self.assertRaisesRegex(ValueError, "loopback"):
            p.resources("app", {"services": {"app": {"ports": [{"host_ip": "0.0.0.0"}]}}}, set(), set())

    def test_gatus_exception(self):
        del self.docs["traefik/routes.yaml"]["http"]["services"]["gatus"]["loadBalancer"]["healthCheck"]
        with self.assertRaisesRegex(ValueError, "probe"):
            p.companions(self.docs)

    def test_missing_backend(self):
        del self.docs["traefik/routes.yaml"]["http"]["services"]["seerr"]
        with self.assertRaisesRegex(ValueError, "missing service"):
            p.companions(self.docs)

    def test_backup_monitors(self):
        p.companions(self.docs)
        for key in ("token", "heartbeat"):
            endpoint = self.docs["gatus/backups.yaml"]["external-endpoints"][0]
            old = endpoint.pop(key)
            with self.assertRaisesRegex(ValueError, "backup heartbeats"):
                p.companions(self.docs)
            endpoint[key] = old

    def test_unrelated_empty_default(self):
        with self.assertRaisesRegex(ValueError, "empty default"):
            p.inputs({"a": "${OTHER:-}"}, "OTHER=value")

    def test_backup_token_default(self):
        service = self.docs["gatus/compose.yaml"]["services"]["gatus"]
        service["environment"]["BACKUP_TOKEN"] = "${BACKUP_TOKEN:-guessable}"
        with self.assertRaisesRegex(ValueError, "default to empty"):
            p.service("gatus", "gatus", service)

    def test_missing_monitor(self):
        self.docs["gatus/config.yaml"]["endpoints"].pop()
        with self.assertRaisesRegex(ValueError, "missing core"):
            p.companions(self.docs)

    def test_wrong_service(self):
        self.docs["traefik/routes.yaml"]["http"]["routers"]["arcane"]["service"] = "seerr"
        with self.assertRaisesRegex(ValueError, "wrong route service"):
            p.companions(self.docs)

    def test_missing_companion_input(self):
        self.docs["gatus/config.yaml"]["endpoints"][0]["url"] = "https://${UNKNOWN}/health"
        with self.assertRaisesRegex(ValueError, "undeclared companion"):
            p.companions(self.docs)

    def test_network_drift(self):
        self.docs["traefik/compose.yaml"]["networks"]["seerr"]["name"] = "wrong"
        with self.assertRaisesRegex(ValueError, "inconsistent network"):
            p.companions(self.docs)
