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
| get_deployment_job_status | open Q1: code allows | open Q1: code allows | allowed | open Q1: code allows | open Q1: code allows | open Q1: code allows | allowed | names a job |
| get_deploy_task_status | open Q1: code allows | open Q1: code allows | allowed | open Q1: code allows | open Q1: code allows | open Q1: code allows | allowed | names a job |
| get_deployment_manifest | refused | refused | allowed | refused | refused | refused | allowed | the job's owner or a controller |
| list_deployment_jobs | allowed | allowed | allowed | allowed | allowed | allowed | allowed | answers everybody, each with only their own jobs; a controller with all |
| cancel_deployment | refused | refused | refused | refused | allowed | refused | allowed | the configured registry or a controller (AGENTS.md) |
| finalize_deployment | refused | refused | refused | refused | refused | refused | allowed | controller only |
| delete_deployment_job | refused | refused | allowed | refused | refused | refused | refused | a failed job: its owner only |
| destroy_realm_job | refused | refused | allowed | refused | refused | refused | refused | an alpha realm: its owner only |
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

- **Q1.** `get_deployment_job_status` and `get_deploy_task_status` answer anyone who names a job id: the requester's
  principal, the realm's canisters, the steps and their errors. Job ids are `job_<time to the second>_<4 hex digits>`,
  so they can be guessed for a known time. AGENTS.md says only "poll job state"; the portal polls the requester's own
  jobs. I would expect the job's owner and controllers (and the registry, if it ever polls).
