export const idlFactory = ({ IDL }) => {
  const UserCreditsRecord = IDL.Record({
    'total_spent' : IDL.Nat64,
    'balance' : IDL.Nat64,
    'principal_id' : IDL.Text,
    'total_purchased' : IDL.Nat64,
  });
  const AddCreditsResult = IDL.Variant({
    'Ok' : UserCreditsRecord,
    'Err' : IDL.Text,
  });
  const BillingStatusRecord = IDL.Record({
    'total_spent' : IDL.Nat64,
    'total_balance' : IDL.Nat64,
    'total_purchased' : IDL.Nat64,
    'users_count' : IDL.Nat64,
  });
  const GetBillingStatusResult = IDL.Variant({
    'Ok' : BillingStatusRecord,
    'Err' : IDL.Text,
  });
  const GenericResult = IDL.Variant({ 'Ok' : IDL.Text, 'Err' : IDL.Text });
  const DeductCreditsResult = IDL.Variant({
    'Ok' : UserCreditsRecord,
    'Err' : IDL.Text,
  });
  const GetCreditsResult = IDL.Variant({
    'Ok' : UserCreditsRecord,
    'Err' : IDL.Text,
  });
  const UpgradeResult = IDL.Variant({ 'Ok' : IDL.Text, 'Err' : IDL.Text });
  const RealmRecord = IDL.Record({
    'id' : IDL.Text,
    'url' : IDL.Text,
    'logo' : IDL.Text,
    'name' : IDL.Text,
    'created_at' : IDL.Float64,
    'listing_status' : IDL.Text,
    'backend_url' : IDL.Text,
    'frontend_canister_id' : IDL.Text,
    'users_count' : IDL.Nat64,
    'unlisted' : IDL.Opt(IDL.Bool),
  });
  const GetRealmResult = IDL.Variant({ 'Ok' : RealmRecord, 'Err' : IDL.Text });
  const CreditTransactionRecord = IDL.Record({
    'id' : IDL.Text,
    'transaction_type' : IDL.Text,
    'description' : IDL.Text,
    'timestamp' : IDL.Float64,
    'stripe_session_id' : IDL.Text,
    'principal_id' : IDL.Text,
    'amount' : IDL.Nat64,
  });
  const TransactionHistoryResult = IDL.Variant({
    'Ok' : IDL.Vec(CreditTransactionRecord),
    'Err' : IDL.Text,
  });
  const Header = IDL.Tuple(IDL.Text, IDL.Text);
  const HttpRequest = IDL.Record({
    'url' : IDL.Text,
    'method' : IDL.Text,
    'body' : IDL.Vec(IDL.Nat8),
    'headers' : IDL.Vec(Header),
  });
  const HttpResponseIncoming = IDL.Record({
    'body' : IDL.Vec(IDL.Nat8),
    'headers' : IDL.Vec(Header),
    'upgrade' : IDL.Opt(IDL.Bool),
    'streaming_strategy' : IDL.Opt(IDL.Text),
    'status_code' : IDL.Nat16,
  });
  const AddRealmResult = IDL.Variant({ 'Ok' : IDL.Text, 'Err' : IDL.Text });
  const StatusRecord = IDL.Record({
    'python_version' : IDL.Text,
    'status' : IDL.Text,
    'realms_count' : IDL.Nat64,
    'version' : IDL.Text,
    'dependencies' : IDL.Vec(IDL.Text),
    'commit' : IDL.Text,
    'commit_datetime' : IDL.Text,
  });
  const GetStatusResult = IDL.Variant({
    'Ok' : StatusRecord,
    'Err' : IDL.Text,
  });
  return IDL.Service({
    '__get_candid_interface_tmp_hack' : IDL.Func([], [IDL.Text], ['query']),
    '__shell__' : IDL.Func([IDL.Text], [IDL.Text], []),
    'add_credits' : IDL.Func(
        [IDL.Text, IDL.Nat64, IDL.Text, IDL.Text],
        [AddCreditsResult],
        [],
      ),
    'billing_status' : IDL.Func([], [GetBillingStatusResult], ['query']),
    'claim_slug' : IDL.Func(
        [
          IDL.Text,
          IDL.Text,
          IDL.Text,
          IDL.Text,
          IDL.Text,
          IDL.Opt(IDL.Text),
          IDL.Opt(IDL.Text),
          IDL.Opt(IDL.Text),
          IDL.Opt(IDL.Text),
        ],
        [GenericResult],
        [],
      ),
    'configure' : IDL.Func([IDL.Text], [GenericResult], []),
    'configure_activity' : IDL.Func([IDL.Text], [IDL.Text], []),
    'create_invitation_codes' : IDL.Func([IDL.Text], [IDL.Text], []),
    'deactivate_principal' : IDL.Func([IDL.Text], [GenericResult], []),
    'deduct_credits' : IDL.Func(
        [IDL.Text, IDL.Nat64, IDL.Text],
        [DeductCreditsResult],
        [],
      ),
    'deployment_failed' : IDL.Func(
        [IDL.Text, IDL.Text, IDL.Text],
        [IDL.Text],
        [],
      ),
    'deployment_retried' : IDL.Func([IDL.Text, IDL.Text], [IDL.Text], []),
    'deployment_succeeded' : IDL.Func([IDL.Text, IDL.Text], [IDL.Text], []),
    'get_credits' : IDL.Func([IDL.Text], [GetCreditsResult], ['query']),
    'get_env_config' : IDL.Func([], [IDL.Text], ['query']),
    'get_invitation_mode' : IDL.Func([], [GenericResult], ['query']),
    'get_latest_version' : IDL.Func([], [UpgradeResult], ['query']),
    'get_legal_text' : IDL.Func([IDL.Text], [IDL.Text], ['query']),
    'get_listings' : IDL.Func([IDL.Text], [IDL.Text], ['query']),
    'get_realm' : IDL.Func([IDL.Text], [GetRealmResult], ['query']),
    'get_runtime_flags' : IDL.Func([], [IDL.Text], ['query']),
    'get_transactions' : IDL.Func(
        [IDL.Text, IDL.Nat64],
        [TransactionHistoryResult],
        ['query'],
      ),
    'http_request' : IDL.Func([HttpRequest], [HttpResponseIncoming], ['query']),
    'http_request_update' : IDL.Func([HttpRequest], [HttpResponseIncoming], []),
    'is_principal_activated' : IDL.Func([IDL.Text], [GenericResult], ['query']),
    'issue_voucher' : IDL.Func([IDL.Text], [IDL.Text], []),
    'list_activated_principals' : IDL.Func([], [IDL.Text], ['query']),
    'list_activity' : IDL.Func([IDL.Nat, IDL.Nat], [IDL.Text], ['query']),
    'list_invitation_codes' : IDL.Func([], [IDL.Text], ['query']),
    'list_listings' : IDL.Func([IDL.Nat, IDL.Nat], [IDL.Text], ['query']),
    'list_pending_pretty_hostnames' : IDL.Func([], [IDL.Text], ['query']),
    'list_realms' : IDL.Func([], [IDL.Vec(RealmRecord)], ['query']),
    'list_unpaid_deployments' : IDL.Func([], [IDL.Text], ['query']),
    'list_versions' : IDL.Func([], [IDL.Text], ['query']),
    'listing_publish' : IDL.Func([IDL.Text], [IDL.Text], []),
    'my_voucher_redemptions' : IDL.Func([], [IDL.Text], ['query']),
    'publish_version' : IDL.Func([IDL.Text], [UpgradeResult], []),
    'realm_count' : IDL.Func([], [IDL.Nat64], ['query']),
    'realm_setup_completed' : IDL.Func([IDL.Text], [IDL.Text], []),
    'redeem_invitation_code' : IDL.Func([IDL.Text], [GenericResult], []),
    'redeem_voucher' : IDL.Func([IDL.Text], [IDL.Text], []),
    'register_realm' : IDL.Func(
        [IDL.Text, IDL.Text, IDL.Text, IDL.Text, IDL.Text],
        [AddRealmResult],
        [],
      ),
    'remove_realm' : IDL.Func([IDL.Text], [AddRealmResult], []),
    'request_deployment' : IDL.Func([IDL.Text], [IDL.Text], []),
    'request_upgrade' : IDL.Func([IDL.Text], [IDL.Text], []),
    'resolve_slug' : IDL.Func([IDL.Text], [GenericResult], []),
    'revoke_invitation_code' : IDL.Func([IDL.Text], [GenericResult], []),
    'set_alpha_message' : IDL.Func([IDL.Text], [IDL.Text], []),
    'set_canister_config_json' : IDL.Func([IDL.Text], [IDL.Text], []),
    'set_developer_terms' : IDL.Func([IDL.Text], [IDL.Text], []),
    'set_invitation_mode' : IDL.Func([IDL.Text], [GenericResult], []),
    'set_join_screen' : IDL.Func([IDL.Text], [IDL.Text], []),
    'set_pretty_hostname_status' : IDL.Func(
        [IDL.Text, IDL.Text],
        [GenericResult],
        [],
      ),
    'set_privacy' : IDL.Func([IDL.Text], [IDL.Text], []),
    'set_signin_screen' : IDL.Func([IDL.Text], [IDL.Text], []),
    'set_terms' : IDL.Func([IDL.Text], [IDL.Text], []),
    'set_test_flags_json' : IDL.Func([IDL.Text], [IDL.Text], []),
    'status' : IDL.Func([], [GetStatusResult], ['query']),
  });
};
export const init = ({ IDL }) => { return [IDL.Text]; };
