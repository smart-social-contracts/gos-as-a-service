# AGENTS.md — gos-as-a-service

- **Size:** max 488 files and 66,580 lines of code in the whole repo. Files are all files in git. Lines are code and tests, without blank lines, comments, lockfiles and generated files.

Agent guidance for the GOS-as-a-Service platform (registry + installer + wizard UI).

> **WARNING:** `gos.earth` is **LIVE**. Never reinstall production canisters without explicit human instruction. Prefer read-only queries (`--query`) when investigating production state.

## Repository layout

```
src/realm_registry_backend/   # Registry canister (Basilisk/Python)
src/realm_registry_frontend/  # Wizard + portal (SvelteKit)
src/realm_installer/            # Deployment queue + Casals provisioning
src/file_registry/               # Platform artifact store (GOS wasms, branding)
src/declarations/               # Vendored candid bindings for frontend build (scripts/generate_declarations.sh)
tests/backend/                  # Unit tests (no replica)
tests/integration/              # Live-replica installer API tests
casals.json                     # The environments (local, production): every id, host, controller and test flag
```

Canister ids, hosts and per-environment behaviour live in `casals.json` only
(read live ids with `casals export`). Canisters get theirs at runtime —
`configure` / `set_canister_config_json` for backends, the conductor-written
`/canister_ids.js` (`network`, `portal_url`, ids; `geister_api_url` for the ggg-ai server the assistant asks, none unless it names one; `ggg_mcp_url` for the ggg-mcp server members connect their AI to, the old shared host unless it names one) for frontends. Never add a
table keyed by network name to code, scripts, workflows or docs; CI rejects id
literals outside `casals.json`.

Portal host: `environments.production.portal_host` (`gos.earth`) → **`realm_registry_frontend`**. Realms marketplace hosts (`*.realmsgos.org`) → **`marketplace_frontend`** when declared in the sheet (see below).

The environment is declared in `casals.json` and built with `casals up` (see `docs/OPERATIONS.md` and the Casals repo). Production is three commands from the Casals and realms checkouts: `casals up`, then `realms domains apply`, then `realms files publish`. The identity is a short-lived `icp identity delegation` from `prod-identity` — one HSM touch for the run (`Casals/docs/OPERATIONS.md`, "Hardware keys"). A laptop uses `realms/scripts/local_up.sh --gaas`.

## DNS-mapped frontends — why we keep `realm_registry_frontend` and `marketplace_frontend`

`*.gos.earth` does **not** point at “the GaaS stack.” Registrar records and IC custom-domain registration bind the portal hostname to **one canister ID**: `realm_registry_frontend` (the id is in `casals.json` / `casals export`).

`*.realmsgos.org` is DNS-mapped the same way to **`marketplace_frontend`** when that canister is in the sheet.

Deleting either canister would:

- Break the public URL immediately (the ID in DNS / IC domain tables would be `IC0301`)
- Force new registrar records **and** a new IC boundary-node domain registration
- Cost hours of downtime and risk losing the hostname

A deleted canister ID **cannot be reused**. The replacement frontend would be a new ID, so DNS must be redone.

**Other frontends are not DNS-mapped** (`casals_frontend`, file-registry UI, realm UIs). They can be destroyed and recreated with new IDs. Only the DNS-mapped frontends must survive a full rebuild.

Never delete these canisters (`icp canister delete`), nor any fat canister — leftover cycles are burned, and you would still have to remap DNS. Wipe assets in place (`reinstall`) or let `casals destroy` sweep cycles to the deployer.

**Destroy:** portal/realm teardown uses `delegated_destroy` (installer → Casals) without a multisig vote; the installer **refuses** destroy when `casals_canister_id` is unset (no raw IC delete). Operators and agents must **never** run `icp canister delete` on them. Use `casals destroy` or Casals `destroy_stand` / `destroy_canister`. Casals Cycles ops destroy for non-controllers goes through Motoko `DestroyStand` / `DestroyCanister`. Multisig `SetCanisterControllers` only works when the multisig is already an IC controller of the target.

## Registry / wizard UI

The **create-realm wizard** and **deployment status page** live in
`src/realm_registry_frontend/` (`gos.earth`).

**After changing wizard or deployment-progress UI, deploy the registry frontend**
or users will see stale behaviour (e.g. deployment stuck at "Queued" while the job is
actually installing extensions on-chain). The deploy is the sheet's: rebuild the
dist (`npm run build --workspace=realm_registry_frontend`), then `casals up -e
production` from the Casals repo converges the `realm-registry-frontend` canister
(see `docs/OPERATIONS.md`). Never `icp deploy` a canister the conductor controls.

**Note:** `icp deploy realm_registry_backend` builds the **production** variant
(icp.yaml runs `python scripts/pack_registry_backend.py`). For a registry with
`can_test_mode` or test flags, pack with `--variant test` (see
[Build variants](#build-variants-production-vs-test)) and install that wasm with
`icp canister install realm_registry_backend --wasm .basilisk/realm_registry_backend/realm_registry_backend.wasm`
on a **local** network.

**Hard-refresh** the browser (Ctrl+Shift+R) after deploy — asset canisters cache aggressively.

### Mobile bottom chrome (corner ears overlay)

On mobile the map is full-viewport; stats and version sit in a transparent center
strip over the globe, with compass / assistant **corner ears** fixed to the bottom
left and right (`RegistryMobileChrome.svelte`).

- `position: fixed; bottom: 0` — ears anchor to the viewport, not document flow.
- `env(safe-area-inset-bottom)` on the chrome wrapper only.
- **No UA sniffing** — do not branch layout on `navigator.userAgent`.
- Test mode banner height still comes from `TestModeBanner` →
  `--test-mode-banner-height` (`readTestModeBannerHeightPx` for assistant offsets).

Minor clipping in some in-app browsers (Brave, DDG) is usually the browser chrome
overlapping fixed UI, not a missing page inset — avoid inventing per-browser padding
unless a real device test shows content is unreachable.

## Deploying registry / installer changes

There is one path per environment: `casals up -e <env>` on `casals.json`,
then publish (`docs/OPERATIONS.md`). The sheet installs `release:` artifacts.
`local` is a fresh replica; `production` is `gos.earth`. The
conductor is the controller of every canister it manages, so an imperative
`icp deploy -e …` is not a shortcut — it fails, and if it did not it
would leave the sheet lying.

For a local network without the conductor (single-canister iteration; `icp.yaml`):

```bash
export PATH="$PWD/.venv-basilisk/bin:$PATH"
icp network start -d
icp deploy realm_registry_backend
export CANISTER_ID_REALM_REGISTRY_BACKEND=$(icp canister status realm_registry_backend -i)
npm run build --workspace=realm_registry_frontend && icp deploy realm_registry_frontend
```

## Credits system

Deployment billing uses a hold → capture/release pattern in `src/realm_registry_backend/api/credits.py`.

| Function | Who calls | Effect |
|---|---|---|
| `add_user_credits(principal, amount, …)` | The billing service (`add_credits`, its Stripe webhook) | Increases balance (max 1000 per top-up), once for each `stripe_session_id`: a repeated one is answered as done |
| `deduct_user_credits(principal, amount, …)` | The billing service (`deduct_credits`) | Direct spend (non-deploy) |
| `create_deployment_hold(principal, job_id, amount)` | Registry (`request_deployment`) | Deducts from balance, creates `DeploymentCreditHold` with status `held` |
| `capture_deployment_hold(job_id)` | Registry (`deployment_succeeded`) | Marks hold `captured`, adds to `total_spent` |
| `release_deployment_hold(job_id)` | Registry (`deployment_failed`) | Refunds balance, marks hold `released`, writes a `release` transaction |
| `retake_deployment_hold(job_id)` | Registry (`deployment_retried`) | A retry takes a `released` hold again (refused when the balance is short); a held one is left as is |

Once `billing_service_principal` is configured, only that principal changes balances through `add_credits` and
`deduct_credits`; a controller is refused there, and only while none is configured may a controller call them. Admins
give credits with vouchers (`issue_voucher`, `docs/INVITATIONS.md`) or invitation codes. `get_credits` and
`get_transactions` answer the account's own principal, the billing service and controllers; `billing_status`, the
billing service and controllers.

**Deploy cost:** `DEPLOYMENT_COST_CREDITS = 5` in `main.py`. `request_deployment` checks balance ≥ 5, enqueues via installer, then creates the hold. If hold creation fails, it cancels the installer job.

Settlement is **installer-driven**: when provisioning completes, the installer calls registry `deployment_succeeded` or `deployment_failed`, which triggers capture or release.

- The installer reads the registry's answer: a refusal reports `"success": false` in a call that itself returned, so only `success: true` marks a job settled (`settlement_notified`). A refused or unanswered settlement is retried 5 times (60 s, doubling) and re-armed after an upgrade; then it is logged and left.
- **A retry is charged once.** `retry_deployment` first calls `deployment_retried`, which takes the released hold again (so a retry that succeeds is captured, one that fails is released again), then clears `settlement_notified`. It is refused from the moment the job fails until the registry has accepted the failure's settlement (`settlement_due`; `delete_deployment_job` waits for it too), and when the owner cannot cover the hold. Once the installer gives a settlement up, the job is no longer pending: its owner or a controller may retry or delete it.
- **A settlement belongs to one run.** Each retry starts a new run (`retries`); a settlement armed for an earlier run, or for a job that has left the status it settles, is dropped and changes nothing. A success reported for a hold the registry gave back is taken again from the balance and captured, or kept as unpaid (`list_unpaid_deployments`) when the balance no longer covers it.
- **A failed job whose realm has launched keeps its charge**, as the realm is in use: when it first settles a failure
  the installer reads the `status` of the realm on the stand the job built, and past `setup` it reports
  `deployment_succeeded` (`realm_launched`); a retry is then refused.
- `tests/backend/test_installer_settlement.py` follows a realm's credits through request, failure, retry and capture on the simulated IC against the real registry credit logic.

## Slug claiming

Federation slugs map realms to portal URLs (`/r/{slug}`). Logic lives in `src/realm_registry_backend/api/slugs.py`.

**`claim_slug_by_caller`** (exposed as `claim_slug` on-chain):

- Normalizes slug (lowercase, alphanumeric + hyphens, max 48 chars).
- Rejects reserved slugs (`www`, `api`, `registry`, `create-realm`, …).
- Requires the realm to already exist in `RealmRecord` (installer calls this after `register_realm`).
- Caller must be the realm, the configured installer or a controller. A new slug is created only by the installer (once per realm) or a controller, so a self-registered realm cannot squat the slug of a pending deployment; a realm may only update a slug it holds. Changing the `frontend_canister_id` of an existing slug is for the realm or a controller only: the portal iframes it and delegates the visitor's login to it. `portal_base_url` and `pretty_hostname` are taken from the installer or a controller only; for a realm, the registry's own portal is used.
- Stores metadata on `SlugRecord`:

| Field | Default (Realms GOS) | Purpose |
|---|---|---|
| `gos_implementation` | `realms-gos` | Which GOS stack serves this realm |
| `gos_version` | `""` (set at claim time) | Release tag / version string |
| `ggg_conformance` | `1.0` | GGG protocol version |
| `loader_profile` | `realms-iframe-v1` | How the portal embeds the realm frontend |

Portal URL pattern: `{portal_base}/r/{slug}` (e.g. `https://gos.earth/r/my-realm`); `portal_base` is the registry's configured `portal_url` (casals.json), never derived from a network name.

**`resolve_slug`** returns slug → realm_id, frontend_canister_id, GOS metadata for the portal router.

**`list_pending_pretty_hostnames`** and **`set_pretty_hostname_status`** are for controllers only: the pending list
names every claimed slug with its backend, an unlisted realm's too.

## Deploy pipeline API surface

### Registry backend (`request_deployment`)

Entry point for the wizard. Accepts a JSON manifest (realm name, network, artifact URLs/checksums, extensions, codex, optional slug).

Flow in `main.py`:

1. Optional invitation-mode gate (`ActivatedPrincipal`).
2. Version gate: a Realms GOS release below the minimum is refused (below).
3. Credit check (≥ 5).
4. Resolve installer canister ID for the target network (`_INSTALLER_IDS` or manifest override).
5. Inter-canister call: `installer.enqueue_deployment(manifest_json)`.
6. On success: `create_deployment_hold(caller, job_id, 5)`.
7. If job status is `provisioning`: schedule async `installer.provision_via_casals(job_id)`.

Returns JSON with `job_id`, `credits_held`, `status`.

**Which GOS a new realm may use.** The registry admin decides: `enabled_gos`, a list of GOS ids, Realms GOS only
until a controller sets another, as with invitation mode: `configure('{"enabled_gos": ["realms-gos", "monad-gos"]}')`,
or that key in the registry's `configure` row of the sheet (`get_env_config` and `get_runtime_flags` read it; `[]` turns
every GOS off; only a list is taken). The wizard shows a GOS that is off as "Not available"; `request_deployment` refuses
it before any credit or installer call, and the installer takes deployments only from the registry or a controller. The
manifest's `gos.implementation` is taken stripped, blank meaning Realms GOS, and must be exactly an id that is on: the
installer gives only blank or `realms-gos` the Realms GOS setup steps and every other value the Monad GOS `enter_setup`
(`realm_installer/bootstrap.py`), so an odd spelling (`Monad-GOS`) is refused (`core/gos_availability.py`). It governs
new deployments only, not upgrades or `retry_deployment` of a job filed earlier. **Before turning Monad GOS on**, the
platform's sheet needs a stand template that installs it: today every `casals*.json` has one `stand_template`, pinned to
`realm-backend`, so a Monad GOS job would install Realms GOS and run Monad GOS's `enter_setup` on it. With `@main` (demo,
test) and the `@0.8.3` pin of production and staging, that fails and releases the credits.

**The bars at the top.** One component (`EnvironmentBars.svelte`) shows them on every page: a word, a message and links
each. They follow `gos_environment` of `/canister_ids.js`, which comes from the sheet: Alpha on `production`, Alpha and
Staging on `staging`, Alpha and Demo on `demo`, none on `local` and `test`, and Alpha and "Unknown environment" for any
other or missing value, so a portal that lost its environment never passes for production (`lib/environment-bars.js`).
`ALPHA_RELEASE` in that file is the Alpha bar's switch: `false` takes the bar off every environment, with a new portal build.
Invitation mode and card billing have settings of their own.
Never decide them by host name. A registry controller changes the Alpha message, and only that, without a new portal build:
`set_alpha_message('{"en": "…", "es": "…"}')`, `{}` for the portal's own (`core/alpha_message.py`; how to do it from Casals:
`docs/OPERATIONS.md`). A unit test runs every `casals*.json` through the rule; the daily `live-bars.yml` opens the live
portals (`scripts/check_live_bars.py`). Run that script after every portal deploy.

**The legal texts.** Never write one in the code, not even as a fallback. A registry controller sets the Terms of Use, the
Privacy Policy and the screen before Internet Identity (`core/legal_texts.py`, how: `docs/OPERATIONS.md`); the portal draws
the `blocks` of `get_legal_text`. realmsgos.org has its own texts, the realms' join screen among them. `login()` of
`lib/auth.js` goes through the sign-in screen (`lib/legal/signin-screen.js`).

**Minimum Realms GOS version.** New realms are deployed only on `main` or a release at or above the registry's
minimum, 0.8.1 until a controller sets another: `configure('{"min_realms_gos_version": "0.8.2"}')`, or that key in the
registry's `configure` row of the sheet, then `casals up` (also an init field; `get_env_config` reads it).
`list_versions` leaves out the releases below it and names it (`min_version`), so the wizard and ggg-mcp offer only
those; `request_deployment` refuses a manifest whose `deploy_version` or `gos.version` is below it, before any credit
or installer call. Releases are written and ordered as semver, `v` or not, a pre-release below its release, no
leading zeros (`08.1.0` is refused, as a minimum too) (`core/release_versions.py`). It governs new deployments only,
not upgrades, and every manifest but Monad GOS's (`gos.implementation` exactly `monad-gos` once stripped, as the
installer matches it): any other spelling is installed from the Realms GOS stand template, so it is held to the
minimum too. The manifest's version does not pick the wasm on
the Casals path: the sheet's `stand_template` pin does (`realm-backend@…` in `casals*.json`), so keep that pin at or
above the minimum.

**Unlisted realms.** The wizard's "Unlisted" box sets `realm.unlisted: true` in the manifest (absent is listed). The
installer passes it to `register_realm` (the JSON form of its last argument), so the registry keeps the realm off
`list_listings`, `get_listings` and `list_realms` from its registration on, and to the realm as a `setup_step` realm
of its own, which an older release may refuse without failing the deployment. From then on the realm publishes the
setting with its listing (`listing_publish` `unlisted`), so its admins, or its members by vote, as its codex says, can
change it. `get_realm` reports it as `unlisted : opt bool`, which My Dashboard shows as an "Unlisted" tag; it is `opt`
so a newer portal still decodes an older registry's record (`[]`, shown as nothing rather than as "listed"). Unlisted
is not private: `get_realm`, `resolve_slug` and the realm itself answer anyone with its address. A
`list_listings` page counts the rows it left out (`unlisted`); the globe's counts line shows their sum in gray.
The Activity feed (`list_activity`, `api/activity.py`) counts unlisted realms without telling which, in three lines a
day: how many were created, how many were removed, and what all of them did (`unlisted_day`). Those lines store no id,
name, department name or time of day; keep it so, since anyone can read the feed, and keep an unlisted realm's id out of
the feed's log lines. Keep them one line a day too: an entry for each realm would let one caller fill the feed.
Because `list_realms` and `list_listings` leave unlisted realms out, ops tools that need every realm do not see them
either: realms-gos `scripts/cycleops/generate_csv.py` (the CycleOps CSV) and the platform dashboard's
`realms/[realmId]` page both read `list_realms`. Its answer is a page of the newest 500: such a tool pages to see more.

**Settlement callbacks** (installer → registry, accepted only from the configured `installer_id`):

- `deployment_succeeded(job_id, caller_principal)` → `capture_deployment_hold`
- `deployment_failed(job_id, reason, caller_principal)` → `release_deployment_hold`

### Realm installer

| Method | Type | Role |
|---|---|---|
| `enqueue_deployment(manifest_json)` | update | Parse manifest, allocate job, return `job_id` (configured registry or controller only). For an order no controller made, the installer's own file registry, marketplace, realm registry and portal replace what the manifest names (the manifest's are kept only where nothing is configured), and the network is a production name (`ic`, `production` or none) or the platform's own (`gos_environment`): any other becomes the platform's name on demo, test and local, and `ic` on production and staging |
| `provision_via_casals(job_id)` | update (async) | Opt-in Casals stand provisioning (`InstallerConfig.provision_via_casals`) |
| `report_canister_ready(…)` | update | Worker reports backend WASM installed (Casals or controller only; same for `report_frontend_verified`, `report_deployment_failure`, `take_pre_upgrade_snapshot`) |
| `report_frontend_verified(…)` | update | Worker confirms frontend hash |
| `get_pending_deployments()` | query | Pending jobs with manifests (controller only) |
| `get_deployment_job_status(job_id)` | query | Poll job state (whoever holds the id; an id made before ids had a random part, its owner or a controller; same for `get_deploy_task_status`) |
| `list_deployment_jobs()` | query | List all jobs |
| `health()` | query | `{ ok: true }` sanity check |
| `cancel_deployment(job_id)` | update | Cancel queued job (configured registry or controller only) |
| `retry_deployment(job_id)` | update | **Resume** a failed job from its failed step (owner or controller) |

The off-chain **realms-deployer** worker polls pending jobs, downloads release artifacts, installs them, and reports back. Casals path is triggered when `provision_via_casals` is enabled and the job enters `provisioning` status.

#### Failed deploys resume; they never replay

A deploy that failed after its canisters existed must not be re-driven from
step zero — `enter_setup` and `configure_canister_ids` are one-shot on a live
stand, so a replay fails every bootstrap step and leaves the realm half-built.

- Deploy task ids come from `deploy_resume.deploy_task_id(job_id)`. Never mint
  one from `ic.time()`: IC time is identical for every message in a round, so
  two jobs provisioned together wrote **two task rows under one name**. The
  name alias resolves to whichever wrote last, so one realm's card served the
  other realm's failed steps, that realm's own row stayed `queued` and
  unreachable, and its job sat in `extensions` forever.
- A second pass resumes the recorded task (completed steps keep their status;
  only failed and provably abandoned `running` steps run again) and skips the
  Casals provisioning calls entirely when the canisters and the task exist.
- **Ownership decides, never the recorded id alone.** A task is applied to the
  job whose `backend_canister_id` equals `task.target_canister_id`
  (`task_owner_job`); `get_deploy_task_status` reports a foreign task as
  `foreign` with no steps rather than showing it; a rebuild carries over the
  completed steps of the realm's own prior task row (`best_owned_task`).
- The **provision heartbeat never re-drives a failed job** (`pending` /
  `provisioning` only). Recovery is an explicit `retry_deployment`. What the
  heartbeat *does* do is reconcile: a job stranded in `extensions` (task gone,
  foreign, or finished without settling it) is failed with the reason, which
  releases the credit hold and stops the card animating.
- **The heartbeat reads what is in flight, not the table.** Every 10 minutes it
  used to load every step, task and job the installer had ever stored; it now
  asks for the pending, provisioning and extensions jobs through the
  `DeploymentJob.status` index (`_jobs_with_status`; rebuilt at init and after
  every upgrade, with the full scan as the fallback if that fails). Create jobs
  with `_create_job`: ic-python-db indexes a property when it changes, and a
  status equal to the property's default (`"pending"`) is not a change, so the
  bare constructor would leave the job out of the index. A job waiting on its own
  30 s stand re-check (`provision_recheck_at`) is not kicked a second time.
  `tests/backend/test_installer_heartbeat.py` measures the rows a tick reads.
- **A terminal status is final.** `completed`, `failed`, `failed_verification`
  and `cancelled` never change once a client could have read them: a client that
  trusts `failed` gives up on the realm. Provisioning, the deploy task and
  registration are async passes that outlive the status that started them, so
  they write status through `_set_job_status`, which refuses to leave a terminal
  one. A provision kick that finds the job past `provisioning` (the heartbeat can
  leave two kick chains on one job) is skipped (`JobNotProvisioning`), never a
  failure. `retry_deployment` is the only door out of `failed`.
  `tests/backend/test_installer_job_terminal.py` runs the real installer on a
  simulated IC (`installer_sim.py`) with the heartbeat at every phase.
- A failed bootstrap step (`enter_setup`, `configure_canister_ids`,
  `grant_frontend_access`) fails the job. It is not a partial success: the
  realm never entered setup or cannot write its own frontend.
- **A Realms GOS realm learns its founder last** (`_hand_over_to_the_founder`, the
  end of the registration): `setup_step install`, then its registry, `role_assign
  admin` (before 0.9.0 the founder's profile ends with the launch), the test flags
  and open registration, if asked for. Until then only the installer has a right in
  the realm and nobody can join it, so the realm of a job that failed, whose credits
  are given back, is nobody's to use. What follows the install call is only logged.
- `realm_stage` is **not** proof that `enter_setup` ran — a freshly installed
  realm reports `setup` with `realm_name: "Default Realm"`. Use the task
  records (or the realm's own name/network fields) to tell them apart.

#### Frontend asset permissions are Casals's to grant

The realm backend needs `Commit` on its frontend asset canister (`/custom/`
branding, `/ext/` extension frontends). Casals grants it to the paired stand
backend when it provisions the frontend bundle. The installer holds no
`ManagePermissions` there and **must not** be made a lasting controller of a
realm asset canister — it verifies the grant with `list_permitted` and reports
a precise failure when it is missing. Remaining platform-side work:
[docs/CASALS_FOLLOWUP_ASSET_PERMISSIONS.md](docs/CASALS_FOLLOWUP_ASSET_PERMISSIONS.md).

**Deploy precondition:** before deploying this installer, `get_installer_config` must show a non-empty `registry_backend_id` and `casals_canister_id`. Otherwise only controllers can enqueue, cancel or report.

#### Platform provisioner (Casals)

Casals is the GaaS **platform provisioner** — an external on-chain orchestrator ([smart-social-contracts/casals](https://github.com/smart-social-contracts/casals)), not a canister built from this repo.

The installer → Casals contract is **runtime, by canister ID**. `InstallerConfig` on the realm_installer canister holds:

| Field | Role |
|---|---|
| `provision_via_casals` | Opt-in switch (`0` = off-Casals path, the default) |
| `casals_canister_id` | Conductor canister the installer calls |
| `casals_section` | Casals section name (default `Deployments`) |

When enabled, the registry schedules `provision_via_casals(job_id)` after enqueue. **realms** fleet ops operate the Casals conductors per network (see table above); any conforming conductor can serve a network.

Local development can run with `provision_via_casals = 0` (off-Casals path) so contributors need not deploy a local Casals conductor.

Full queue E2E: `.github/workflows/gaas-e2e.yml` (`casals up -e local`, then a wizard deploy against the local installer).

## Debugging Python canisters (`__shell__`)

Registry backend and installer are Basilisk canisters. They offer Basilisk's `__shell__` and not its `__browse__`:
read their rows through their own methods, or through `__shell__` as a controller.

### `__shell__` — Python REPL (update)

Requires your identity to be a **canister controller**:

```bash
icp canister call <realm-registry-backend> __shell__ \
  '("from realm_registry_backend.core.models import RealmRecord; print(len(list(RealmRecord.instances())))")' \
  -n ic --identity <controller identity>
```

List realms quickly, the newest 500 (`(opt "<last id>")` gives the next page):

```bash
icp canister call <realm-registry-backend> list_realms '(null)' \
  --query -n ic
```

## Basilisk builds

```bash
python3 -m venv .venv-basilisk
.venv-basilisk/bin/pip install ic-basilisk==0.14.2 ic-basilisk-toolkit==0.5.3 \
  ic-python-db==0.11.0 ic-python-logging==0.3.4
export PATH="$PWD/.venv-basilisk/bin:$PATH"

python scripts/pack_registry_backend.py                    # production (default)
python scripts/pack_registry_backend.py --variant test     # test: can_test_mode, test flags
python -m basilisk realm_installer src/realm_installer/main.py
```

Registry/installer use the **default** CPython template (not the Cedar realm-backend template).
Never build the registry with a plain `python -m basilisk realm_registry_backend …`: it
packs whichever variant `core/build_variant.py` holds, unchecked.

## Build variants: production vs test

The realm registry backend and the portal (`realm_registry_frontend`) each come in two
builds, like the realm backend and frontend in realms-gos (its AGENTS.md, "Build
variants"). What the production build cannot do is decided when it is built, not by a
setting: a `can_test_mode` or `flag:test_mode` row left in the registry's storage, a
controller's call or a `?testmode=1&ii_bypass=1` URL finds nothing to switch on. Only a
code upgrade to the test build can (which is why the module hash matters, below). In
the portal the test code is left out of the production bundle. In the registry, the test
half of the variant module is absent from the production wasm, and every test path
(`set_test_flags_json`, the `skip_credits` branches, the flag inheritance) is switched off
by the production module's constant answers.

### The registry

**Production is the default.** `scripts/build_variants/{production,test}.py` live outside
the packed tree; `scripts/pack_registry_backend.py --variant …` copies one over
`src/realm_registry_backend/core/build_variant.py`, packs, and copies production back
whatever happened. It then byte-scans the wasm for the test-only symbols
(`TEST_ONLY_SYMBOLS`, defined only in `test.py`): a production wasm holding them fails,
and so does a test wasm missing them. `--check <file.wasm[.gz]> --variant …` runs the same
scan on a wasm that exists already, without building; the release runs it on both
published assets after the last copy, so neither can carry the other's build.

| | Production | Test |
|---|---|---|
| Test flags (`test_mode`, `ii_bypass`, `user_self_registration`, …) | refused when set; stored ones read as off | taken anywhere but network `ic` |
| `can_test_mode` (no credit checks; installed realms may take test settings) | refused when configured; a stored one reads as off | as configured |
| `disable_card_billing`, `assistant_experimental_notice` | taken | taken |
| `build_variant` in `get_env_config`, `get_runtime_flags`, `/version` | `production` | `test` |
| Test-only symbols in the wasm | absent | present |

A release attaches both: `realm-registry-backend-<tag>.wasm.gz` (production) and
`realm-registry-backend-test-<tag>.wasm.gz` (test), each with its module hash in
`checksums.txt`. Up to v0.7.0 they are `realm_registry_backend.wasm.gz` and
`realm_registry_backend-test.wasm.gz`.

**Which runs where.** A local stack, whose sheet sets `can_test_mode: true`, needs the
test build: `realms mundus up` and realms-gos's `scripts/e2e_gaas.sh` pack it from
source. `casals.json`'s `local` and `production` environments share one
`realm-registry-backend` wasm row, so the local environment cannot pin the `-test` asset
on its own yet (a separate local sheet, or a per-environment wasm in Casals, would); until
then it keeps the one-build release it pins. None of the mainnet sheets (production,
staging, test, demo) sets `can_test_mode`, and the demo's test settings are the realms'
own (realms-gos's test realm build), not the registry's. **But the live staging registry
has `can_test_mode: true`** (anonymous `get_env_config`, 3 Dec 2026; production's is
`false`): it is stored outside the sheet, since `casals.staging.json`'s `configure` row
never sends the key and `casals up` compares only the keys a row declares.
demo.gos.earth served that registry then; it has its own since (`casals export -e demo`).
The production build would turn it off at the
upgrade: deployments start charging credits (card billing is disabled on staging, so
testers need vouchers), and a job enqueued before the upgrade without a hold no longer
settles as `skipped_can_test_mode`. **Staging's move to a two-build release is therefore
a decision, not a pin bump:** the production registry (credits as in production) or the
test one.

In the unit tests, a plain import is the production build; a test that needs
`can_test_mode` or test flags asks for the `registry_test_build` fixture
(`tests/conftest.py`). `tests/backend/test_build_variants.py` covers both builds and the
packer.

### The portal

```bash
npm run build --workspace=realm_registry_frontend                         # production (default)
GAAS_BUILD_VARIANT=test npm run build --workspace=realm_registry_frontend # test
python3 scripts/check_portal_variant.py src/realm_registry_frontend/dist production|test
```

`GAAS_BUILD_VARIANT` unset or empty is production; only the exact value `test` opts in, and
any other value fails the build (`scripts/build-variant.js`). It becomes the compile-time
constant `__GAAS_TEST_BUILD__`. The test identities (`auth.js`, `test-identities.js`), the
test-flags panel, the test-mode banner, the `VITE_TEST_MODE_II_BYPASS`
override (`config.js`) and the registry's test flags (`stores/registryRuntimeFlags.js`)
all check it first, **as a literal**: the bundler drops a branch behind `false`, but it
cannot see that a call such as `getTestModeIIBypass()` returns false. A production bundle
therefore holds none of that code, and reads every test flag as off whatever the registry
answers. The two ordinary flags (card billing, the assistant notice) work in both.

`scripts/check_portal_variant.py` scans a dist for two sentinels placed inside the test code:
`GAAS_PORTAL_TEST_BUILD_AUTH` (read by `_createTestIdentity`, the one entry to every
test-identity login) and `GAAS_PORTAL_TEST_FLAGS_PANEL` (the panel's dialog). A production
dist must hold neither, a test dist both. CI builds and checks both variants on every PR;
a release attaches `realm-registry-frontend-<tag>.tar.gz` (production) and
`realm-registry-frontend-test-<tag>.tar.gz` (test), each with its manifest and bundle hash.

Every mainnet environment serves the production portal (the registry test flags of
production and staging, which demo.gos.earth then shared, were all off on 3 Dec 2026; test's
were not read). A local stack, whose sign-in uses the test identities, builds the test one:
`realms mundus up` and realms-gos's `scripts/e2e_gaas.sh` set `GAAS_BUILD_VARIANT=test`.
The same rule holds for the dev server: `GAAS_BUILD_VARIANT=test npm start
--workspace=realm_registry_frontend` for the `VITE_TEST_MODE_II_BYPASS` override;
without it that is ignored.

## Tests

```bash
# Unit tests — no replica
pip install -r requirements-dev.txt
python3 -m pytest tests/backend/ -q

# Frontend
npm ci && npm test --workspace=realm_registry_frontend

# Integration (requires deployed realm_installer on a local network)
icp network start -d
icp deploy realm_installer realm_registry_backend
python3 tests/integration/test_realm_installer_api.py
```

`realm_registry_backend` and `realm_installer` declare `service : (text) -> {…}`
(their `@init` takes a config JSON string), so an install needs an argument or it
fails with **"Expected arguments but found none"**. `icp.yaml` carries
`init_args: '("")'` for both — an empty config, which both `@init` bodies skip. A
new Basilisk canister with init parameters needs the same entry;
`tests/backend/test_icp_init_args.py` fails if one is missing.

## Relationship to Realms GOS

The **realms** repo consumes GaaS release artifacts. Its deployment descriptors may reference remote WASM URLs from this repo's GitHub Releases for registry/installer when running local mundus stacks. Live test/demo/staging canister IDs remain in **this** repo's `canister_ids.json`.
