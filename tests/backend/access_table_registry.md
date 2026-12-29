# Who may call what: the realm registry backend

Every public method of `realm_registry_backend.did`, against every kind of caller, in the production build (the
checked-in default). The expected answer comes from AGENTS.md, the docstrings and what the method is for;
`test_access_table_registry.py` calls each method as each caller and compares. A method in the `.did` without a row, or
a row without a method, fails that test.

Callers, as the test sets them up:

- **anonymous**: the anonymous principal.
- **stranger**: a signed-in principal that holds nothing here. Every person and service below, the controller
  included, calls with a self-authenticating principal; the realms and the installer are canisters.
- **user**: the user the call names (their credits, transactions, activation); holds 20 credits and is activated.
- **other user**: another user with credits of their own, calling about the first user's records.
- **realm**: the registered realm the call names, with a frontend, a slug and credits.
- **other realm**: another registered realm, with its own slug.
- **listing publisher**: on `listing_publishers`, owner of the listing `atlas-listing`, which has no canister.
- **billing service**: the configured `billing_service_principal`.
- **installer**: the configured `installer_id`.
- **controller**: a controller of the canister.

Cells: `allowed`, `refused` (refused for lack of permission, and nothing stored changed), or `open Qn: code allows` /
`open Qn: code refuses` / `open Qn: code fails` (an error that is not about permission) where the code does not do
what the docs and the method's purpose lead one to expect. The test
holds an open cell to what the code does today, so it stays visible until the question is decided. A row name with
`[…]` is a second case of the same method with other arguments.

| method | anonymous | stranger | user | other user | realm | other realm | listing publisher | billing service | installer | controller | notes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| status | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | public: version and health |
| http_request | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | public: GET /version; asks for an update |
| http_request_update | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | public: GET /version |
| list_realms | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | public directory; unlisted realms left out |
| register_realm | refused | refused | refused | refused | allowed | refused | refused | refused | allowed | allowed | names the realm: the realm itself, its installer or a controller |
| register_realm [itself] | refused | refused | refused | refused | allowed | allowed | refused | refused | allowed | refused | the caller registers itself: any canister, as other GOS implementations may; no key |
| get_realm | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | public: anyone with a realm's id (AGENTS.md, Unlisted realms) |
| remove_realm | refused | refused | refused | refused | allowed | refused | refused | refused | allowed | allowed | names the realm |
| remove_realm [a listing] | refused | refused | refused | refused | refused | refused | allowed | refused | refused | allowed | a listing without a canister: its publisher |
| realm_count | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | public, unlisted realms counted |
| listing_publish | refused | refused | refused | refused | allowed | refused | refused | refused | refused | refused | names the realm: a realm publishes its own listing |
| listing_publish [a listing] | refused | refused | refused | refused | refused | refused | allowed | refused | refused | allowed | a listing without a canister: its publisher |
| list_listings | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | public directory; unlisted listings left out |
| get_listings | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | public directory; unlisted listings left out |
| list_activity | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | public feed; unlisted realms left out |
| configure_activity | refused | refused | refused | refused | refused | refused | refused | refused | refused | allowed | controller only |
| realm_setup_completed | refused | refused | refused | refused | allowed | refused | refused | refused | refused | allowed | the realm reports its own setup done |
| claim_slug [new slug] | refused | refused | refused | refused | refused | refused | refused | refused | allowed | allowed | only the installer or a controller creates a slug (AGENTS.md) |
| claim_slug [the realm's slug] | refused | refused | refused | refused | allowed | refused | refused | refused | allowed | allowed | updates the realm's slug |
| claim_slug [another frontend] | refused | refused | refused | refused | allowed | refused | refused | refused | refused | allowed | the frontend of a slug: the realm or a controller (AGENTS.md) |
| resolve_slug | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | public: the portal's router |
| list_pending_pretty_hostnames | refused | refused | refused | refused | refused | refused | refused | refused | refused | allowed | controller only (AGENTS.md) |
| set_pretty_hostname_status | refused | refused | refused | refused | refused | refused | refused | refused | refused | allowed | controller only (AGENTS.md) |
| get_credits | refused | refused | allowed | refused | refused | refused | refused | allowed | refused | allowed | names the user: the user, the billing service or a controller |
| add_credits | refused | refused | refused | refused | refused | refused | refused | allowed | refused | refused | the configured billing service only |
| deduct_credits | refused | refused | refused | refused | refused | refused | refused | allowed | refused | refused | the configured billing service only |
| issue_voucher | refused | refused | refused | refused | refused | refused | refused | refused | refused | allowed | controller only |
| redeem_voucher | refused | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | any signed-in caller; credits the caller |
| my_voucher_redemptions | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | answers everybody, each with only their own redemptions |
| get_transactions | refused | refused | allowed | refused | refused | refused | refused | allowed | refused | allowed | names the user: the user, the billing service or a controller |
| billing_status | refused | refused | refused | refused | refused | refused | refused | allowed | refused | allowed | totals over every user |
| request_deployment | refused | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | any signed-in caller with the credits |
| deployment_failed | refused | refused | refused | refused | refused | refused | refused | refused | allowed | refused | the configured installer only (AGENTS.md) |
| deployment_succeeded | refused | refused | refused | refused | refused | refused | refused | refused | allowed | refused | the configured installer only (AGENTS.md) |
| deployment_retried | refused | refused | refused | refused | refused | refused | refused | refused | allowed | refused | the configured installer only (AGENTS.md) |
| publish_version | refused | refused | refused | refused | refused | refused | refused | refused | refused | allowed | controller only |
| get_latest_version | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | public release catalog |
| list_versions | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | public release catalog |
| list_unpaid_deployments | refused | refused | refused | refused | refused | refused | refused | refused | refused | allowed | controller only: deployments that succeeded with no credits held |
| request_upgrade | refused | refused | refused | refused | refused | refused | refused | refused | refused | refused | not available yet: everyone but a controller is refused first; a controller is not the realm's backend |
| get_invitation_mode | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | public |
| is_principal_activated | refused | refused | allowed | refused | refused | refused | refused | refused | refused | allowed | invitation mode on, names the user: the user or a controller |
| is_principal_activated [invitation mode off] | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | "open" to anyone |
| redeem_invitation_code | refused | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | any signed-in caller; activates the caller |
| set_invitation_mode | refused | refused | refused | refused | refused | refused | refused | refused | refused | allowed | controller only |
| create_invitation_codes | refused | refused | refused | refused | refused | refused | refused | refused | refused | allowed | controller only |
| revoke_invitation_code | refused | refused | refused | refused | refused | refused | refused | refused | refused | allowed | controller only |
| deactivate_principal | refused | refused | refused | refused | refused | refused | refused | refused | refused | allowed | controller only |
| list_invitation_codes | refused | refused | refused | refused | refused | refused | refused | refused | refused | allowed | controller only |
| list_activated_principals | refused | refused | refused | refused | refused | refused | refused | refused | refused | allowed | controller only |
| configure | refused | refused | refused | refused | refused | refused | refused | refused | refused | allowed | controller only |
| get_env_config | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | public: the portal reads it |
| get_runtime_flags | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | public: the portal reads it |
| set_alpha_message | refused | refused | refused | refused | refused | refused | refused | refused | refused | allowed | controller only: the words of the portal's Alpha bar |
| set_terms | refused | refused | refused | refused | refused | refused | refused | refused | refused | allowed | controller only: the portal's Terms of Use |
| set_privacy | refused | refused | refused | refused | refused | refused | refused | refused | refused | allowed | controller only: the portal's Privacy Policy |
| set_signin_screen | refused | refused | refused | refused | refused | refused | refused | refused | refused | allowed | controller only: what people accept before they sign in |
| set_join_screen | refused | refused | refused | refused | refused | refused | refused | refused | refused | allowed | controller only: what people accept before they join a realm |
| set_developer_terms | refused | refused | refused | refused | refused | refused | refused | refused | refused | allowed | controller only: what people accept before they publish on the marketplace |
| get_legal_text | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | public: the portal, the realms and realmsgos.org read it |
| set_canister_config_json | refused | refused | refused | refused | refused | refused | refused | refused | refused | allowed | controller only |
| set_test_flags_json | refused | refused | refused | refused | refused | refused | refused | refused | refused | refused | nobody in the production build: no test flags |
| __shell__ | refused | refused | refused | refused | refused | refused | refused | refused | refused | allowed | built in by basilisk, controllers only; not called here |
| __get_candid_interface_tmp_hack | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | built in by basilisk; not called here |

## Open questions

None.

## Decided

- **Q2, Q7** (24 Dec): `get_credits` and `get_transactions` answer the principal itself, the billing service and
  controllers; anyone else, the anonymous principal included, gets a permission error. `get_transactions` reads the
  account's own rows through its history (`api/credits.py`).
- **Q3** (24 Dec): `billing_status` answers the billing service and controllers.
- **Q5** (24 Dec): `is_principal_activated` answers the principal itself and controllers; "open", while invitation mode
  is off, goes to anyone.
- **Q1** (24 Dec): a caller registers itself only if it is a canister; the anonymous principal and self-authenticating
  ones (a person's or a service's key) are refused. The directory takes canisters that are not realms of ours: other
  implementations may list themselves.
- **Q4** (24 Dec): the code was right. With a billing service configured only that service changes balances; admins
  give credits with vouchers. AGENTS.md says so now.
- **Q6** (24 Dec): `request_deployment` refuses the anonymous principal before any other check.
