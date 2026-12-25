# Who may call what: the realm installer

Every public method of `realm_installer.did`, against every kind of caller. The expected answer comes from AGENTS.md
(Realm installer), the docstrings and what the method is for; `test_access_table_installer.py` calls each method as each
caller and compares. A method in the `.did` without a row, or a row without a method, fails that test.

Callers, as the test sets them up (the installer runs on the simulated IC of `installer_sim.py`):

- **anonymous**: the anonymous principal.
- **stranger**: a signed-in principal with no job.
- **owner**: the requester of the job the call names: a completed realm, or for `retry_deployment` and
  `delete_deployment_job` a failed one.
- **other owner**: the requester of the other job, calling about the first.
- **registry**: the configured `registry_principal`.
- **casals**: the configured `casals_canister_id`, the conductor.
- **controller**: a controller of the canister.

Cells: `allowed`, `refused` (refused for lack of permission, and nothing stored changed), or `open Qn: code allows` /
`open Qn: code refuses` / `open Qn: code fails` where the code does not do what the docs and the method's purpose lead
one to expect. The test holds an open cell to what the code does today, so it stays visible until the question is
decided.

| method | anonymous | stranger | owner | other owner | registry | casals | controller | notes |
|---|---|---|---|---|---|---|---|---|
| backfill_job_refs_batch | refused | refused | refused | refused | refused | refused | allowed | maintenance: controller only |
| status | allowed | allowed | allowed | allowed | allowed | allowed | allowed | public: version and health |
| http_request | allowed | allowed | allowed | allowed | allowed | allowed | allowed | public: GET /version; asks for an update |
| http_request_update | allowed | allowed | allowed | allowed | allowed | allowed | allowed | public: GET /version |
| health | allowed | allowed | allowed | allowed | allowed | allowed | allowed | public |
| enqueue_deployment | refused | refused | refused | refused | allowed | refused | allowed | the configured registry or a controller (AGENTS.md) |
| take_pre_upgrade_snapshot | refused | refused | refused | refused | refused | allowed | allowed | Casals or a controller (AGENTS.md) |
| get_pending_deployments | refused | refused | refused | refused | refused | refused | allowed | controller only (AGENTS.md) |
| get_deployment_job_status | allowed | allowed | allowed | allowed | allowed | allowed | allowed | whoever holds the job id, which cannot be guessed; an id made before it had a random part: its owner or a controller (Q1) |
| get_deploy_task_status | allowed | allowed | allowed | allowed | allowed | allowed | allowed | whoever holds the job id, which cannot be guessed; an id made before it had a random part: its owner or a controller (Q1) |
| get_deployment_manifest | refused | refused | allowed | refused | refused | refused | allowed | the job's owner or a controller |
| list_deployment_jobs | allowed | allowed | allowed | allowed | allowed | allowed | allowed | answers everybody, each with only their own jobs; a controller with all |
| cancel_deployment | refused | refused | refused | refused | allowed | refused | allowed | the configured registry or a controller (AGENTS.md) |
| finalize_deployment | refused | refused | refused | refused | refused | refused | allowed | controller only |
| delete_deployment_job | refused | refused | allowed | refused | refused | refused | refused | a failed job: its owner only |
| list_abandoned_stands | refused | refused | refused | refused | refused | refused | allowed | controller only: the stands of deleted jobs, and of failed ones |
| destroy_realm_job | refused | refused | open Q2: code fails | refused | refused | refused | refused | an alpha realm: its owner only; the conductor refuses (Q2) |
| report_deployment_failure | refused | refused | refused | refused | refused | allowed | allowed | Casals or a controller (AGENTS.md) |
| configure | refused | refused | refused | refused | refused | refused | allowed | controller only |
| get_installer_config | allowed | allowed | allowed | allowed | allowed | allowed | allowed | public: the deploy precondition reads it (AGENTS.md) |
| set_casals_config | refused | refused | refused | refused | refused | refused | allowed | controller only |
| get_casals_config | allowed | allowed | allowed | allowed | allowed | allowed | allowed | public |
| retry_deployment | refused | refused | allowed | refused | refused | refused | allowed | a failed job: its owner or a controller (AGENTS.md) |
| provision_via_casals | refused | refused | refused | refused | allowed | refused | allowed | the configured registry or a controller |
| report_canister_ready | refused | refused | refused | refused | refused | allowed | allowed | Casals or a controller (AGENTS.md) |
| report_frontend_verified | refused | refused | refused | refused | refused | allowed | allowed | Casals or a controller (AGENTS.md) |
| get_canister_logs | refused | refused | refused | refused | refused | refused | allowed | controllers; anyone else gets an empty list |
| __shell__ | refused | refused | refused | refused | refused | refused | allowed | built in by basilisk, controllers only; not called here |
| __get_candid_interface_tmp_hack | allowed | allowed | allowed | allowed | allowed | allowed | allowed | built in by basilisk; not called here |

## Open questions

- **Q2.** Destroying a realm: the installer lets the owner of a completed alpha realm call `destroy_realm_job`, but the
  conductor refuses the installer's `stand_destroy` ("unauthorized: needs stand.delete": the sheets give it only
  `stand.create`), and once built the stand's canisters belong to its baton, which the conductor cannot destroy. The
  owner reads "Deleting a realm isn't available yet. Nothing was changed." and nothing changes. Decided 24 Dec: no
  `stand.delete` grant in this release; deleting a realm needs a design (baton or multisig) for the next one.

## Decided

- **Q1** (24 Dec): whoever holds a job id may follow the job: the portal, the AI connector (ggg-mcp) and the CLI read
  these as themselves. So a new job id ends in 128 random bits from the management canister's `raw_rand`, drawn before
  anything is stored; the job's stand and its log lines show it without them (`stand_create_args.public_job_label`).
  A deploy task id is the job id with `deploy_` before it, so it is as hard to guess. Ids made before keep their form,
  and as they can be guessed, a job whose id has no random part answers only its owner or a controller (the portal
  reads a job's status as the signed-in user).
