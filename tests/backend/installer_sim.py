"""A small simulated Internet Computer for the installer's real code.

The installer's job state machine is driven by timers and inter-canister
calls, so a race in it cannot be seen by calling one function. This module
loads ``src/realm_installer/main.py`` unchanged, replaces the IC (timers,
``yield``-ed calls, the clock) with a virtual-time scheduler, and answers the
calls the installer makes from a fake Casals conductor, realm backend and
registry. Nothing in the installer is stubbed except the cycles preflight (``cycles_checked`` runs it too).

The registry is the real one: settlement calls reach ``core.env_config`` and
its credit holds, so a test can follow a realm's credits from request to
capture. Everything runs in virtual seconds, so a 4-minute provisioning takes
milliseconds and is deterministic.
"""

import base64
import hashlib
import heapq
import importlib.util
import inspect
import json
import os
import sys

_SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "src", "realm_installer"))

BASE_TIME_S = 1_800_000_000  # any plausible wall clock; only differences matter

INSTALLER_ID = "installer-principal"
REGISTRY_ID = "registry-principal"
CASALS_ID = "casals-principal"
FILE_REGISTRY_ID = "file-registry-principal"
MANAGEMENT_ID = "aaaaa-aa"
FOUNDER = "founder-principal"
STARTING_CREDITS = 20
DEPLOYMENT_COST = 5


_installer = None
sys.path.insert(0, _SRC)
import principal_text  # noqa: E402  (the installer's own module, as its main.py imports it)

# The installer's modules that check a principal's text before writing it into Candid text.
_PRINCIPAL_CHECKERS = ("asset_permissions", "bootstrap")


def load_installer():
    """The installer's main.py as a plain module (Basilisk is only a stub here), imported once."""
    global _installer
    if _installer is None:
        _installer = _import_installer()
        _installer._real_schedule_provision_kick = _installer._schedule_provision_kick
        _installer._real_cycles_preflight_gen = _installer._cycles_preflight_gen
    return _installer


def _named_principal(text):
    """The simulated world names its principals ("founder-principal-0"): any name passes the text check."""
    return isinstance(text, str) and bool(text)


def _check_principals_with(check):
    for name in _PRINCIPAL_CHECKERS:
        if name in sys.modules:
            sys.modules[name].is_canonical_principal = check


def real_principals():
    """Undo ``simulate``'s principals for the checks the installer's helpers make (principal_text)."""
    _check_principals_with(principal_text.is_canonical_principal)


def installer_source(start="", end="") -> str:
    """The text of the installer's main.py, or its part from ``start`` up to ``end``."""
    with open(os.path.join(_SRC, "main.py"), encoding="utf-8") as fh:
        source = fh.read()
    if start:
        source = source.split(start, 1)[1]
    return source.split(end, 1)[0] if end else source


def in_order(text, *parts) -> bool:
    """Each part is in ``text``, and first appears there after the one before it."""
    places = [text.index(part) for part in parts]
    return places == sorted(set(places))


class MemoryMap:
    """A stable map's interface, in memory: what the listing details and the activity poller read and write."""

    def __init__(self):
        self.data = {}

    def get(self, key):
        return self.data.get(key)

    def insert(self, key, value):
        self.data[key] = value

    def remove(self, key):
        self.data.pop(key, None)

    def items(self):
        return list(self.data.items())

    def len(self):
        return len(self.data)


def empty(*models):
    """Remove every row of these models."""
    for model in models:
        for row in list(model.instances()):
            row.delete()


def empty_databases(installer):
    """Remove every installer and registry row, so a test starts from nothing."""
    from realm_registry_backend.core import models

    empty(
        installer.DeploymentJob, installer.DeploymentJobRef, installer.DeployTask, installer.DeployStep,
        installer.DeletedJob, installer.InstallerConfig, models.UserCredits, models.DeploymentCreditHold,
        models.CreditTransaction, models.RegistryConfig,
    )


def _import_installer():
    import basilisk

    sys.path.insert(0, _SRC)

    class Variant(dict):
        def __init_subclass__(cls, **kwargs):
            super().__init_subclass__()

    class Record(dict):
        def __init_subclass__(cls, **kwargs):
            super().__init_subclass__()

    # In stub mode basilisk's Record/Variant reject the keyword arguments the
    # installer's candid types pass; swap them only while main.py is imported.
    saved = {name: getattr(basilisk, name) for name in ("Record", "Variant")}
    basilisk.Record, basilisk.Variant = Record, Variant
    try:
        spec = importlib.util.spec_from_file_location("realm_installer_main", os.path.join(_SRC, "main.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        for name, value in saved.items():
            setattr(basilisk, name, value)
    return module


class Call:
    """One inter-canister call an installer generator yielded."""

    def __init__(self, target, method, args):
        self.target, self.method, self.args = str(target), method, args


class _FakeService:
    """Stands in for a Basilisk ``Service``: every method returns the call it would make."""

    def __init__(self, principal):
        self._principal = principal

    def __getattr__(self, method):
        return lambda *args: Call(self._principal, method, args)


class _FakePrincipal(str):
    @staticmethod
    def from_str(value):
        return _FakePrincipal(value)

    def to_str(self):
        return str(self)


class SimulatedIC:
    """Virtual-time scheduler that stands in for ``basilisk.ic`` and answers the installer's calls."""

    CALL_LATENCY_S = 2
    REALM_LATENCY_S = 3
    STAND_BUILD_S = 100  # the conductor needs this long to build a declared stand

    def __init__(self, installer):
        self.main = installer
        self.t = 0
        self._events = []
        self._seq = 0
        self.stands = {}  # stand -> time it was declared
        self.caller_id = REGISTRY_ID  # who the installer sees; a test sets it to act as a user
        self.registry_down = False  # calls to the registry are rejected while True
        self.settlements = {}  # job_id -> ["failed" | "succeeded" | "retried", ...]; "(refused)" if not accepted
        self.history = {}  # job_id -> [(time, status)] every distinct status a poller would see
        self.traps = []
        self.observe = True  # record every status a poller would see (reads every job after each event)
        self.provision_kicks = []  # job ids the installer armed a provision kick for
        self.calls = []  # every call the installer made, in order
        self.realm_refuses = None  # (call) -> an error text the realm answers with, or None to accept it
        self.realm_fields = {}  # what each requested manifest's ``realm`` holds besides its name
        self.pinned = {}  # frontend -> the folders its realm pinned there (frontend_pin)
        self.raw_rand_fails = False  # the management canister's raw_rand rejects while True
        self._random_calls = 0
        self.realm_status = "setup"  # what every realm's status read answers; a test launches them with "alpha"
        self.realm_version = "v0.8.3"  # the release every realm's status read reports
        self.realm_checks_checksums = True  # its status read's installs_by_checksum
        self.files = {}  # (namespace, path) -> the bytes the file registry holds there
        self.manifests = {}  # (package id, version) -> the manifest get_extension_manifest answers with
        self.chunk_bytes = 128 * 1024  # what one get_file_chunk_icc sends at most
        self.manifest_fields = {}  # what each requested manifest holds besides the sim's own fields
        self.trusted_approvers = {}  # backend -> the realm's trusted_approvers, as setup_step trust_policy left them
        self.refused = []  # what enqueue_deployment answered each request it refused with
        self.casals_grants = {"stand.create"}  # what the conductor lets the installer do: the sheets' created_by
        self.subnets = ["subnet-eu-1", "subnet-app-1"]  # what the conductor's subnet_list answers; None: unreadable
        self.script = {}  # method, or a realm's operation -> the reply it gets instead, or a function of the call

    # -- the ic.* surface the installer uses --------------------------------
    def time(self):
        return (BASE_TIME_S + self.t) * 1_000_000_000

    def set_timer(self, delay, callback):
        self.at(self.t + int(delay), lambda: self.run(callback()))

    def caller(self):
        return self.caller_id

    def is_controller(self, _principal):
        return False

    def id(self):
        return _FakePrincipal(INSTALLER_ID)

    def call_raw(self, target, method, args, _cycles):
        return Call(target, method, args)

    @staticmethod
    def candid_encode(value):
        return value

    @staticmethod
    def candid_decode(value):
        return value.decode() if isinstance(value, bytes) else value

    # -- scheduler -----------------------------------------------------------
    def at(self, when, action):
        self._seq += 1
        heapq.heappush(self._events, (when, self._seq, action))

    def run(self, result):
        if inspect.isgenerator(result):
            self._advance(result, None)

    def _advance(self, generator, reply):
        try:
            call = generator.send(reply)
        except StopIteration:
            return
        except Exception as error:  # a real canister traps; the pass is simply over
            self.traps.append((self.t, repr(error)))
            return
        # The management canister answers at once, so the tests' timings stay those of Casals, the realm and the registry.
        latency = (0 if call.target == MANAGEMENT_ID
                   else self.REALM_LATENCY_S if call.target.startswith("realm") else self.CALL_LATENCY_S)
        self.at(self.t + latency, lambda: self._advance(generator, self._answer(call)))

    def run_until(self, until_s):
        while self._events and self._events[0][0] <= until_s:
            when, _seq, action = heapq.heappop(self._events)
            self.t = when
            action()
            self._observe()
        self.t = until_s
        self._observe()

    def _observe(self):
        if not self.observe:
            return
        for job in self.main.DeploymentJob.instances():
            seen = self.history.setdefault(job.name, [])
            if not seen or seen[-1][1] != job.status:
                seen.append((self.t, job.status))

    # -- the world the installer talks to -----------------------------------
    def _answer(self, call):
        self.calls.append(call)
        scripted = self.script.get(call.args[0] if call.method in ("run", "read") else call.method)
        if scripted is not None:
            return scripted(call) if callable(scripted) else scripted
        if call.target == MANAGEMENT_ID:
            return self._management(call)
        if call.target == CASALS_ID:
            return {"Ok": json.dumps(self._casals(call))}
        if call.target == FILE_REGISTRY_ID:
            return {"Ok": json.dumps(self._file_registry(call))}
        if call.target == REGISTRY_ID:
            if self.registry_down:
                return {"Err": "IC0508: canister is stopped"}
            return {"Ok": self._registry(call)}
        if call.method == "list_permitted":  # the realm's frontend asset canister
            backend = call.target.replace("-frontend", "-backend")
            return {"Ok": f'(vec {{ principal "{backend}" }})'}
        if call.method == "list_pinned_directories":  # the frontend lists what its realm pinned there
            return {"Ok": "(vec { " + "; ".join(f'"{p}"' for p in self.pinned.get(call.target, [])) + " })"}
        if call.method == "read" and call.args[0] == "status":
            return {"Ok": json.dumps({"ok": True, "status": self.realm_status, "version": self.realm_version,
                                      **({"installs_by_checksum": True} if self.realm_checks_checksums else {})})}
        refusal = self.realm_refuses(call) if self.realm_refuses else None
        if refusal:
            return {"Ok": json.dumps({"ok": False, "error": refusal})}
        if call.method == "run" and call.args[0] in ("setup_state", "setup_step"):
            args = json.loads(call.args[1] or "{}")
            if call.args[0] == "setup_step" and args.get("step") == "trust_policy" and "trusted_approvers" in args:
                self.trusted_approvers[call.target] = list(args["trusted_approvers"])  # replaces, as the realm does
            return {"Ok": json.dumps({"ok": True, "status": self.realm_status,
                                      "realm": {"trusted_approvers": self.trusted_approvers.get(call.target, [])}})}
        if call.method == "run" and call.args[0] == "frontend_pin":  # the realm pins its folders on its frontend
            frontend = call.target.replace("-backend", "-frontend")
            self.pinned[frontend] = ["/ext/", "/custom/"]
            return {"Ok": json.dumps({"ok": True, "frontend": frontend, "pinned": self.pinned[frontend]})}
        return {"Ok": json.dumps({"ok": True})}

    def _file_registry(self, call):
        if call.method == "get_file_chunk_icc":
            namespace, path, offset, _length = call.args
            data = self.files.get((namespace, path))
            if data is None:
                return {"error": f"Not found: {namespace}/{path}"}
            start = int(offset or 0)
            chunk = data[start:start + self.chunk_bytes]
            return {"content_b64": base64.b64encode(chunk).decode(), "offset": start, "length": len(chunk),
                    "total_size": len(data), "eof": start + len(chunk) >= len(data)}
        if call.method == "get_extension_manifest":
            args = json.loads(call.args[0])
            manifest = self.manifests.get((args.get("ext_id"), args.get("version")))
            return manifest if manifest is not None else {"error": "not found"}
        if call.method == "latest_version":
            return {"latest": "9.9.9"}
        return {"error": f"no {call.method} here"}

    def _management(self, call):
        if call.method == "raw_rand":
            if self.raw_rand_fails:
                return {"Err": "raw_rand is not available"}
            self._random_calls += 1
            return {"Ok": hashlib.sha256(f"random {self._random_calls}".encode()).digest()}
        if call.method == "canister_status":
            return {"Ok": {"module_hash": None, "cycles": 10**13}}
        if call.method == "take_canister_snapshot":
            return {"Ok": {"id": b"\x01"}}
        return {"Ok": None}

    def _casals(self, call):
        if call.method == "stand_create":
            stand = json.loads(call.args[0])["name"]
            created = stand not in self.stands
            self.stands.setdefault(stand, self.t)
            return {"ok": True, "created": created}
        if call.method == "orchestra_get":
            stand = json.loads(call.args[0]).get("stand")
            if stand is not None:
                return self._orchestra(stand)
            trees = [self._orchestra(name) for name in self.stands]  # the whole tree: every stand declared
            return {"ok": True, "canisters": [c for t in trees for c in t["canisters"]],
                    "stands": [s for t in trees for s in t["stands"]]}
        if call.method == "subnet_list":
            if self.subnets is None:
                return {"ok": False, "error": "not a reader of this orchestra"}
            return {"ok": True, "subnets": list(self.subnets)}
        if call.method == "stand_destroy":  # as Casals' stands.stand_destroy answers it
            if "stand.delete" not in self.casals_grants:
                return {"ok": False, "error": "unauthorized: needs stand.delete"}
            stand = json.loads(call.args[0])["stand"]
            return {"ok": True, "swept": 2 if self.stands.pop(stand, None) is not None else 0}
        return {"ok": True}

    def _orchestra(self, stand):
        declared_at = self.stands.get(stand)
        if declared_at is None:
            return {"ok": True, "canisters": [], "stands": []}
        built = self.t - declared_at >= self.STAND_BUILD_S
        members = [
            {"name": f"{stand}-{kind}", "stand": stand, "canister_id": f"realm-{stand}-{kind}", "status": "ready"}
            for kind in ("backend", "frontend")
        ] if built else []
        return {"ok": True, "canisters": members, "stands": [{"name": stand, "built_at": self.t if built else 0}]}

    def _registry(self, call):
        from realm_registry_backend.core import env_config

        job_id = call.args[0]
        settle = {
            "deployment_failed": ("failed", lambda: env_config.settle_deployment_failed(job_id, call.args[1], INSTALLER_ID)),
            "deployment_succeeded": ("succeeded", lambda: env_config.settle_deployment_succeeded(
                job_id, INSTALLER_ID, call.args[1], DEPLOYMENT_COST)),
            "deployment_retried": ("retried", lambda: env_config.settle_deployment_retried(
                job_id, INSTALLER_ID, call.args[1], DEPLOYMENT_COST)),
        }.get(call.method)
        if settle is None:
            return "ok"  # register_realm, claim_slug
        outcome, run = settle
        reply = run()
        self.settlements.setdefault(job_id, []).append(outcome if reply["success"] else f"{outcome} (refused)")
        return json.dumps(reply)


def said(ok=True, **fields):
    """The reply of a realm's operation: ``{"ok": ..., **fields}`` as the JSON text of an answered call."""
    return {"Ok": json.dumps({"ok": ok, **fields})}


def refused(error):
    return said(ok=False, error=error)


def in_turn(*replies):
    """A ``script`` entry that gives these replies one after the other."""
    left = iter(replies)
    return lambda _call: next(left)


def simulate(installer, *, realms, request_gap_s=3, heartbeat_phase_s=None, run_s=900, setup=None, kick_passes=True,
             realm_fields=None, realm_refuses=None, manifest_fields=None, before=None, cycles_checked=False):
    """Request ``realms`` a few seconds apart and let the installer run; return the simulated IC.

    ``heartbeat_phase_s`` places the installer's first provision heartbeat
    (it was armed when the canister last started, so its phase against a
    request is arbitrary). ``setup(sim)`` may schedule extra events with
    ``sim.at(seconds, action)`` before the run starts. ``kick_passes=False``
    records the provision kicks the installer arms (``sim.provision_kicks``)
    without running the passes, to look at the heartbeat alone. ``realm_fields`` go into each
    manifest's ``realm``, ``manifest_fields`` into the manifest itself; ``realm_refuses(call)`` gives the error a
    realm backend answers a call with, or None to accept it. ``before(sim)`` sets up the simulated world (the file
    registry's files, the realms' version) before the first request. ``cycles_checked`` runs the installer's own cycles
    preflight, on the report ``sim.script["cycles_get"]`` answers.
    """
    sim = SimulatedIC(installer)
    sim.realm_fields = dict(realm_fields or {})
    sim.manifest_fields = dict(manifest_fields or {})
    if before:
        before(sim)
    sim.realm_refuses = realm_refuses
    installer.ic = sim
    installer.Duration = lambda seconds: seconds
    installer.Principal = _FakePrincipal
    # The simulated world names its principals; the fixture puts the real check back.
    _check_principals_with(_named_principal)
    installer.CasalsService = installer.RealmRegistryService = installer.RealmTargetService = _FakeService
    installer.FileRegistryService = _FakeService
    installer.management_canister = _FakeService(MANAGEMENT_ID)
    installer._cycles_preflight_gen = (
        installer._real_cycles_preflight_gen if cycles_checked else lambda manifest, cfg: iter(()))
    real_kick = installer._real_schedule_provision_kick  # never the wrapper of an earlier simulation
    def schedule_kick(job_id, delay_s=0):
        sim.provision_kicks.append(job_id)
        if kick_passes:
            real_kick(job_id, delay_s)

    installer._schedule_provision_kick = schedule_kick

    from realm_registry_backend.api import credits
    from realm_registry_backend.core import env_config

    env_config.apply_env_config({"installer_id": INSTALLER_ID, "can_test_mode": False})
    for number in range(realms):
        credits.add_user_credits(f"{FOUNDER}-{number}", STARTING_CREDITS)

    installer.apply_installer_config({
        "provision_via_casals": True,
        "casals_canister_id": CASALS_ID,
        "registry_principal": REGISTRY_ID,
        "file_registry_id": FILE_REGISTRY_ID,
    })
    installer._arm_provision_heartbeat(heartbeat_phase_s or 0)

    for number in range(realms):
        sim.at(number * request_gap_s, lambda number=number: sim.run(
            _request_deployment(installer, number, sim.realm_fields, sim.manifest_fields)))
    if setup:
        setup(sim)
    sim.run_until(run_s)
    return sim


def _request_deployment(installer, number, realm_fields=None, manifest_fields=None):
    """What the registry's request_deployment does: enqueue the job, then hold the credits for it."""
    from realm_registry_backend.api import credits

    founder = f"{FOUNDER}-{number}"
    manifest = {
        "network": "local",
        "realm": {"name": f"realm {number}", **(realm_fields or {})},
        "casals": {"section": "Deployments"},
        "registry_canister_id": REGISTRY_ID,
        "file_registry_canister_id": FILE_REGISTRY_ID,
        "requesting_principal": f"{FOUNDER}-{number}",
        "founder": f"{FOUNDER}-{number}",
        **(manifest_fields or {}),
    }
    result = yield from installer.enqueue_deployment(json.dumps(manifest))
    if "Err" in result:  # the registry answers its caller with the refusal and holds nothing
        installer.ic.refused.append(result["Err"]["message"])
        return
    held = credits.create_deployment_hold(founder, result["Ok"]["job_id"], DEPLOYMENT_COST, "Realm deployment")
    assert held["success"], held
