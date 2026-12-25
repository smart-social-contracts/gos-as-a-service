"""scripts/invite.py checks the mail server's certificate; scripts/wipe_environment.py wipes only a named network,
never production."""

import importlib.util
import json
import smtplib
import ssl
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses look their module up there
    spec.loader.exec_module(module)
    return module


def test_the_mail_server_certificate_is_checked(monkeypatch):
    invite = _load("invite")
    seen = {}

    class Server:
        def __init__(self, *a, **kw):
            seen["ssl"] = kw.get("context")

        def starttls(self, context=None):
            seen["starttls"] = context

        def login(self, *a):
            pass

    monkeypatch.setattr(smtplib, "SMTP_SSL", Server)
    monkeypatch.setattr(smtplib, "SMTP", Server)
    monkeypatch.setenv("SMTP_USER", "u")
    monkeypatch.setenv("SMTP_PASSWORD", "p")
    monkeypatch.setenv("SMTP_HOST", "mail.example")
    for port, key in (("465", "ssl"), ("587", "starttls")):
        monkeypatch.setenv("SMTP_PORT", port)
        invite.open_mail_server()
        context = seen[key]
        assert isinstance(context, ssl.SSLContext), port
        assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname, port


def test_the_wipe_names_its_network():
    wipe = _load("wipe_environment")
    with pytest.raises(SystemExit):
        wipe.build_parser().parse_args(["descriptor.json"])
    assert wipe.build_parser().parse_args(["d.json", "--network", "local"]).network == "local"


def test_the_wipe_refuses_production(tmp_path):
    wipe = _load("wipe_environment")
    ids = tmp_path / "canister_ids.json"
    ids.write_text(json.dumps({"realm_registry_backend": {"production": "z7ttr-oyaaa-aaaac-bf6sq-cai"}}))
    with pytest.raises(SystemExit, match="does not wipe production"):
        wipe.refuse_production({}, {"backend": "z7ttr-oyaaa-aaaac-bf6sq-cai"}, ids)
    with pytest.raises(SystemExit, match="names production"):
        wipe.refuse_production({"environment": "production"}, {"backend": "bkyz2-fmaaa-aaaaa-qaaaq-cai"}, ids)
    wipe.refuse_production({"environment": "test"}, {"backend": "bkyz2-fmaaa-aaaaa-qaaaq-cai"}, ids)


def test_the_repository_production_ids_are_refused(tmp_path):
    wipe = _load("wipe_environment")
    table = json.loads((SCRIPTS.parent / "canister_ids.json").read_text())
    some = next(v["production"] for v in table.values() if isinstance(v, dict) and v.get("production"))
    descriptor = tmp_path / "env.json"
    descriptor.write_text(json.dumps({"canisters": {"x": some}}))
    with pytest.raises(SystemExit, match="production"):
        wipe.load_canisters(descriptor, ())
