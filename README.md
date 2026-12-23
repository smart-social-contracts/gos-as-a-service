# gos-as-a-service

GOS-as-a-Service (GaaS) is the platform behind [gos.earth](https://gos.earth): an **implementation-agnostic** realm registry and deployment installer. It hosts the create-realm wizard, slug federation portal (`/r/{slug}`), credits billing, and the queue that provisions new realms via Casals.

**Realms GOS** ([smart-social-contracts/realms-gos](https://github.com/smart-social-contracts/realms-gos)) is the first (and currently only) GOS implementation. That repo consumes **prebuilt WASM and frontend tarballs** from this repo's GitHub Releases — it no longer builds registry/installer artifacts itself.

## Architecture

| Component | Path / repo | Role |
|---|---|---|
| Registry backend | `src/realm_registry_backend/` | Credits, slug claims, deployment requests |
| Registry frontend | `src/realm_registry_frontend/` | Create-realm wizard + federation portal at `*.gos.earth` |
| Realm installer | `src/realm_installer/` | Deployment queue, WASM verification, provisioning orchestration |
| File registry | `src/file_registry/` | Platform artifact store — WASM/frontend files of supported GOS implementations, branding assets |
| File registry frontend | `src/file_registry_frontend/` | Static admin UI for the file registry; deployed per-env from release tarballs |
| Casals (external) | [smart-social-contracts/casals](https://github.com/smart-social-contracts/casals) | Platform provisioner — on-chain canister lifecycle orchestrator |

Casals is an **external platform component**, not built from this repo. The realm installer reaches a Casals conductor at runtime via `InstallerConfig` on the installer canister: `casals_canister_id`, `casals_section`, and `provision_via_casals`. Any conforming Casals conductor can serve an environment.

Every environment (`local`, `production`) is declared in [`casals.json`](casals.json) and converged with `casals up -e <env>` (see the Casals repo). DNS is `realms domains apply` and package publish is `realms files publish` ([docs/OPERATIONS.md](docs/OPERATIONS.md)). Canister ids, the portal host, controllers and test flags live only there: canisters receive theirs at runtime (`configure` / `set_canister_config_json`, the conductor-written `/canister_ids.js` for frontends), and `casals export` prints the live ones. No file in this repo carries a per-network table of ids or hosts; CI rejects one.

```mermaid
flowchart LR
  User([User]) --> Wizard[Registry frontend<br/>gos.earth]
  Wizard -->|request_deployment| RegBE[Registry backend]
  RegBE -->|hold 5 credits| Credits[(Credits DB)]
  RegBE -->|enqueue_deployment| Installer[Realm installer]
  Installer -->|provision_via_casals| Casals[Casals]
  Casals --> RealmBE[Realm backend WASM]
  Casals --> RealmFE[Realm frontend assets]
  Installer -->|register_realm + claim_slug| RegBE
  Installer -->|deployment_succeeded / failed| RegBE
  RegBE -->|capture / release hold| Credits
  Slug["/r/{slug}"] --> Wizard
```

1. User completes the wizard on the registry frontend.
2. Frontend calls `request_deployment` on the registry backend with a manifest (GOS implementation, release tag, artifacts).
3. Registry checks credit balance (**5 credits** per deploy), holds credits, and forwards to the installer.
4. Installer enqueues the job; optionally triggers `provision_via_casals` for on-chain stand creation.
5. Off-chain worker (realms-deployer) or the configured Casals conductor completes WASM + asset install.
6. Installer notifies registry via `deployment_succeeded` (capture hold) or `deployment_failed` (release hold).
7. Slug is claimed so the realm is reachable at `{slug}.gos.earth` → `/r/{slug}`.

## DNS-mapped frontend canisters

**`gos.earth`** (`environments.production.dns` in `casals.json`) is mapped in DNS and IC custom-domain tables to **`realm_registry_frontend`** — the wizard + federation site.

**`*.realmsgos.org`** is mapped the same way to **`marketplace_frontend`** when that canister is in the sheet.

For both, the canister ID is part of the hostname contract — a deleted ID cannot be reused, so replacing it means new registrar records and a new IC domain registration (hours of downtime).

Other frontends (`casals_frontend`, file-registry UI, realm UIs) are **not** DNS-mapped apex targets. They can be destroyed and recreated.

Do not `dfx canister delete` the DNS canisters. See [AGENTS.md](./AGENTS.md#dns-mapped-frontends--why-we-keep-realm_registry_frontend-and-marketplace_frontend).

## Deploy cost

Each realm deployment costs **5 credits**. Credits are topped up via Stripe (billing service); the registry holds credits at enqueue time and settles when the installer reports success or failure.

## Development quickstart

```bash
# Terminal 1 — local replica
dfx start --background --clean

# Basilisk venv (Python canister builds)
python3 -m venv .venv-basilisk
.venv-basilisk/bin/pip install ic-basilisk==0.14.2 ic-basilisk-toolkit==0.5.3 \
  ic-python-db==0.11.0 ic-python-logging==0.3.4
export PATH="$PWD/.venv-basilisk/bin:$PATH"

# Build backend WASMs. This builds the registry's PRODUCTION build, which refuses
# can_test_mode and test flags; for those, pack with --variant test and install the wasm
# with `dfx canister install` (AGENTS.md "Build variants").
python scripts/pack_registry_backend.py
python -m basilisk realm_installer src/realm_installer/main.py

# Deploy backends locally (dfx deploy rebuilds the registry through dfx.json: production)
dfx deploy realm_registry_backend realm_installer

# Frontend (production; GAAS_BUILD_VARIANT=test for the test identities and test flags)
npm install
dfx generate realm_registry_backend
dfx generate realm_installer
npm run build --workspace=realm_registry_frontend
dfx deploy realm_registry_frontend
```

Internet Identity sign-in does not work in this dfx setup. The portal signs in with
`@icp-sdk/auth`, which needs an Internet Identity with revocable sessions (II release-2026-09-11 or
later), and dfx 0.31's local replica refuses those releases ("imports function
'msg_caller_info_signer_size' … not exported by the runtime"); the `internet_identity` canister in
`dfx.json` stays on release-2026-03-09. Use test-mode sign-in here, or a local network from icp-cli
with its built-in II (`ii: true`). dfx 0.33.1 may run the newer releases; nobody has tried it yet.

Backend unit tests run **without** a replica:

```bash
pip install -r requirements-dev.txt
python3 -m pytest tests/backend/ -q
```

## Release process

1. Tag `vX.Y.Z` on `main`.
2. `.github/workflows/release.yml` builds:
   - `realm-registry-backend-vX.Y.Z.wasm.gz` (production) + `realm-registry-backend-test-vX.Y.Z.wasm.gz` (test) + `.did`
   - `realm-installer-vX.Y.Z.wasm.gz` + `.did`
   - `realm-registry-frontend-vX.Y.Z.tar.gz` (production) + `realm-registry-frontend-test-vX.Y.Z.tar.gz` (test), each with its `.manifest.json`
   - `file-registry-frontend-vX.Y.Z.tar.gz` (static admin UI dist tarball)

   Releases up to v0.7.0 have the names without a version (`realm_registry_backend.wasm.gz`). The `-test` assets are the test builds (AGENTS.md, "Build variants"); mainnet environments run the others.
3. GitHub Release attaches these artifacts plus `checksums.txt`.
4. Release workflow updates `src/realm_registry_frontend/src/lib/config.js` with the tag and WASM checksums.

## Related repositories

| Repository | Role |
|---|---|
| [smart-social-contracts/casals](https://github.com/smart-social-contracts/casals) | Platform provisioner (on-chain canister lifecycle) |
| [smart-social-contracts/realms-gos](https://github.com/smart-social-contracts/realms-gos) | First GOS implementation + fleet operator (Casals conductors per network) |

## Relationship to Realms GOS

The **realms** repo references release artifact URLs in its `dfx.json` / mundus deployment descriptors instead of building registry/installer locally. After a GaaS release:

- Realms pins `deploy_release_tag` and checksums to the new release.
- Realm deployments pull `realm_backend.wasm.gz` and `realm_frontend.tar.gz` from **realms** releases (unchanged).
- Registry/installer artifacts come from **this** repo's releases.

See [AGENTS.md](./AGENTS.md) for agent-oriented deploy loops, canister IDs, and debugging.
