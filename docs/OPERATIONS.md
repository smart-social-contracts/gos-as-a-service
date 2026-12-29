# Operating GaaS

The whole platform — conductor, governance multisig, file registry, realm
registry backend + portal, realm installer, marketplace, and the template every
realm stand is built from — is declared in [`casals.json`](../casals.json).
The Casals runbook (`Casals/docs/OPERATIONS.md`) explains the commands; this
page is what is specific to GaaS.

## Commands

The sheet installs release artifacts, so there is no local build step. From
the Casals checkout, with `gos-as-a-service` and `realms` as siblings:

```sh
# prod-session: a short-lived `icp identity delegation` from prod-identity — one touch for the run
# (recipe: Casals/docs/OPERATIONS.md, "Hardware keys")
export CASALS_HOME=…                 # where the first `up` wrote gaas.production.json (default ~/.casals)

# first create of this orchestra (no gaas.production.json yet)
python3 -m casals_cli.main -e production --identity prod-session up ../gos-as-a-service/casals.json --bootstrap --yes
# a later run, once bindings exist
python3 -m casals_cli.main -e production --identity prod-session up ../gos-as-a-service/casals.json --yes
```

`casals up` does not write DNS and does not publish codices. Those are the
next two commands (`Custom domain` and `Content` below). A laptop uses the
Casals e2e harness, then the same publish step; `realms/scripts/local_up.sh --gaas`
runs that plus one realm minted through the portal.

```sh
# roll a new realm build onto the realms that already exist (a release, not an up)
python3 -m casals_cli.main -e production --identity prod-session upgrade ../gos-as-a-service/casals.json --wasm realm-backend --section Deployments
python3 -m casals_cli.main -e production --identity prod-session upgrade ../gos-as-a-service/casals.json --content frontend/realm-assets/main
```

## `up`

The registry rows are `release:` pins. `casals up` downloads them and
converges the orchestra. From the Casals repo:

```sh
python -m casals_cli.main -e local --identity local-dev up ../gos-as-a-service/casals.json --yes
```

The same command with `-e production` and the environment's deployer identity
is the production procedure; the differences between environments (principals,
budgets, flags such as `test_flags.ii_bypass`) are the `environments` block of
the sheet, nothing else. Production additionally requires `sha256` pins on
every `registry.wasms` and `registry.bundles` row (bundles hash as in
`Casals/docs/BUNDLES.md`), reads the
conductor id from `$CASALS_HOME/<orchestra>.production.json` (set
`CASALS_HOME` to where the first `up` wrote it — a missing binding is a stop,
not a silent second conductor), and with a touch-policy hardware key is run
as a short-lived `icp identity delegation` session identity so the whole run
costs one touch (`Casals/docs/OPERATIONS.md`, "Hardware keys").

### Existing realms are not touched by `up`

Realm stands are minted by the installer from the `Deployments` section's
`stand_template`, and each mint builds itself (Casals #52: `create_stand`
arms a one-shot build for that stand). `casals up` builds what the sheet
declares and is a no-op afterwards — a bumped realm wasm or realm frontend
bundle in the template reaches new mints only. Rolling it onto realms that
already exist is a release: `casals upgrade casals.json --wasm realm-backend
--section Deployments` (or `--stand realm-<x>` for one), `casals upgrade casals.json
--content frontend/realm-assets/main` for the frontend bundle. Baton-governed
members come back as `pending` until the baton's other commanders approve.
The e2e corpus' `dynamic-stands` orchestra runs exactly this shape.

### Test money, the steps by hand

`casals up` stops on a site that is already built, so there these parts of the sheet are applied by hand, in this order:

1. `casals upgrade casals.json --wasm token-ledger --content frontend/test-money/<version>` uploads both, though no
   canister runs them yet.
2. The stand `test-money` as the sheet has it: the ledger with its `install_arg`, and the page with its `content` and
   its `/canister_ids.js`. Write the values of `$env.…` out: only `up` fills them in.
3. The page's address into the sheet: `test_money_url` is `https://<canister id of test-money-page>.icp0.io`. Casals
   cannot fill it in ([Casals#104](https://github.com/smart-social-contracts/Casals/issues/104)), so it is empty until
   somebody writes it. The page has no domain of its own and needs no DNS record.
4. The portal's `files`: take **all it has now** from `casals export`, and add `/.well-known/ii-alternative-origins` with
   that address written out. Until then Internet Identity refuses to sign anybody in on the page. Casals replaces the
   whole set, so a file left out is deleted: without `/canister_ids.js` the portal stops working, and without
   `/.well-known/ic-domains` it loses its domain. A conductor migrated from Casals 0.6 may not list `ic-domains`: add it
   then, with the portal's host. Then deploy the portal's content.
5. The installer's `configure` with `shared_tokens`, both the page's address and the ledger's canister id written out: a
   call by hand fills in nothing, and the installer would hand `$canister:test-money-ledger` to every new realm as it
   is. From then on new realms get test money, and their invoices link the page. The real tokens need no setting: while
   the realms' release is an alpha (`ALPHA_RELEASE` in realms-gos, after 0.8.3), it leaves them off. To offer one all
   the same, add `"ckBTC": {"available": true}` there; on demo and test the realm's own switch
   `disable_monetary_tokens`, on by default there, has to go off too.

**A site that `casals up` builds from nothing** has the first two already, and needs steps 3 to 5 by hand: the address in
the sheet alone changes nothing on it.

A realm made before keeps its tokens. It takes these with `realm_configure_tokens` and `shared_tokens_json`. In a
federation the capital takes them and passes them on; do that before a realm with test money joins it as a quarter.

## What happens when a realm is deployed

1. The portal wizard calls `realm-registry-backend.request_deployment(manifest)`.
2. The installer calls the conductor's `create_stand({section: "Deployments",
   name, members})` — its entire contract with Casals — and polls `get_tree`.
3. The conductor builds the stand from the `Deployments` template on a
   one-shot timer armed by `create_stand` (a failed round shows as the stand's
   `build_error` in `get_tree`): baton, realm backend, realm frontend, optional
   token; controllers, baton hand-off, `/canister_ids.js` and
   `.ic-assets.json5` all come from the template.
4. Once the members are `installed` the installer bootstraps the realm
   (`enter_setup`, `configure_canister_ids`, `grant_frontend_access`) and
   registers it.
5. A realm grows itself: its backend, a stand commander with `stand.create`,
   calls `create_stand({name, members: ["<stand>-quarter-<n>"]})`.

`casals show` / the conductor frontend list every realm stand like any other.

## Custom domain, after `up`

`casals up` does not touch DNS. `gos.earth` → `realm-registry-frontend` (the
sheet's `domains` block) is applied with the Realms product CLI, which reads
the canister id from the GaaS conductor:

```sh
# from realms/, CASALS_HOME pointing at the bindings `casals up` wrote
realms domains check ../gos-as-a-service/casals.json -e production
export CLOUDFLARE_API_TOKEN=…     # Zone:Read + DNS:Edit on gos.earth; never commit it
realms domains apply ../gos-as-a-service/casals.json -e production
```

Run `apply` before destroying a previous portal frontend; see
`realms/docs/OPERATIONS.md` for what it does.

## Content, after `up`

The installer fetches a new realm's codex and extensions from this orchestra's
`file-registry` (`installer.config.file_registry_id`). `casals up` leaves it
empty; only a principal with an explicit grant can publish there, and the sheet
grants two (config rows on `file-registry`):

- `grant_publish {namespace: "*"}` → the operator: `realms files publish` may
  write every `ext/…` / `codex/…` namespace.
- `grant_publish {namespace: "_approvers"}` → the Realms marketplace, whose
  `review_listing` stamps approvals on the registry a listing names.

Then publish the packages, from the `realms` checkout, as the operator:

```sh
casals -e production export ../gos-as-a-service/casals.json     # bindings: file-registry
export DFX_HSM_PIN=…                                              # hardware key; passed to every icp call
realms files publish -n ic --registry <file-registry> --identity prod-identity
```

A realm minted afterwards with a codex (`realm.codex.package`) or extensions
gets them from here. CI (`gaas-e2e.yml`) publishes `dominion` and
`hello_world`, then mints `ci-realm`; the run fails if the realm does not
list them.

## The Alpha message, without a new portal build

The Alpha bar is on production, staging and the demo; each site's registry has its own message. The registry's controllers
(the conductor and the platform committee) change it with `set_alpha_message`, live at the
visitor's next page load. The argument is JSON, by language (`en`, `de`, `es`, `fr`, `it`, `zh-CN`), each text at most
256 characters:

- `{"en": "…", "es": "…"}`: this message. A language left out shows the English one. It replaces the whole setting.
- `{}`: the portal's own message again.

The words "Alpha version", the links after them and the second bar of staging and the demo stay as they are. To take the
Alpha bar off when the alpha ends, set `ALPHA_RELEASE` to `false` in `lib/environment-bars.js` and release the portal; the
check below then runs without `--alpha`.

From Casals, on `/commanders`: *Canister calls* gives a commander `realm-registry-backend` · `set_alpha_message`; that
commander then runs it there with the JSON above. The grant covers this one method and nothing else of the registry.
Through the committee:

```sh
icp canister call "$GAAS_MULTISIG" propose \
  '(variant { CallCanister = record { canister = principal "<realm-registry-backend>"; method = "set_alpha_message"; arg_json = "{\"en\":\"…\"}" } }, null)' \
  -n ic --identity <operator identity>
icp canister call "$REGISTRY_BACKEND" get_runtime_flags '()' -n ic --query     # alpha_message
```

## The legal texts

No legal text is in the code. The registry's controllers set the portal's three, and may change each at any time without a release:

| Method | Text | Shown |
|---|---|---|
| `set_terms` | Terms of Use | `/terms` |
| `set_privacy` | Privacy Policy | `/privacy` |
| `set_signin_screen` | the screen before Internet Identity | the portal's "Sign in"; a browser asks again when it changes |

Each site has its own registry, so its own three texts. A change shows at the visitor's next page load. The registry keeps only
the text in use, and of every change the date and the SHA-256 (`changes`). The old wording stays in Google Docs, under File >
Version history.

realmsgos.org keeps its own Terms of Use and Privacy Policy, the Developer Terms, and the standard join screen of the realms,
in the marketplace's backend; a realm may have a join screen of its own. So set a change of the first two there too, and check
that both copies are the same: "The legal texts" in
[realms-gos](https://github.com/smart-social-contracts/realms-gos/blob/main/docs/deployment/README.md).

1. In Google Docs, select the whole text and choose Edit > Copy as Markdown. The first line is the title (`# `), and `## `
   starts a heading. Bold and links are drawn; a link must start with `https://` or `mailto:`. In the
   sign-in screen, one line starts with `☐ `, the box to tick, and a line `Button: …` gives the button's words. At most 60,000
   bytes.
2. Set it. On Casals' `/commanders`, as for the Alpha message, paste the whole text, with no JSON or quotes. Through the
   committee, let Python quote a file with the text for the command:

```sh
text=$(python3 -c 'import json, sys; print(json.dumps(sys.stdin.read(), ensure_ascii=False))' < terms.md)
icp canister call "$GAAS_MULTISIG" propose \
  "(variant { CallCanister = record { canister = principal \"<realm-registry-backend>\"; method = \"set_terms\"; arg_json = $text } }, null)" \
  -n ic --identity <operator identity>
icp canister call "$REGISTRY_BACKEND" get_legal_text '("{\"doc\": \"terms\"}")' -n ic --query     # or privacy, signin
```

A text with a mistake is refused with the reason, and the one before stays. To undo a change, set the earlier text again.

Until a text is set, `/terms` and `/privacy` say that it has not been published, and nobody is asked to accept anything. So on a
site that runs a release from before these methods: upgrade the registry, set the three texts, then deploy the portal.

## Checks

After every portal deploy, check that each live portal shows its own bars. A daily workflow (`live-bars.yml`) does it too.

```sh
pip install playwright      # uses the installed Google Chrome
python3 scripts/check_live_bars.py --alpha
```

```sh
# from Casals/: converge + idempotency + a runtime stand, oracle-graded
KEEP=1 SCENARIOS=fresh,idempotent,runtime_stand python tests/e2e/run_e2e.py ../gos-as-a-service/casals.json
# from here: a realm born the way the portal does it
CASALS_HOME=~/.casals python tests/e2e/deploy_realm.py my-realm
```

`deploy_realm.py` prints the realm's frontend and portal URLs; re-running it
with the same name completes in a second (idempotent).
