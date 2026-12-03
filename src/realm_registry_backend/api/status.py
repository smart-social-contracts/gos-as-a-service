import json
import sys
from api.registry import count_registered_realms
from core import build_variant


def get_status() -> dict:
    version = "VERSION_PLACEHOLDER"
    commit = "COMMIT_HASH_PLACEHOLDER"
    commit_datetime = "COMMIT_DATETIME_PLACEHOLDER"
    return {
        "version": version,
        "commit": commit,
        "commit_datetime": commit_datetime,
        "status": "ok",
        "realms_count": count_registered_realms(),
        "dependencies": [
            "ic-basilisk==BASILISK_VERSION_PLACEHOLDER",
            "ic-python-db==IC_PYTHON_DB_VERSION_PLACEHOLDER",
            "ic-python-logging==IC_PYTHON_LOGGING_VERSION_PLACEHOLDER",
        ],
        "python_version": sys.version,
    }


# ── GET /version (IC HTTP interface) ───────────────────────────────────
#
# Contract: gos-as-a-service#39 — every platform canister serves build
# provenance at /version for the "estado de los entornos" command.
# Values are stamped at build/release time (release.yml sed on the
# placeholders below). A field still holding its placeholder (local/dev
# builds) is omitted honestly — never invented at query time.

_VERSION_STAMP = "VERSION_PLACEHOLDER"
_SHA_STAMP = "COMMIT_HASH_PLACEHOLDER"
_BUILT_AT_STAMP = "BUILT_AT_ISO_PLACEHOLDER"

_CANISTER_NAME = "realm_registry_backend"


def get_version_payload() -> dict:
    # build_variant is no stamp: it is in the code of whichever variant was packed (core/build_variant.py).
    payload = {"canister": _CANISTER_NAME, "build_variant": build_variant.BUILD_VARIANT}
    if "PLACEHOLDER" not in _SHA_STAMP:
        payload["sha"] = _SHA_STAMP
    if "PLACEHOLDER" not in _BUILT_AT_STAMP:
        payload["built_at"] = _BUILT_AT_STAMP
    if "PLACEHOLDER" not in _VERSION_STAMP:
        payload["version"] = _VERSION_STAMP
    return payload


def _http_response(status: int, body: bytes, content_type: str, extra_headers=None) -> dict:
    headers = [
        ("Access-Control-Allow-Origin", "*"),
        ("Access-Control-Allow-Methods", "GET, OPTIONS"),
        ("Access-Control-Allow-Headers", "Content-Type"),
        ("Content-Type", content_type),
        ("Content-Length", str(len(body))),
    ]
    if extra_headers:
        headers.extend(extra_headers)
    return {
        "status_code": status,
        "headers": headers,
        "body": body,
        "streaming_strategy": None,
        "upgrade": None,
    }


def version_http_response(req: dict) -> dict:
    """Route an IC http_request(_update) call; only /version is served."""
    method = (req.get("method") or "GET").upper()
    path = (req.get("url") or "").split("?")[0].split("#")[0].strip()
    if method == "OPTIONS":
        return _http_response(204, b"", "text/plain")
    if path == "/version":
        body = json.dumps(get_version_payload()).encode("utf-8")
        return _http_response(
            200, body, "application/json",
            [("Cache-Control", "no-cache, must-revalidate")],
        )
    body = json.dumps({"error": "not found", "path": path or "/"}).encode("utf-8")
    return _http_response(404, body, "application/json")
