# ============================================================================
# WASI stdlib compatibility patches — must run BEFORE any imports.
# ============================================================================
import sys as _wsys

import builtins as _bi
if not hasattr(_bi, 'open'):
    def _stub_open(*a, **kw):
        raise OSError("open() not available in WASI")
    _bi.open = _stub_open
del _bi

_os = _wsys.modules.get('os')
if _os is None or not hasattr(_os, 'path') or not hasattr(getattr(_os, 'path', None) or _os, 'exists'):
    if _os is None:
        _os = type(_wsys)('os')
        _os.__file__ = '<wasi-stub>'
        _os.__path__ = []
        _os.__package__ = 'os'
        _wsys.modules['os'] = _os
    class _FakePath:
        sep = '/'
        def exists(self, p): return False
        def join(self, *a): return '/'.join(a)
        def dirname(self, p): return p.rsplit('/', 1)[0] if '/' in p else ''
        def basename(self, p): return p.rsplit('/', 1)[-1]
        def isfile(self, p): return False
        def isdir(self, p): return False
        def abspath(self, p): return p
        def expanduser(self, p): return p
        def normpath(self, p): return p
        def realpath(self, p): return p
        def splitext(self, p):
            i = p.rfind('.')
            return (p[:i], p[i:]) if i > 0 else (p, '')
    _os.path = _FakePath()
    if not hasattr(_os, 'sep'): _os.sep = '/'
    if not hasattr(_os, 'getcwd'): _os.getcwd = lambda: '/'
    if not hasattr(_os, 'environ'): _os.environ = {}
    if not hasattr(_os, 'listdir'): _os.listdir = lambda p='/': []
    if not hasattr(_os, 'makedirs'): _os.makedirs = lambda p, exist_ok=False: None
    if not hasattr(_os, 'remove'): _os.remove = lambda p: None
    if not hasattr(_os, 'urandom'):
        import random as _osrnd
        _os.urandom = lambda n: bytes(_osrnd.getrandbits(8) for _ in range(n))
        del _osrnd
del _os

_dc = _wsys.modules.get('dataclasses')
if _dc and getattr(_dc, '__file__', '') == '<frozen dataclasses>':
    def _real_dataclass(cls=None, **kw):
        def _wrap(c):
            ann = {}
            for _b in reversed(c.__mro__):
                ann.update(getattr(_b, '__annotations__', {}))
            if ann and '__init__' not in c.__dict__:
                _fs = list(ann.keys())
                _ds = {n: getattr(c, n) for n in _fs if n in c.__dict__}
                def _mkinit(fs, ds):
                    def __init__(self, *args, **kwargs):
                        for i, f in enumerate(fs):
                            if i < len(args): object.__setattr__(self, f, args[i])
                            elif f in kwargs: object.__setattr__(self, f, kwargs[f])
                            elif f in ds:
                                v = ds[f]
                                object.__setattr__(self, f, v() if callable(v) else v)
                            else: raise TypeError(f"{c.__name__}() missing: '{f}'")
                    return __init__
                c.__init__ = _mkinit(_fs, _ds)
            if '__repr__' not in c.__dict__ and ann:
                _fs = list(ann.keys())
                def _mkrepr(fs):
                    def __repr__(self):
                        return f'{type(self).__name__}({", ".join(f"{f}={getattr(self, f, None)!r}" for f in fs)})'
                    return __repr__
                c.__repr__ = _mkrepr(_fs)
            return c
        return _wrap if cls is None else _wrap(cls)
    _dc.dataclass = _real_dataclass
del _dc

import traceback as _tb
if not hasattr(_tb, 'format_exc'):
    def _format_exc(limit=None, chain=True, _s=_wsys):
        ei = _s.exc_info()
        if ei[1] is None: return ''
        parts = [f'{type(ei[1]).__name__}: {ei[1]}']
        tb = ei[2]
        frames = []
        while tb:
            f = tb.tb_frame
            frames.append(f'  File "{f.f_code.co_filename}", line {tb.tb_lineno}, in {f.f_code.co_name}')
            tb = tb.tb_next
        if frames:
            parts.insert(0, 'Traceback (most recent call last):')
            for fr in frames: parts.insert(-1, fr)
        return '\n'.join(parts)
    _tb.format_exc = _format_exc
    _tb.format_exception = lambda tp, val, tb, **kw: [_format_exc()]
    _tb.print_exc = lambda **kw: print(_format_exc())
del _tb

import random as _rnd
if not hasattr(_rnd, 'getrandbits'):
    _c = [0]
    def _getrandbits(k, _c=_c):
        _c[0] += 1
        return hash((_c[0], id(_c))) & ((1 << k) - 1)
    _rnd.getrandbits = _getrandbits
    if not hasattr(_rnd, 'randint'):
        _rnd.randint = lambda a, b: a + (_getrandbits(32) % (b - a + 1))
del _rnd

import hashlib as _hl
if not hasattr(_hl, 'sha256'):
    _K = [0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
          0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
          0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
          0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
          0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
          0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
          0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
          0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2]
    class _Sha256:
        def __init__(self, data=b''):
            self._h = [0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19]
            self._buf, self._count = b'', 0
            if data: self.update(data)
        def _rr(self, x, n): return ((x >> n) | (x << (32 - n))) & 0xffffffff
        def _compress(self, block):
            w = [int.from_bytes(block[i:i+4], 'big') for i in range(0, 64, 4)]
            for i in range(16, 64):
                s0 = self._rr(w[i-15],7) ^ self._rr(w[i-15],18) ^ (w[i-15]>>3)
                s1 = self._rr(w[i-2],17) ^ self._rr(w[i-2],19) ^ (w[i-2]>>10)
                w.append((w[i-16]+s0+w[i-7]+s1) & 0xffffffff)
            a,b,c,d,e,f,g,h = self._h
            for i in range(64):
                S1 = self._rr(e,6)^self._rr(e,11)^self._rr(e,25)
                t1 = (h+S1+(e&f^(~e)&g)+_K[i]+w[i]) & 0xffffffff
                S0 = self._rr(a,2)^self._rr(a,13)^self._rr(a,22)
                t2 = (S0+(a&b^a&c^b&c)) & 0xffffffff
                h,g,f,e,d,c,b,a = g,f,e,(d+t1)&0xffffffff,c,b,a,(t1+t2)&0xffffffff
            for i,v in enumerate([a,b,c,d,e,f,g,h]):
                self._h[i] = (self._h[i]+v) & 0xffffffff
        def update(self, data):
            if isinstance(data, str): data = data.encode('utf-8')
            self._buf += data; self._count += len(data)
            while len(self._buf) >= 64:
                self._compress(self._buf[:64]); self._buf = self._buf[64:]
        def digest(self):
            buf = self._buf + b'\x80'
            buf += b'\x00' * ((55 - len(self._buf)) % 64)
            buf += (self._count * 8).to_bytes(8, 'big')
            h = list(self._h); tmp = _Sha256.__new__(_Sha256)
            tmp._h, tmp._buf, tmp._count = h, b'', 0
            for i in range(0, len(buf), 64): tmp._compress(buf[i:i+64])
            return b''.join(v.to_bytes(4, 'big') for v in tmp._h)
        def hexdigest(self): return self.digest().hex()
        def copy(self):
            c = _Sha256.__new__(_Sha256)
            c._h, c._buf, c._count = list(self._h), self._buf, self._count
            return c
    _hl.sha256 = lambda data=b'': _Sha256(data)
    _hl.new = lambda name, data=b'': _Sha256(data) if name == 'sha256' else None
del _hl

import math as _ma
if not hasattr(_ma, 'ceil'):
    _ma.ceil = lambda x: int(x) if x == int(x) else int(x) + (1 if x > 0 else 0)
    _ma.floor = lambda x: int(x) if x >= 0 or x == int(x) else int(x) - 1
    _ma.fabs = lambda x: x if x >= 0 else -x
    _ma.sqrt = lambda x: x ** 0.5
    _ma.pi, _ma.e = 3.141592653589793, 2.718281828459045
    _ma.inf, _ma.nan = float('inf'), float('nan')
del _ma
del _wsys
# ============================================================================
# End WASI stdlib compatibility patches
# ============================================================================

# Only "shell", which answers controllers alone: the stored rows are read through the canister's own methods,
# which check the caller.
__basilisk_features__ = ["shell"]

import json
import traceback
from typing import Tuple

from api.credits import (
    add_user_credits, capture_deployment_hold, create_deployment_hold,
    deduct_user_credits, get_billing_status, get_user_credits,
    PROVISIONAL_PREFIX, drop_orphaned_provisional_holds, drop_provisional_hold, fill_history, get_user_transactions,
    init_history, move_deployment_hold,
)
from api.registry import (
    complete_realm_setup, count_registered_realms, get_registered_realm,
    list_registered_realms, register_realm_by_caller, registration_ids, remove_registered_realm,
)
from api.slugs import (
    claim_slug_by_caller,
    list_pending_pretty_hostnames as list_pending_pretty_hostnames_impl,
    mark_pretty_hostname_status,
    resolve_slug_json,
)
from api.status import get_status
from api import activity, activity_poll
from api.listings import (
    bounded_count,
    get_listing_details,
    init_details as init_listing_details,
    list_listings as list_listings_impl,
    publish_listing,
)
from _cdk import (
    Async, CallResult, Duration, Func, Opt, Principal, Query, Record, Service,
    StableBTreeMap, Variant, Vec, blob, float64, ic, init, match, nat,
    nat16, nat64, post_upgrade, query, service_query, service_update, text, update, void,
)
from ic_python_db import Database
from ic_python_logging import get_logger
from core.legal_texts import get_legal_text as read_legal_text, init_legal_texts, set_legal_text
from core.models import ActivatedPrincipal, InvitationCode, RegistryConfig, VersionInfo
from core.release_versions import (
    BRANCH_VERSION,
    PACKAGES_LOCK,
    PACKAGES_LOCK_SHA256,
    deployment_gos_version,
    deployment_list_error,
    deployment_version_error,
    is_offered_release,
    packages_lock_sha256_error,
)

# ── Inter-canister: realm_installer ────────────────────────────────────

class RInstallerError(Record):
    message: text
    traceback: text

class REnqueueOk(Record):
    job_id: text
    status: text
    realm_name: text
    network: text

class RResultEnqueue(Variant, total=False):
    Ok: REnqueueOk
    Err: RInstallerError

class RProvisionOk(Record):
    job_id: text
    status: text
    stand: text
    backend_canister_id: text
    frontend_canister_id: text

class RResultProvision(Variant, total=False):
    Ok: RProvisionOk
    Err: RInstallerError

class RealmInstallerService(Service):
    @service_update
    def enqueue_deployment(self, manifest_json: text) -> RResultEnqueue: ...
    @service_update
    def cancel_deployment(self, job_id: text) -> text: ...
    @service_update
    def provision_via_casals(self, job_id: text) -> RResultProvision: ...

# ── Inter-canister: a realm's public reads (activity feed) ─────────────

class RealmReadService(Service):
    """A Realms GOS backend's generic query: a read operation by name, JSON text in and out."""
    _arg_types = {"read": "text"}
    @service_query
    def read(self, name: text, args: text) -> text: ...

# ── Candid types (must be in main.py for basilisk .did generator) ──────

class UserCreditsRecord(Record):
    principal_id: text
    balance: nat64
    total_purchased: nat64
    total_spent: nat64

class CreditTransactionRecord(Record):
    id: text
    principal_id: text
    amount: nat64
    transaction_type: text
    description: text
    stripe_session_id: text
    timestamp: float64

class GetCreditsResult(Variant, total=False):
    Ok: UserCreditsRecord
    Err: text

class AddCreditsResult(Variant, total=False):
    Ok: UserCreditsRecord
    Err: text

class DeductCreditsResult(Variant, total=False):
    Ok: UserCreditsRecord
    Err: text

class TransactionHistoryResult(Variant, total=False):
    Ok: Vec[CreditTransactionRecord]
    Err: text

class RealmRecord(Record):
    id: text
    name: text
    url: text
    backend_url: text
    logo: text
    users_count: nat64
    created_at: float64
    frontend_canister_id: text
    listing_status: text
    unlisted: Opt[bool]

class AddRealmResult(Variant, total=False):
    Ok: text
    Err: text

class GetRealmResult(Variant, total=False):
    Ok: RealmRecord
    Err: text

class StatusRecord(Record):
    version: text
    commit: text
    commit_datetime: text
    status: text
    realms_count: nat64
    dependencies: Vec[text]
    python_version: text

class GetStatusResult(Variant, total=False):
    Ok: StatusRecord
    Err: text

class BillingStatusRecord(Record):
    users_count: nat64
    total_balance: nat64
    total_purchased: nat64
    total_spent: nat64

class GetBillingStatusResult(Variant, total=False):
    Ok: BillingStatusRecord
    Err: text

class VersionInfoRecord(Record):
    version: text
    backend_wasm_url: text
    frontend_tar_url: text
    backend_wasm_hash: text
    frontend_tar_hash: text
    published_at: float64

class UpgradeResult(Variant, total=False):
    Ok: text
    Err: text

class GenericResult(Variant, total=False):
    Ok: text
    Err: text

# ── HTTP interface types (GET /version — gos-as-a-service#39) ──────────

Header = Tuple[str, str]

class HttpRequest(Record):
    method: text
    url: text
    headers: Vec["Header"]
    body: blob

class HttpResponseIncoming(Record):
    status_code: nat16
    headers: Vec["Header"]
    body: blob
    streaming_strategy: Opt[text]
    upgrade: Opt[bool]

# ── Storage ────────────────────────────────────────────────────────────

storage = StableBTreeMap[str, str](memory_id=1, max_key_size=200, max_value_size=2000)
Database.init(db_storage=storage, audit_enabled=True)
listing_details = StableBTreeMap[str, str](memory_id=2, max_key_size=64, max_value_size=400_000)
init_listing_details(listing_details)
# The activity poller's due times (one short row per realm) and the realm answers it keeps (api.activity_poll).
activity_due = StableBTreeMap[str, str](memory_id=3, max_key_size=64, max_value_size=64)
activity_snapshots = StableBTreeMap[str, str](memory_id=4, max_key_size=64, max_value_size=32_000)
# Each account's transactions in order (api.credits): keys "<principal>#<n>", values row ids.
account_history = StableBTreeMap[str, str](memory_id=5, max_key_size=96, max_value_size=32)
init_history(account_history)
# The legal texts a controller set (core.legal_texts).
legal_texts = StableBTreeMap[str, str](memory_id=6, max_key_size=32, max_value_size=60_000)
init_legal_texts(legal_texts)
activity_poll.init_poll(activity_due, activity_snapshots)
logger = get_logger("main")

DEPLOYMENT_COST_CREDITS = 5
UPGRADE_COST_CREDITS = 5
UPGRADES_REFUSED = "Upgrades asked for by a realm are not available yet: only a controller may start one for now."
MIN_CYCLES_FOR_UPGRADE = 1_000_000_000_000  # 1T cycles

_NETWORK_FOR_CANISTER = {}  # populated from realm records

_INVITATION_MODE_KEY = "invitation_code_mode"


def _is_invitation_mode() -> bool:
    cfg = RegistryConfig["key", _INVITATION_MODE_KEY]
    return cfg is not None and cfg.value == "true"


def _realm_record(r: dict) -> RealmRecord:
    return RealmRecord(
        id=r.get("id", ""), name=r.get("name", ""),
        url=r.get("url", ""), backend_url=r.get("backend_url", ""),
        logo=r.get("logo", ""), users_count=bounded_count(r.get("users_count")),
        created_at=float(r.get("created_at", 0.0)),
        frontend_canister_id=r.get("frontend_canister_id", ""),
        listing_status=r.get("listing_status") or "live",
        unlisted=bool(r.get("unlisted", False)),
    )


def _credits_record(c: dict) -> UserCreditsRecord:
    return UserCreditsRecord(
        principal_id=c["principal_id"], balance=c["balance"],
        total_purchased=c["total_purchased"], total_spent=c["total_spent"],
    )


@init
def init_canister(config_json: text = "") -> void:
    """Optional init JSON: {portal_url?, billing_url?, can_test_mode?, installer_id?}."""
    if config_json and config_json.strip():
        from core.env_config import apply_env_config_from_json

        result = apply_env_config_from_json(config_json)
        logger.info(f"init env config: {result}")
    fill_history()
    _arm_activity_timer()
    logger.info("Realm Registry canister initialized")


@post_upgrade
def post_upgrade_canister() -> void:
    fill_history()  # the transactions stored before the histories existed
    drop_orphaned_provisional_holds()  # no request outlives an upgrade
    activity_poll.watch_every_realm(_now_s())
    _arm_activity_timer()  # timers do not survive an upgrade

# ── Activity feed (api.activity) ───────────────────────────────────────

_activity_timer = None


def _now_s() -> int:
    return int(ic.time() / 1_000_000_000)


def _arm_activity_timer() -> None:
    global _activity_timer
    if _activity_timer is not None:
        ic.clear_timer(_activity_timer)
    _activity_timer = ic.set_timer_interval(Duration(activity_poll.config()["tick_seconds"]), _activity_tick)


def _activity_tick():
    try:
        yield from activity_poll.poll_tick(_now_s(), _read_realm)
    except Exception as e:
        logger.error(f"activity tick: {e}\n{traceback.format_exc()}")


def _read_realm(realm_id: str, name: str):
    return RealmReadService(Principal.from_str(realm_id)).read(name, "{}")


@query
def list_activity(from_id: nat, count: nat) -> text:
    """A page of the activity feed, newest first (at most 50 entries): ``from_id`` 0 for the newest, then ``next``,
    which is null on the last page. Each entry is data: ``kind``, ``realm_id``, ``realm_name``, ``at`` (unix
    seconds) and ``values``. An entry about an unlisted realm names no realm and has only its day as ``at``. Entries of a
    realm that is no longer listed are left out, so a page can be short while ``next`` is set."""
    try:
        return json.dumps(activity.list_activity(int(from_id), int(count)))
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})


@update
def configure_activity(args: text) -> text:
    """Controller-only. The activity poller's settings, each optional: {tick_seconds, batch, status_every,
    numbers_every} (seconds; batch is the most realms a tick reads, 0 pauses polling). Returns them all and
    ``calls_out``, the realms whose call has not returned; ``{}`` changes nothing. See api/activity_poll.py on
    upgrading the registry."""
    try:
        if not ic.is_controller(ic.caller()):
            return json.dumps({"success": False, "error": "Only controllers can configure the activity feed"})
        params = json.loads(args) if args else {}
        if not isinstance(params, dict):
            return json.dumps({"success": False, "error": "Expected a JSON object"})
        result = activity_poll.set_config(params)
        if result["success"] and "tick_seconds" in params:
            _arm_activity_timer()
        return json.dumps(result)
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})

# ── Registry endpoints ─────────────────────────────────────────────────

@query
def status() -> GetStatusResult:
    try:
        s = get_status()
        return {"Ok": StatusRecord(
            version=s["version"], commit=s["commit"],
            commit_datetime=s["commit_datetime"], status=s["status"],
            realms_count=s["realms_count"], dependencies=s["dependencies"],
            python_version=s["python_version"],
        )}
    except Exception as e:
        return {"Err": str(e)}

# ── HTTP interface (GET /version — gos-as-a-service#39) ────────────────

@query
def http_request(req: HttpRequest) -> HttpResponseIncoming:
    """Upgrade to an update call so the /version response is certified."""
    return {
        "status_code": 200,
        "headers": [],
        "body": b"",
        "streaming_strategy": None,
        "upgrade": True,
    }

@update
def http_request_update(req: HttpRequest) -> HttpResponseIncoming:
    """Serve GET /version (build provenance) over the IC HTTP interface."""
    from api.status import version_http_response

    return version_http_response(req)

@query
def list_realms() -> Vec[RealmRecord]:
    try:
        return [_realm_record(r) for r in list_registered_realms()]
    except Exception:
        return []

@update
def register_realm(name: text, url: text, logo: text,
                   backend_url: text = "", canister_ids_json: text = "{}") -> AddRealmResult:
    try:
        frontend_id, realm_id_override, unlisted = registration_ids(canister_ids_json)
        result = register_realm_by_caller(
            name, url, logo, backend_url,
            frontend_canister_id=frontend_id, realm_id_override=realm_id_override, unlisted=unlisted,
        )
        return {"Ok": result["message"]} if result["success"] else {"Err": result["error"]}
    except Exception as e:
        return {"Err": str(e)}

@query
def get_realm(realm_id: text) -> GetRealmResult:
    try:
        result = get_registered_realm(realm_id)
        if result["success"]:
            return {"Ok": _realm_record(result["realm"])}
        return {"Err": result["error"]}
    except Exception as e:
        return {"Err": str(e)}

@update
def remove_realm(realm_id: text) -> AddRealmResult:
    try:
        result = remove_registered_realm(realm_id)
        return {"Ok": result["message"]} if result["success"] else {"Err": result["error"]}
    except Exception as e:
        return {"Err": str(e)}

@query
def realm_count() -> nat64:
    return count_registered_realms()

# ── Listings (directory and globe) ─────────────────────────────────────

@update
def listing_publish(args: text) -> text:
    """Create or update a listing. A realm publishes its own (no ``id``, or its
    principal); a ``listing_publishers`` principal publishes listings with no
    canister under ids of lowercase words joined by dashes.

    args JSON: {id?, name?, logo?, stage?, users_count?, last_activity_at?,
    manifesto?, zones?: [{h3_index, user_count, name?, location_name?, zone_type?}],
    zones_append?, unlisted?}. Fields left out keep their value; ``zones`` replaces the
    zone list unless ``zones_append`` is true; ``unlisted`` (true or false) keeps the
    listing out of the directory and the globe, or puts it back. ``users_count`` and a
    zone's ``user_count`` are at most 10^10, ``last_activity_at`` at most a day ahead of
    the registry's clock.
    """
    try:
        payload = json.loads(args) if args else {}
        if not isinstance(payload, dict):
            return json.dumps({"success": False, "error": "Expected a JSON object"})
        return json.dumps(publish_listing(
            payload, str(ic.caller()), ic.is_controller(ic.caller()),
            float(ic.time() / 1_000_000_000),
        ))
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})

@query
def list_listings(from_id: nat, count: nat) -> text:
    """A page of listing summaries (at most 50). Pass ``next`` back as from_id;
    it is null on the last page. ``revision`` changes when the details do.
    Unlisted listings are left out (a page can be short while ``next`` is set);
    ``unlisted`` counts the ones this page left out."""
    try:
        return json.dumps(list_listings_impl(int(from_id), int(count)))
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})

@query
def get_listings(ids_json: text) -> text:
    """Manifesto, zones and revision for up to 10 listing ids (JSON list), at most a
    million bytes of them: ``rest`` names the ids left out for that, to ask for again."""
    try:
        return json.dumps(get_listing_details(json.loads(ids_json or "[]")))
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})

@update
def realm_setup_completed(args: text) -> text:
    """Called by a realm backend when creator setup finishes.

    Args (JSON): {"realm_backend_canister_id": "<backend principal>"}.
    Caller must match the recorded backend canister id for that realm.
    """
    try:
        params = json.loads(args) if args else {}
        backend_id = params.get("realm_backend_canister_id", "")
        return json.dumps(complete_realm_setup(backend_id))
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})

# ── Federation slug endpoints (portal routing) ─────────────────────────

@update
def claim_slug(
    slug: text,
    frontend_canister_id: text = "",
    realm_id: text = "",
    portal_base_url: text = "",
    pretty_hostname: text = "",
    gos_implementation: Opt[text] = None,
    gos_version: Opt[text] = None,
    ggg_conformance: Opt[text] = None,
    loader_profile: Opt[text] = None,
) -> GenericResult:
    try:
        result = claim_slug_by_caller(
            slug,
            frontend_canister_id,
            realm_id,
            portal_base_url,
            pretty_hostname,
            gos_implementation=gos_implementation or ""
            if gos_implementation is not None
            else "",
            gos_version=gos_version or "" if gos_version is not None else "",
            ggg_conformance=ggg_conformance or ""
            if ggg_conformance is not None
            else "",
            loader_profile=loader_profile or ""
            if loader_profile is not None
            else "",
        )
        if result["success"]:
            return {"Ok": json.dumps(result)}
        return {"Err": result["error"]}
    except Exception as e:
        return {"Err": str(e)}

@update
def resolve_slug(slug: text) -> GenericResult:
    """Consensus-backed slug resolution — must not be a query."""
    try:
        return {"Ok": resolve_slug_json(slug)}
    except Exception as e:
        return {"Err": str(e)}

@query
def list_pending_pretty_hostnames() -> text:
    try:
        return json.dumps(list_pending_pretty_hostnames_impl(ic.is_controller(ic.caller())))
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})

@update
def set_pretty_hostname_status(slug: text, status: text) -> GenericResult:
    try:
        result = mark_pretty_hostname_status(slug, status, ic.is_controller(ic.caller()))
        if result["success"]:
            return {"Ok": json.dumps(result)}
        return {"Err": result["error"]}
    except Exception as e:
        return {"Err": str(e)}

# ── Credits endpoints ──────────────────────────────────────────────────

def _account_read_denied(principal_id: text) -> text | None:
    from core.env_config import check_account_reader

    return check_account_reader(str(ic.caller()), principal_id, is_controller=ic.is_controller(ic.caller()))


def _require_billing_service_caller(action: text) -> text | None:
    from core.env_config import check_billing_service_caller

    return check_billing_service_caller(
        ic.caller().to_str(), action, is_controller=ic.is_controller(ic.caller()),
    )


@query
def get_credits(principal_id: text) -> GetCreditsResult:
    """The account's balance: for the principal itself, the billing service or a controller."""
    try:
        denied = _account_read_denied(principal_id)
        if denied:
            return {"Err": denied}
        r = get_user_credits(principal_id)
        return {"Ok": _credits_record(r["credits"])} if r["success"] else {"Err": r["error"]}
    except Exception as e:
        return {"Err": str(e)}

@update
def add_credits(principal_id: text, amount: nat64,
                stripe_session_id: text = "", description: text = "Credit top-up") -> AddCreditsResult:
    try:
        denied = _require_billing_service_caller("add credits")
        if denied:
            return {"Err": denied}
        from api.listings import looks_like_principal

        # The account is a principal, and one that can sign in: its history is keyed by it (api.credits).
        if not looks_like_principal(principal_id) or principal_id == "2vxsx-fae":
            return {"Err": "Credits go to the principal of an account that can sign in"}
        r = add_user_credits(principal_id, int(amount), stripe_session_id, description)
        return {"Ok": _credits_record(r["credits"])} if r["success"] else {"Err": r["error"]}
    except Exception as e:
        return {"Err": str(e)}

@update
def issue_voucher(args: text) -> text:
    """Controller-only. One JSON text: {"checksum","credits"}.

    Casals ``call_canister`` sends a single text argument. The plaintext code
    is never sent.
    """
    try:
        from api.vouchers import issue_voucher as _issue

        payload = json.loads(args) if args else {}
        if not isinstance(payload, dict):
            return json.dumps({"success": False, "error": "expected a JSON object"})
        return json.dumps(_issue(
            payload.get("checksum", ""),
            int(payload.get("credits")),
            is_controller=ic.is_controller(ic.caller()),
        ))
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})

@update
def redeem_voucher(code: text) -> text:
    """Hash the caller's code, credit ic.caller(), and mark that checksum used."""
    try:
        from api.vouchers import redeem_voucher as _redeem

        return json.dumps(_redeem(code, ic.caller().to_str()))
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})

@query
def my_voucher_redemptions() -> text:
    """Credits and time for vouchers this caller redeemed. No codes or checksums."""
    try:
        from api.vouchers import redemptions_for

        return json.dumps(redemptions_for(ic.caller().to_str()))
    except Exception as e:
        return json.dumps({"error": str(e)})

@update
def deduct_credits(principal_id: text, amount: nat64,
                   description: text = "Credit spend") -> DeductCreditsResult:
    try:
        denied = _require_billing_service_caller("deduct credits")
        if denied:
            return {"Err": denied}
        r = deduct_user_credits(principal_id, int(amount), description)
        return {"Ok": _credits_record(r["credits"])} if r["success"] else {"Err": r["error"]}
    except Exception as e:
        return {"Err": str(e)}

@query
def get_transactions(principal_id: text, limit: nat64 = 50) -> TransactionHistoryResult:
    """The account's newest transactions: for the principal itself, the billing service or a controller."""
    try:
        denied = _account_read_denied(principal_id)
        if denied:
            return {"Err": denied}
        r = get_user_transactions(principal_id, int(limit))
        if not r["success"]:
            return {"Err": r["error"]}
        return {"Ok": [{
            "id": t["id"], "principal_id": t["principal_id"],
            "amount": abs(t["amount"]), "transaction_type": t["transaction_type"],
            "description": t["description"], "stripe_session_id": t["stripe_session_id"],
            "timestamp": float(t["timestamp"]),
        } for t in r["transactions"]]}
    except Exception as e:
        return {"Err": str(e)}

@query
def billing_status() -> GetBillingStatusResult:
    """Totals over every account: for the billing service or a controller."""
    try:
        from core.env_config import check_billing_reader

        denied = check_billing_reader(str(ic.caller()), is_controller=ic.is_controller(ic.caller()))
        if denied:
            return {"Err": denied}
        r = get_billing_status()
        if not r["success"]:
            return {"Err": r["error"]}
        b = r["billing"]
        return {"Ok": BillingStatusRecord(
            users_count=b["users_count"], total_balance=b["total_balance"],
            total_purchased=b["total_purchased"], total_spent=b["total_spent"],
        )}
    except Exception as e:
        return {"Err": str(e)}

# ── Deployment queue endpoints ─────────────────────────────────────────

@update
def request_deployment(manifest_json: text) -> Async[text]:
    provisional = ""
    try:
        caller = str(ic.caller())
        if caller == "2vxsx-fae":
            return json.dumps({"success": False, "error": "Sign in to request a deployment"})

        if _is_invitation_mode():
            if not ActivatedPrincipal["principal_id", caller]:
                return json.dumps({"success": False,
                    "error": "Account not activated. Please redeem an invitation code first."})

        manifest = json.loads(manifest_json)
        network = manifest.get("network", "")
        realm_name = manifest.get("name", "unknown")

        from core.env_config import get_enabled_gos, get_min_realms_gos_version, is_can_test_mode
        from core.gos_availability import deployment_gos_error

        gos_error = deployment_gos_error(manifest, get_enabled_gos())
        if gos_error:
            return json.dumps({"success": False, "error": gos_error})

        version_error = deployment_version_error(manifest, get_min_realms_gos_version())
        if version_error:
            return json.dumps({"success": False, "error": version_error})

        list_error = deployment_list_error(manifest, packages_lock_for(manifest))
        if list_error:
            return json.dumps({"success": False, "error": list_error})

        skip_credits = is_can_test_mode()
        if not skip_credits:
            cr = get_user_credits(caller)
            if not cr.get("success"):
                return json.dumps({"success": False, "error": cr.get("error", "credit check failed")})
            balance = int((cr.get("credits") or {}).get("balance", 0))
            if balance < DEPLOYMENT_COST_CREDITS:
                return json.dumps({"success": False,
                    "error": f"Insufficient credits: {balance} < {DEPLOYMENT_COST_CREDITS}"})

        from core.env_config import get_installer_id

        installer_id = get_installer_id()  # never one the manifest names
        if not installer_id:
            return json.dumps({
                "success": False,
                "error": "No installer configured (set installer_id via configure)",
            })

        # The creator of a realm is its founder and administrator: the installer gives that
        # principal full rights, so a manifest must not name anybody else.
        manifest["requesting_principal"] = caller
        manifest["founder"] = caller
        manifest["registry_canister_id"] = str(ic.id())
        # Which packages the realm installs is the catalog's list for the version, never the caller's.
        manifest.pop(PACKAGES_LOCK, None)
        lock = packages_lock_for(manifest)
        if lock:
            manifest[PACKAGES_LOCK] = lock

        from core.env_config import apply_env_inheritance

        apply_env_inheritance(manifest)

        # The credits are held before the installer is asked, under a key of this request, so two requests at once
        # cannot both count on the same credits; the hold moves to the job the installer creates, or is released.
        if not skip_credits:
            provisional = _provisional_hold_key()
            hold = create_deployment_hold(caller, provisional, DEPLOYMENT_COST_CREDITS,
                                          f"Realm deployment: {realm_name}", record=False)
            if not hold.get("success"):
                return json.dumps({"success": False, "error": hold.get("error", "hold failed")})

        installer = RealmInstallerService(Principal.from_str(installer_id))
        try:
            call_result: CallResult = yield installer.enqueue_deployment(json.dumps(manifest))
            result = _unwrap_enqueue(call_result)
        except Exception as e:
            result = {"success": False, "error": f"the installer did not answer: {e}"}
        job_id = (result.get("job_id") or "").strip() if result.get("success") else ""
        if result.get("success") and not job_id:
            result = {"success": False, "error": "installer missing job_id"}
        if not result.get("success"):
            if provisional:
                drop_provisional_hold(provisional)
            return json.dumps(result)

        if not skip_credits:
            moved = move_deployment_hold(provisional, job_id)
            if not moved.get("success"):
                drop_provisional_hold(provisional)
                try:
                    yield installer.cancel_deployment(job_id)
                except Exception:
                    pass
                return json.dumps({"success": False, "error": moved.get("error", "hold failed")})
            result["credits_held"] = DEPLOYMENT_COST_CREDITS
        else:
            result["credits_held"] = 0
            result["can_test_mode"] = True

        result["caller"] = caller
        return json.dumps(result)
    except Exception as e:
        if provisional:  # the request ends here: its credits come back
            drop_provisional_hold(provisional)
        return json.dumps({"success": False, "error": str(e)})


def packages_lock_for(manifest: dict):
    """The list of packages a deployment of ``manifest`` installs from, ``{"gos_version", "sha256"}``: the
    ``packages_lock_sha256`` the catalog keeps for the version the manifest names; None when the version has none."""
    version = deployment_gos_version(manifest)
    row = VersionInfo["id", version] if version else None
    if row is None or not row.packages_lock_sha256:
        return None
    return {"gos_version": version, "sha256": row.packages_lock_sha256}


_provisional_holds = 0


def _provisional_hold_key() -> str:
    """A key for the credits a request holds while the installer is asked, unique in this canister: every message
    of a round reads the same time, so a count tells them apart."""
    global _provisional_holds
    _provisional_holds += 1
    return f"{PROVISIONAL_PREFIX}{ic.time()}_{_provisional_holds}"


def _unwrap_enqueue(raw):
    v = raw
    if isinstance(v, dict):
        if v.get("Err") is not None:
            e = v["Err"]
            return {"success": False, "error": e.get("message", str(e)) if isinstance(e, dict) else str(e)}
        if "Ok" in v:
            v = v["Ok"]
    if hasattr(v, "Err") and getattr(v, "Err", None) is not None:
        e = v.Err
        return {"success": False, "error": getattr(e, "message", str(e))}
    if hasattr(v, "Ok"):
        v = v.Ok
    if isinstance(v, dict):
        if v.get("Err") is not None:
            e = v["Err"]
            return {"success": False, "error": e.get("message", str(e)) if isinstance(e, dict) else str(e)}
        if "Ok" in v:
            v = v["Ok"]
        if "job_id" in v:
            return {"success": True, **v}
    if hasattr(v, "job_id"):
        return {"success": True, "job_id": v.job_id, "status": getattr(v, "status", ""),
                "realm_name": getattr(v, "realm_name", ""), "network": getattr(v, "network", "")}
    return {"success": False, "error": f"unexpected response: {str(raw)[:200]}"}


@update
def deployment_failed(job_id: text, reason: text, caller_principal: text = "") -> text:
    try:
        from core.env_config import settle_deployment_failed

        return json.dumps(settle_deployment_failed(job_id, reason, str(ic.caller())))
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})


@update
def deployment_retried(job_id: text, caller_principal: text = "") -> text:
    """The installer retries ``job_id`` of ``caller_principal``, the job's requester: its credits are held again."""
    try:
        from core.env_config import settle_deployment_retried

        return json.dumps(settle_deployment_retried(job_id, str(ic.caller()), caller_principal,
                                                    DEPLOYMENT_COST_CREDITS))
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})


@update
def deployment_succeeded(job_id: text, caller_principal: text = "") -> text:
    try:
        from core.env_config import settle_deployment_succeeded

        return json.dumps(settle_deployment_succeeded(job_id, str(ic.caller()), caller_principal,
                                                      DEPLOYMENT_COST_CREDITS))
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})

@query
def list_unpaid_deployments() -> text:
    """The deployments that succeeded with no credits held for them, oldest first: for a controller."""
    try:
        if not ic.is_controller(ic.caller()):
            return json.dumps({"success": False, "error": "Only controllers can list unpaid deployments"})
        from api.credits import unpaid_deployments

        return json.dumps({"success": True, "deployments": unpaid_deployments()})
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})

# ── Version catalog endpoints ──────────────────────────────────────────

@update
def publish_version(args_json: text) -> UpgradeResult:
    """Publish a new realm version to the catalog. Controller-only.

    args_json: {
        "version": "0.3.5",
        "backend_wasm_url": "https://github.com/.../realm_backend.wasm.gz",
        "frontend_tar_url": "https://github.com/.../realm_frontend.tar.gz",
        "backend_wasm_hash": "<sha256>",
        "frontend_tar_hash": "<sha256>",
        "packages_lock_sha256": "<sha256 of release/0.3.5/packages.lock.json>"
    }

    ``packages_lock_sha256`` is optional: a version published without it has no list of packages, and publishing a
    version again without it keeps the one it has.
    """
    try:
        if not ic.is_controller(ic.caller()):
            return {"Err": "Only controllers can publish versions"}
        params = json.loads(args_json)
        version = params.get("version", "").strip()
        if not version:
            return {"Err": "version is required"}
        lock_sha256 = params.get(PACKAGES_LOCK_SHA256)
        if PACKAGES_LOCK_SHA256 in params:
            error = packages_lock_sha256_error(lock_sha256)
            if error:
                return {"Err": error}
            if version.startswith("v"):
                return {"Err": f"a version with a list of packages is written without a leading v ({version[1:]}, "
                               f"not {version}), as its list's gos_version and its path release/<version>/ are"}

        now = float(ic.time() / 1_000_000_000)  # basilisk's frozen time.time() (up to v0.17) returns 0
        for vi in VersionInfo.instances():
            if vi.is_latest:
                vi.is_latest = False

        activity.version_published(version, params.get("backend_wasm_url", ""))
        existing = VersionInfo["id", version]
        if existing:
            existing.backend_wasm_url = params.get("backend_wasm_url", "")
            existing.frontend_tar_url = params.get("frontend_tar_url", "")
            existing.backend_wasm_hash = params.get("backend_wasm_hash", "")
            existing.frontend_tar_hash = params.get("frontend_tar_hash", "")
            if lock_sha256 is not None:
                existing.packages_lock_sha256 = lock_sha256
            existing.is_latest = True
            existing.published_at = now
        else:
            VersionInfo(
                id=version, version=version,
                backend_wasm_url=params.get("backend_wasm_url", ""),
                frontend_tar_url=params.get("frontend_tar_url", ""),
                backend_wasm_hash=params.get("backend_wasm_hash", ""),
                frontend_tar_hash=params.get("frontend_tar_hash", ""),
                packages_lock_sha256=lock_sha256 or "",
                is_latest=True, published_at=now,
            )
        logger.info(f"Published version {version}")
        return {"Ok": json.dumps({"success": True, "version": version})}
    except Exception as e:
        return {"Err": str(e)}


@query
def get_latest_version() -> UpgradeResult:
    """Get the latest published realm version info."""
    try:
        for vi in VersionInfo.instances():
            if vi.is_latest:
                return {"Ok": json.dumps(vi.to_dict())}
        return {"Err": "No versions published yet"}
    except Exception as e:
        return {"Err": str(e)}


@query
def list_versions() -> text:
    """The published versions a new realm may be deployed on, newest first: those with a list of packages
    (``packages_lock_sha256``), ``main`` or a release at or above ``min_version``, which a controller sets with
    ``configure`` (``min_realms_gos_version``). ``request_deployment`` refuses every other."""
    try:
        from core.env_config import get_min_realms_gos_version

        minimum = get_min_realms_gos_version()
        versions = [vi.to_dict() for vi in VersionInfo.instances()
                    if vi.packages_lock_sha256
                    and (vi.version == BRANCH_VERSION or is_offered_release(vi.version, minimum))]
        versions.sort(key=lambda v: v.get("published_at", 0), reverse=True)
        return json.dumps({"success": True, "min_version": minimum, "versions": versions})
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})

# ── Realm self-upgrade endpoint ────────────────────────────────────────

@update
def request_upgrade(args_json: text) -> Async[text]:
    """Called by a realm_backend canister to request self-upgrade to latest.

    The caller (ic.caller()) must be a registered realm's backend canister.
    Checks realm credit balance and reported cycles, then enqueues the
    upgrade via realm_installer.

    The frontend is the one the registry has on record for the caller; the
    caller cannot name another.

    args_json: {
        "backend_canister_id": str,
        "reported_cycles": int,
        "current_version": str,
        "network": str
    }

    Not available yet: who asks, who pays and whether Casals or the installer upgrades a realm are still to be
    designed, so everyone but a controller is refused (UPGRADES_REFUSED) before any credit is looked at.
    """
    try:
        if not ic.is_controller(ic.caller()):
            return json.dumps({"success": False, "error": UPGRADES_REFUSED})
        caller = str(ic.caller())
        params = json.loads(args_json)

        backend_id = params.get("backend_canister_id", "").strip()
        reported_cycles = int(params.get("reported_cycles", 0))
        current_version = params.get("current_version", "")
        network = params.get("network", "").strip()

        if caller != backend_id:
            return json.dumps({"success": False,
                "error": f"Caller {caller} does not match backend_canister_id {backend_id}"})

        if not network:
            return json.dumps({"success": False, "error": "network is required"})

        # Check realm has a registered record
        realm = get_registered_realm(caller)
        if not realm.get("success"):
            return json.dumps({"success": False,
                "error": f"Realm not registered: {caller}"})

        frontend_id = (realm.get("realm") or {}).get("frontend_canister_id", "")
        if not frontend_id:
            return json.dumps({"success": False,
                "error": f"No frontend recorded for realm: {caller}"})

        from core.env_config import is_can_test_mode

        skip_credits = is_can_test_mode()
        if not skip_credits:
            cr = get_user_credits(caller)
            if not cr.get("success"):
                return json.dumps({"success": False,
                    "error": cr.get("error", "credit check failed")})
            balance = int((cr.get("credits") or {}).get("balance", 0))
            if balance < UPGRADE_COST_CREDITS:
                return json.dumps({"success": False,
                    "error": f"Insufficient credits: {balance} < {UPGRADE_COST_CREDITS}. "
                             f"Purchase credits by transferring tokens to the registry."})

        # Validate reported cycles
        if reported_cycles < MIN_CYCLES_FOR_UPGRADE:
            return json.dumps({"success": False,
                "error": f"Insufficient cycles: {reported_cycles} < {MIN_CYCLES_FOR_UPGRADE}. "
                         f"Top up canister cycles before upgrading."})

        # Resolve latest version
        latest = None
        for vi in VersionInfo.instances():
            if vi.is_latest:
                latest = vi
                break
        if not latest:
            return json.dumps({"success": False,
                "error": "No versions available for upgrade"})

        if latest.version == current_version:
            return json.dumps({"success": False,
                "error": f"Already on latest version: {current_version}"})

        # Build deployment manifest
        realm_name = (realm.get("realm") or {}).get("name", "unknown")
        manifest = {
            "name": realm_name,
            "network": network,
            "deploy_mode": "upgrade",
            "deploy_scope": "both",
            "upgrade_source": "self",
            "artifacts": {
                "realm_backend": latest.backend_wasm_url,
                "realm_frontend": latest.frontend_tar_url,
            },
            "canister_ids": {
                "backend": backend_id,
                "frontend": frontend_id,
            },
            "expected_hashes": {
                "backend_wasm": latest.backend_wasm_hash or "",
            },
            "realm": {
                "name": realm_name,
            },
            "requesting_principal": caller,
            "registry_canister_id": str(ic.id()),
        }

        from core.env_config import apply_env_inheritance, get_installer_id

        apply_env_inheritance(manifest)

        installer_id = get_installer_id()
        if not installer_id:
            return json.dumps({
                "success": False,
                "error": "No installer configured (set installer_id via configure)",
            })

        installer = RealmInstallerService(Principal.from_str(installer_id))
        call_result: CallResult = yield installer.enqueue_deployment(json.dumps(manifest))

        result = _unwrap_enqueue(call_result)
        if not result.get("success"):
            return json.dumps(result)

        job_id = (result.get("job_id") or "").strip()
        if not job_id:
            return json.dumps({"success": False, "error": "installer missing job_id"})

        if not skip_credits:
            hold = create_deployment_hold(caller, job_id, UPGRADE_COST_CREDITS,
                                          f"Realm upgrade to {latest.version}")
            if not hold.get("success"):
                try:
                    yield installer.cancel_deployment(job_id)
                except Exception:
                    pass
                return json.dumps({"success": False, "error": hold.get("error", "hold failed")})
            result["credits_held"] = UPGRADE_COST_CREDITS
        else:
            result["credits_held"] = 0
            result["can_test_mode"] = True

        result["target_version"] = latest.version
        return json.dumps(result)
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})

# ── Invitation code endpoints ──────────────────────────────────────────

@query
def get_invitation_mode() -> GenericResult:
    try:
        return {"Ok": "enabled" if _is_invitation_mode() else "disabled"}
    except Exception as e:
        return {"Err": str(e)}


@query
def is_principal_activated(principal_id: text) -> GenericResult:
    """"open" to anyone while invitation mode is off; otherwise whether the principal joined, for the principal
    itself or a controller."""
    try:
        if not _is_invitation_mode():
            return {"Ok": "open"}
        caller = str(ic.caller())
        if not ic.is_controller(ic.caller()) and (caller == "2vxsx-fae" or caller != principal_id.strip()):
            return {"Err": "Only the principal itself or a controller may ask whether it is activated"}
        if ActivatedPrincipal["principal_id", principal_id]:
            return {"Ok": "activated"}
        return {"Err": "not_activated"}
    except Exception as e:
        return {"Err": str(e)}


@update
def redeem_invitation_code(code: text) -> GenericResult:
    """Activate the caller and add the credits the code carries."""
    try:
        if not _is_invitation_mode():
            return {"Ok": "Invitation mode is not active"}

        from api.invitations import redeem_invitation

        return redeem_invitation(code, str(ic.caller()), float(ic.time() / 1_000_000_000))
    except Exception as e:
        return {"Err": str(e)}


@update
def set_invitation_mode(enabled: text) -> GenericResult:
    try:
        if not ic.is_controller(ic.caller()):
            return {"Err": "Only controllers can change invitation mode"}
        cfg = RegistryConfig["key", _INVITATION_MODE_KEY]
        val = "true" if enabled.strip().lower() in ("true", "1", "yes", "enabled") else "false"
        if cfg:
            cfg.value = val
        else:
            RegistryConfig(key=_INVITATION_MODE_KEY, value=val)
        logger.info(f"Invitation mode set to {val}")
        return {"Ok": val}
    except Exception as e:
        return {"Err": str(e)}


@update
def create_invitation_codes(invitations_json: text) -> text:
    """Controller-only. Input: '[{"hash": sha256hex, "credits": 50, "expires_at": unix_seconds_or_0}, ...]'

    Text out, not GenericResult: the GaaS multisig calls this through
    ``CallCanister`` and only records a text reply.
    Returns: {"success": bool, "created"?: int, "total_submitted"?: int, "error"?: str}.
    """
    try:
        if not ic.is_controller(ic.caller()):
            return json.dumps(
                {"success": False, "error": "Only controllers can create invitation codes"}
            )

        from api.invitations import create_invitations

        result = create_invitations(json.loads(invitations_json), float(ic.time() / 1_000_000_000))
        if "Err" in result:
            return json.dumps({"success": False, "error": result["Err"]})
        return json.dumps({"success": True, **result["Ok"]})
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})


@update
def revoke_invitation_code(code_hash: text) -> GenericResult:
    try:
        if not ic.is_controller(ic.caller()):
            return {"Err": "Only controllers can revoke invitation codes"}
        invitation = InvitationCode["code_hash", code_hash.strip()]
        if not invitation:
            return {"Err": "Invitation code not found"}
        invitation.is_active = False
        return {"Ok": "Invitation code revoked"}
    except Exception as e:
        return {"Err": str(e)}


@update
def deactivate_principal(principal_id: text) -> GenericResult:
    try:
        if not ic.is_controller(ic.caller()):
            return {"Err": "Only controllers can deactivate principals"}
        pid = principal_id.strip()
        ap = ActivatedPrincipal["principal_id", pid]
        if not ap:
            return {"Err": "Principal not found in activated list"}
        ap.delete()
        return {"Ok": f"Principal {pid} deactivated"}
    except Exception as e:
        return {"Err": str(e)}


@query
def list_invitation_codes() -> text:
    try:
        if not ic.is_controller(ic.caller()):
            return json.dumps({"success": False, "error": "Only controllers can list invitation codes"})
        codes = [c.to_dict() for c in InvitationCode.instances()]
        return json.dumps({"success": True, "codes": codes, "count": len(codes)})
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})


@query
def list_activated_principals() -> text:
    try:
        if not ic.is_controller(ic.caller()):
            return json.dumps({"success": False, "error": "Only controllers can list activated principals"})
        principals = [p.to_dict() for p in ActivatedPrincipal.instances()]
        return json.dumps({"success": True, "principals": principals, "count": len(principals)})
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})


@update
def configure(args_json: text) -> GenericResult:
    """Controller-only. Set descriptor env: portal_url, billing_url, can_test_mode, min_realms_gos_version (the
    oldest Realms GOS release a new realm may be deployed on), enabled_gos (the GOS a new realm may be deployed on,
    core/gos_availability.py), ... (core/env_config.py)."""
    try:
        from core.env_config import configure_registry

        result = configure_registry(args_json, ic.is_controller(ic.caller()))
        if "Err" in result:
            return {"Err": result["Err"]}
        logger.info(f"configure: {result['Ok']}")
        return {"Ok": result["Ok"]}
    except Exception as e:
        return {"Err": str(e)}


@query
def get_env_config() -> text:
    """Read descriptor env config (portal_url, billing_url, can_test_mode, min_realms_gos_version, ...)."""
    try:
        from core.env_config import get_env_config_payload

        return json.dumps(get_env_config_payload())
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})


@query
def get_runtime_flags() -> text:
    """Lightweight runtime test-mode flags for the registry frontend."""
    try:
        from core.runtime_flags import get_runtime_flags_payload

        return json.dumps(get_runtime_flags_payload())
    except Exception as e:
        logger.error(f"get_runtime_flags error: {e}\n{traceback.format_exc()}")
        return json.dumps({"success": False, "error": str(e)})


@update
def set_alpha_message(args: text) -> text:
    """Controller-only. The message in the portal's Alpha bar, in JSON by language: ``{"en": "…", "es": "…"}`` in place
    of the portal's own, ``{}`` for the portal's own again (core/alpha_message.py).

    Text out, not GenericResult: Casals and its multisig read only a text reply.
    Returns: {"success": bool, "alpha_message"?: the setting, "error"?: str}.
    """
    try:
        if not ic.is_controller(ic.caller()):
            return json.dumps({"success": False, "error": "Only controllers can change the Alpha message"})
        from core.alpha_message import get_alpha_message, parse_alpha_message, store_alpha_message

        messages = parse_alpha_message(json.loads(args))
        store_alpha_message(messages)
        logger.info(f"Alpha message set for: {', '.join(sorted(messages)) or 'none, the portal shows its own'}")
        return json.dumps({"success": True, "alpha_message": get_alpha_message()})
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})


def _set_legal_text(doc: str, value: str) -> str:
    try:
        if not ic.is_controller(ic.caller()):
            return json.dumps({"success": False, "error": "Only controllers can change the legal texts"})
        stored = set_legal_text(doc, value, _now_s())
        logger.info(f"Legal text {doc}: version {stored['version']}")
        return json.dumps({"success": True, **stored})
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})


@update
def set_terms(value: text) -> text:
    """Controller-only. The Terms of Use from now on, as plain text and not as JSON (core/legal_texts.py)."""
    return _set_legal_text("terms", value)


@update
def set_privacy(value: text) -> text:
    """Controller-only. The Privacy Policy from now on, as plain text and not as JSON (core/legal_texts.py)."""
    return _set_legal_text("privacy", value)


@update
def set_signin_screen(value: text) -> text:
    """Controller-only. What people accept before they sign in, from now on (core/legal_texts.py)."""
    return _set_legal_text("signin", value)


@update
def set_join_screen(value: text) -> text:
    """Controller-only. What people accept before they join a realm of this platform, from now on (core/legal_texts.py)."""
    return _set_legal_text("join", value)


@update
def set_developer_terms(value: text) -> text:
    """Controller-only. The Developer Terms of the marketplace, from now on (core/legal_texts.py)."""
    return _set_legal_text("developer", value)


@query
def get_legal_text(args: text) -> text:
    """Public. A legal text of the platform: ``{"doc": "terms" | "privacy" | "signin" | "join" | "developer", "version"?: n}``,
    the latest unless given. Returns: {"success": bool, "doc", "version", "text", "blocks", "versions"} (core/legal_texts.py)."""
    try:
        return json.dumps({"success": True, **read_legal_text(**json.loads(args))})
    except Exception as e:
        return json.dumps({"success": False, "error": str(e)})


@update
def set_canister_config_json(args: text) -> text:
    """JSON text-in / text-out runtime config (mirrors realm ``set_canister_config_json``).

    Args (JSON, all optional): {network, test_flags_json (string), test_flags (object),
    casals_frontend_canister_id}.
    test_flags keys: test_mode, ii_bypass, user_self_registration, demo_data,
    skip_terms, skip_passport_zkproof, skip_authentication, disable_card_billing,
    assistant_experimental_notice.
    casals_frontend_canister_id is the live Casals UI principal (Infrastructure
    link); the sheet's ``configure`` row rewrites it on every ``casals up``, so a
    re-minted Casals frontend needs no portal rebuild.

    Controller-only. Returns: {"success": bool, "message"?: str, "error"?: str}.
    """
    try:
        if not ic.is_controller(ic.caller()):
            return json.dumps({"success": False, "error": "Only controllers can set registry config"})
        from core.runtime_flags import set_canister_config_from_json

        result = set_canister_config_from_json(args)
        logger.info(f"set_canister_config_json: {result}")
        return json.dumps(result)
    except Exception as e:
        logger.error(f"set_canister_config_json error: {e}\n{traceback.format_exc()}")
        return json.dumps({"success": False, "error": str(e)})


@update
def set_test_flags_json(args: text) -> text:
    """Edit runtime test-mode flags without controller rights — only while test_mode is on.

    Backs the footer "test flags" editor in the registry frontend: any user may
    view and flip the flags while the registry is already in test mode (including
    turning test_mode off, which hides the editor and locks further edits back to
    controllers). Enabling flags on mainnet is rejected by apply_test_flags.

    Args (JSON): {"test_flags": {...}} or a bare flags object with keys
    test_mode, ii_bypass, user_self_registration, demo_data, skip_terms,
    skip_passport_zkproof, disable_card_billing, assistant_experimental_notice.

    Returns: {"success": bool, "message"?: str, "error"?: str}.
    """
    try:
        from core.runtime_flags import apply_test_flags, get_flag

        if not get_flag("test_mode", False):
            return json.dumps(
                {
                    "success": False,
                    "error": "Test flags can only be edited while test_mode is enabled",
                }
            )
        params = json.loads(args) if args else {}
        flags = params.get("test_flags")
        if not isinstance(flags, dict):
            flags = params if isinstance(params, dict) else {}
        if not flags:
            return json.dumps({"success": False, "error": "No test_flags provided"})
        # skip_authentication disables every permission check — never allow the
        # unauthenticated editor to set it.
        flags.pop("skip_authentication", None)
        apply_test_flags(flags)
        logger.info(f"set_test_flags_json applied: {flags}")
        return json.dumps({"success": True, "message": "Test flags updated"})
    except Exception as e:
        logger.error(f"set_test_flags_json error: {e}\n{traceback.format_exc()}")
        return json.dumps({"success": False, "error": str(e)})
