# Who may call what: the realm registry backend

Every public method of `realm_registry_backend.did`, against every kind of caller, in the production build (the
checked-in default). The expected answer comes from AGENTS.md, the docstrings and what the method is for;
`test_access_table_registry.py` calls each method as each caller and compares. A method in the `.did` without a row, or
a row without a method, fails that test.

Callers, as the test sets them up:

- **anonymous**: the anonymous principal.
- **stranger**: a signed-in principal that holds nothing here.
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
| register_realm [itself] | open Q1: code allows | open Q1: code allows | open Q1: code allows | open Q1: code allows | allowed | allowed | open Q1: code allows | open Q1: code allows | open Q1: code allows | allowed | the caller registers itself as a realm |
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
| get_credits | open Q2: code allows | open Q2: code allows | allowed | open Q2: code allows | open Q2: code allows | open Q2: code allows | open Q2: code allows | allowed | open Q2: code allows | allowed | names the user |
| add_credits | refused | refused | refused | refused | refused | refused | refused | allowed | refused | open Q4: code refuses | the billing service; AGENTS.md: admin or Stripe webhook |
| deduct_credits | refused | refused | refused | refused | refused | refused | refused | allowed | refused | open Q4: code refuses | the billing service; AGENTS.md: admin |
| issue_voucher | refused | refused | refused | refused | refused | refused | refused | refused | refused | allowed | controller only |
| redeem_voucher | refused | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | any signed-in caller; credits the caller |
| my_voucher_redemptions | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | answers everybody, each with only their own redemptions |
| get_transactions | open Q7: code fails | open Q7: code fails | open Q7: code fails | open Q7: code fails | open Q7: code fails | open Q7: code fails | open Q7: code fails | open Q7: code fails | open Q7: code fails | open Q7: code fails | names the user; fails for everyone today (Q7) |
| billing_status | open Q3: code allows | open Q3: code allows | open Q3: code allows | open Q3: code allows | open Q3: code allows | open Q3: code allows | open Q3: code allows | allowed | open Q3: code allows | allowed | totals over every user |
| request_deployment | open Q6: code allows | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | any signed-in caller with the credits |
| deployment_failed | refused | refused | refused | refused | refused | refused | refused | refused | allowed | refused | the configured installer only (AGENTS.md) |
| deployment_succeeded | refused | refused | refused | refused | refused | refused | refused | refused | allowed | refused | the configured installer only (AGENTS.md) |
| deployment_retried | refused | refused | refused | refused | refused | refused | refused | refused | allowed | refused | the configured installer only (AGENTS.md) |
| publish_version | refused | refused | refused | refused | refused | refused | refused | refused | refused | allowed | controller only |
| get_latest_version | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | public release catalog |
| list_versions | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | public release catalog |
| request_upgrade | refused | refused | refused | refused | allowed | refused | refused | refused | refused | refused | a realm upgrades itself |
| get_invitation_mode | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | public |
| is_principal_activated | open Q5: code allows | open Q5: code allows | allowed | open Q5: code allows | open Q5: code allows | open Q5: code allows | open Q5: code allows | open Q5: code allows | open Q5: code allows | allowed | names the user |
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
| set_canister_config_json | refused | refused | refused | refused | refused | refused | refused | refused | refused | allowed | controller only |
| set_test_flags_json | refused | refused | refused | refused | refused | refused | refused | refused | refused | refused | nobody in the production build: no test flags |
| __shell__ | refused | refused | refused | refused | refused | refused | refused | refused | refused | allowed | built in by basilisk, controllers only; not called here |
| __get_candid_interface_tmp_hack | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | allowed | built in by basilisk; not called here |

## Open questions

- **Q1.** `register_realm` with no backend named registers the caller itself. Any principal, the anonymous one included,
  can so add an entry to the public directory (`list_realms`), under any name. The docs speak of a realm registering
  itself; nothing tells a realm canister from a user. I would expect only realms, the installer or a controller.
- **Q2.** `get_credits` and `get_transactions` answer anyone about anyone: a balance, and each transaction with its
  amount, description and Stripe session id. The portal reads them with an anonymous actor
  (`src/realm_registry_frontend/src/lib/canisters.js`, `backend`), passing the signed-in user's principal, and the
  billing service reads them server-side. I would expect the user, the billing service and controllers only; the portal
  would then need to read them as the user.
- **Q3.** `billing_status` gives anyone the number of users and the platform's total balance, purchases and spending. Its
  purpose is an operator's view (the realms CLI calls it "overall billing status across all users"). I would expect the
  billing service and controllers only.
- **Q4.** AGENTS.md (Credits system) has `add_user_credits` called by "Admin / Stripe webhook" and `deduct_user_credits` by
  "Admin". The code refuses a controller as soon as a billing service is configured, and lets only that service in.
  Which is meant?
- **Q5.** `is_principal_activated` tells anyone whether a principal has joined through an invitation. The portal asks it
  about the signed-in user. I would expect the principal itself and controllers.
- **Q6.** `request_deployment` has no check of its own against the anonymous principal; it relies on that principal
  never holding credits (voucher and invitation redemption refuse it, but `add_credits` from the billing service does
  not). I would expect anonymous to be refused outright.
- **Q7.** `get_transactions` fails for every caller: `get_user_transactions` calls `CreditTransaction.all()`, which
  ic-python-db 0.12.0 (the version the build pins) does not have. The portal's "spent this month" reads it. Once it
  works, Q2 applies to it as to `get_credits`.
