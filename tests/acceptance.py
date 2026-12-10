"""The first-slice acceptance plan (005 S1.7, GATE-S1), the P2 correspondence plan (016 section 7, GATE-P2), the
P3 evidence and assessment plan (018 section 9, GATE-P3), the P4 agreements plan (021 section 12, GATE-P4) and the
P5 provisioning plan (023 section 9, GATE-P5) and the P6
staging plan (026 section 11, GATE-STAGING), each mapped to the tests that prove each case (S1-T8; P2 task 2C; P3
task 3C; P4 task 4C; P5 task 5C; P6 task 6C).

Each case names test functions as "module::function", where every parametrized instance counts, or
one instance as "module::function[id]" where a case depends on that instance specifically. tests/conftest.py reports every case at the end of a run as PASS (all its tests ran and passed),
FAIL (any failed or errored), INCOMPLETE (only some ran, e.g. a selected subset) or NOT RUN, and fails
a full run (no selection) unless every case is PASS. tests/test_acceptance.py checks that every name
here exists and that the cases match the plan in 005.

SUPPORTING is evidence the S1-T8 bead also requires that is not a numbered case: the runtime role
contract (ADR-14) and the test-only reset (D-21). It is reported the same way and gated the same way.
"""

import json
import os
import re
import time

CASES = {
    "TEST-S1-01": [
        "test_intake::test_s1_01_valid_submission_records_everything_once",
        "test_onboarding_outcomes::test_django_first_verification_source_requires_an_unfulfilled_native_intent",
        "test_intake::test_s1_01_challenge_lifetime_comes_from_the_setting",
        "test_intake::test_s1_01_the_received_page_carries_no_reference",
        "test_intake::test_s1_01_the_service_runs_as_the_application_role",
    ],
    "TEST-S1-02": [
        "test_intake::test_s1_02_invalid_fields_show_form_errors_and_record_nothing",
        "test_intake::test_s1_02_too_many_fields_is_a_400_and_records_nothing",
        "test_intake::test_s1_02_an_oversized_body_is_a_400_and_records_nothing",
        "test_intake::test_s1_02_an_address_that_normalizes_past_the_column_is_a_form_error",
        "test_intake::test_s1_02_a_file_part_is_a_400_and_records_nothing",
        "test_intake::test_s1_02_a_missing_csrf_token_is_a_403_and_records_nothing",
    ],
    "TEST-S1-03": [
        "test_intake::test_email_key",
        "test_intake::test_email_key_refuses_non_addresses",
        "test_intake::test_s1_03_variants_of_one_key_attach_to_one_application_and_reuse_the_challenge",
        "test_intake::test_s1_03_a_plus_addressed_variant_is_a_different_applicant",
        "test_intake::test_s1_03_a_repeat_after_a_failed_send_supersedes_the_challenge",
        "test_intake::test_s1_03_the_challenge_is_reused_only_while_its_send_is_queued_running_or_done",
        "test_intake::test_s1_03_a_challenge_without_any_send_is_reissued",
        "test_intake::test_s1_03_expiry_is_judged_by_the_database_clock",
        "test_intake::test_s1_03_a_repeat_after_the_challenge_expired_supersedes_it",
        "test_intake::test_s1_03_a_repeat_after_verification_is_unverified_and_goes_to_staff",
        "test_intake::test_s1_03_every_outcome_looks_identical_to_the_applicant",
    ],
    "TEST-S1-04": [
        "test_intake::test_s1_04_two_concurrent_first_submissions_make_one_application",
        "test_intake::test_s1_04_any_other_integrity_error_is_not_swallowed",
        "test_intake::test_s1_04_two_concurrent_repeats_on_an_existing_application_reuse_its_challenge",
        "test_intake::test_s1_04_two_concurrent_repeats_needing_a_new_challenge_create_only_one",
        "test_intake::test_s1_04_smoke_loop_of_concurrent_pairs",
    ],
    "TEST-S1-05": [
        "test_intake::test_s1_05_a_database_failure_commits_nothing_and_shows_try_again[after-application]",
        "test_intake::test_s1_05_a_database_failure_commits_nothing_and_shows_try_again[after-action]",
        "test_intake::test_s1_05_a_database_failure_commits_nothing_and_shows_try_again[connection-lost]",
        "test_intake::test_s1_05_a_database_failure_commits_nothing_and_shows_try_again",
        "test_intake::test_s1_05_simulated_lost_commit_acknowledgment_leaves_the_outcome_unknown_and_a_resubmission_is_safe",
        "test_confirmation::test_s1_05_a_failure_during_confirmation_records_nothing[after-verification-write]",
        "test_confirmation::test_s1_05_a_failure_during_confirmation_records_nothing",
    ],
    "TEST-S1-06": [
        "test_worker::test_s1_06_the_worker_sends_the_queued_verification_and_records_the_outcome",
        "test_acceptance::test_missing_history_receipt_rechecks_same_undispatched_action",
        "test_acceptance::test_member_or_unknown_history_stops_queued_intake_mail",
        "test_worker::test_s1_06_an_action_is_invisible_to_the_worker_until_its_intake_commits",
        "test_worker::test_intake_to_file_sink_through_a_real_worker_process",
        "test_worker::test_the_link_comes_from_the_setting_and_differs_per_key",
        "test_worker::test_old_queued_work_left_behind_when_intake_replaced_the_challenge_sends_nothing",
        "test_worker::test_ineligible_challenges_end_cancelled_without_sending",
        "test_worker::test_mismatched_references_fail_closed_visibly_and_send_nothing",
    ],
    "TEST-S1-07": [
        "test_worker::test_s1_07a_claimed_then_stopped_before_sending_sends_exactly_once",
        "test_worker::test_s1_07b_sink_accepted_then_stopped_before_recording_holds_the_original_challenge",
        "test_worker::test_s1_07c_a_killed_worker_is_recovered_automatically_by_the_running_worker_loop",
        "test_worker::test_a_recording_failure_after_the_sink_accepted_is_left_for_lease_recovery",
        "test_worker::test_the_worker_reconnects_after_its_database_connection_is_lost",
    ],
    "TEST-S1-08": [
        "test_confirmation::test_s1_08_opening_the_link_shows_the_answers_and_changes_nothing",
        "test_confirmation::test_s1_08_confirming_records_contact_control_once",
        "test_confirmation::test_s1_08_end_to_end_from_intake_through_the_worker_to_confirmation",
        "test_confirmation::test_s1_08_a_send_still_queued_when_the_link_is_used_is_cancelled_by_the_worker",
        "test_confirmation::test_s1_08_responses_built_outside_the_view_are_private_too",
        "test_confirmation::test_the_confirm_route_is_the_path_the_link_names",
    ],
    "TEST-S1-09": [
        "test_confirmation::test_s1_08_confirming_records_contact_control_once",  # the already-used token
        "test_confirmation::test_s1_09_a_tampered_or_forged_token_is_refused",
        "test_confirmation::test_s1_09_a_token_signed_with_a_retired_key_past_its_fallback_is_refused",
        "test_confirmation::test_s1_09_an_expired_challenge_is_refused_by_the_database_clock",
        "test_confirmation::test_s1_09_expiry_follows_the_database_clock_not_the_application_clock",
        "test_confirmation::test_s1_09_a_superseded_challenge_is_refused_and_the_new_one_works",
        "test_confirmation::test_s1_09_a_closed_application_cannot_be_confirmed",
        "test_confirmation::test_s1_09_a_post_naming_another_application_s_version_or_no_version_is_refused",
    ],
    "TEST-S1-10": [
        "test_confirmation::test_s1_10_two_concurrent_confirmations_of_one_link_record_it_once",
        "test_confirmation::test_s1_10_a_confirmation_racing_a_repeat_submission[confirmation]",
        "test_confirmation::test_s1_10_a_confirmation_racing_a_repeat_submission[repeat]",
    ],
    "TEST-S1-11": [
        "test_staff::test_s1_11_anonymous_visitors_are_sent_to_login_and_see_no_data",
        "test_staff::test_s1_11_real_login_and_logout_work_with_the_application_role_grants",
        "test_staff::test_s1_11_a_wrong_password_and_a_non_staff_account_cannot_log_in",
        "test_acceptance::test_s1_11_an_established_non_staff_session_reaches_no_staff_page",
        "test_staff::test_s1_11_staff_outside_the_group_are_refused_every_record",
        "test_staff::test_s1_11_every_write_path_is_refused_and_changes_nothing[read-only-staff]",
        "test_staff::test_s1_11_every_write_path_is_refused_and_changes_nothing[django-superuser]",
        "test_staff::test_every_registered_admin_is_read_only_and_the_registry_is_exactly_the_slice_views",
        "test_staff::test_changelist_query_strings_accept_only_the_declared_filters",
    ],
    "TEST-S1-12": [
        "test_staff::test_s1_12_the_group_holds_exactly_the_view_permissions_on_slice_models",
        "test_staff::test_s1_12_staff_follow_one_applicant_from_intake_to_confirmed_contact",
        "test_staff::test_s1_12_a_staff_attention_item_is_listed_and_set_apart_from_completed_steps",
        "test_staff::test_s1_12_the_list_flag_and_the_dossier_follow_one_attention_rule",
        "test_staff::test_s1_12_an_expired_challenge_is_shown_as_expired_in_its_row",
        "test_staff::test_no_staff_page_shows_a_token_link_key_or_secret",
    ],
    "TEST-S1-13": [
        "test_startup::test_check_passes_with_the_test_configuration",
        "test_startup::test_non_postgresql_engine_refuses_to_start[manage-check]",
        "test_startup::test_non_postgresql_engine_refuses_to_start[wsgi-import]",
        "test_worker::test_the_worker_command_refuses_to_start_on_a_guard[non-postgresql]",
        "test_guards::test_postgresql_is_accepted",
        "test_guards::test_missing_default_database_is_reported",
        "test_guards::test_every_non_postgresql_alias_is_reported",
        "test_database::test_connection_is_postgresql_16_15",
        "test_database::test_no_sqlite_database_is_configured_anywhere",
    ],
    "TEST-S1-14": [
        "test_startup::test_provider_credential_variable_refuses_to_start",
        "test_startup::test_smtp_backend_refuses_to_start",
        "test_worker::test_the_worker_command_refuses_to_start_on_a_guard[smtp-backend]",
        "test_worker::test_the_worker_command_refuses_to_start_on_a_guard[provider-credential]",
        # 9kg.31.11: production is admitted; it still refuses a provider credential and a non-sink mail backend
        "test_startup::test_9kg_31_11_production_refuses_a_disallowed_setting",
        "test_startup::test_configured_default_mail_backend_is_a_local_sink",
        "test_guards::test_sink_backends_pass_and_smtp_is_refused",
        "test_guards::test_provider_variables_are_reported_by_name_not_value",
        "test_guards::test_each_listed_credential_name_is_refused_without_its_value",
        "test_guards::test_the_refused_name_list_is_exactly_the_documented_one",
        "test_network_guard::test_connection_to_an_external_address_is_blocked",
        "test_network_guard::test_an_smtp_send_cannot_leave_the_test_process",
        "test_network_guard::test_connect_ex_to_an_external_address_is_blocked",
        "test_acceptance::test_s1_14_ci_receives_no_provider_secret",
    ],
    "TEST-S1-15": [
        "test_acceptance::test_s1_15_the_whole_flow_writes_exactly_the_expected_history",
        "test_acceptance::test_s1_15_no_one_can_change_or_delete_versions_or_events_through_the_admin[read-only-staff]",
        "test_acceptance::test_s1_15_no_one_can_change_or_delete_versions_or_events_through_the_admin[django-superuser]",
        "test_db_roles::test_application_role_cannot_change_submission_versions",
        "test_db_roles::test_application_role_cannot_change_history_events",
    ],
    "TEST-S1-16": [
        "test_acceptance::test_s1_16_no_log_record_across_the_whole_flow_carries_a_token_address_or_name",
        "test_confirmation::test_s1_16_confirmation_logs_carry_no_token_address_or_name",
        "test_confirmation::test_redaction_rewrites_only_the_token",
    ],
    "TEST-S1-17": [
        "test_worker::test_s1_17_a_stale_worker_cannot_record_an_authoritative_result",
        "test_worker::test_s1_17_a_stale_result_cannot_overwrite_a_reclaimed_running_action",
    ],
    "TEST-S1-18": [
        "test_worker::test_s1_18_an_unconfirmed_backend_exchange_is_held_after_one_attempt",
        "test_worker::test_s1_18_a_failed_attempt_is_retried_only_after_the_backoff",
        "test_worker::test_s1_18_a_worker_that_dies_on_every_attempt_is_stopped_by_the_poison_rule",
        "test_acceptance::test_s1_18_a_handler_that_crashes_the_worker_on_every_attempt_is_stopped_by_the_poison_rule",
        "test_worker::test_s1_18_a_handler_defect_is_bounded_and_recorded",
        "test_worker::test_retry_backoff_doubles_per_attempt_and_is_capped",
    ],
    "TEST-S1-19": [
        "test_worker::test_s1_19_held_paused_completed_and_unknown_work_is_never_claimed",
        "test_worker::test_s1_19_a_pause_found_at_the_check_returns_the_action_without_sending",
        "test_worker::test_s1_19_two_workers_competing_for_one_action_claim_it_once",
        "test_worker::test_s1_19_two_worker_loops_process_each_action_exactly_once",
    ],
    "TEST-S1-20": [
        "test_acceptance::test_s1_20_every_named_constraint_exists_in_the_database",
        "test_acceptance::test_s1_20_no_workflow_row_points_at_a_missing_subject_or_input",
        "test_database::test_models_and_migrations_are_in_sync",
        "test_data_model::test_one_open_application_per_email_key_but_terminal_ones_do_not_count",
        "test_data_model::test_version_numbers_are_unique_per_application_and_positive",
        "test_data_model::test_at_most_one_active_challenge_per_application",
        "test_data_model::test_one_adoption_per_version_and_per_application",
        "test_data_model::test_an_adoption_cannot_use_another_applications_version_or_challenge",
        "test_data_model::test_pending_action_idempotency_key_is_unique",
        "test_data_model::test_pending_action_attempts_are_bounded_and_statuses_restricted",
        "test_data_model::test_running_requires_a_lease",
        "test_data_model::test_workflow_models_have_no_foreign_key_to_domain_models",
        "test_data_model::test_outbound_message_is_unique_per_action_attempt",
    ],
    "TEST-S1-21": [
        "test_db_roles::test_application_role_cannot_change_submission_versions",
        "test_db_roles::test_application_role_cannot_change_history_events",
        "test_db_roles::test_the_trigger_refuses_even_the_migration_owner",
        "test_db_roles::test_the_trigger_refuses_truncate_even_for_the_migration_owner",
        "test_db_roles::test_application_role_cannot_disable_triggers_or_grant_itself_privileges",
        "test_db_roles::test_application_role_cannot_switch_off_triggers_for_its_session",
        "test_db_roles::test_application_role_cannot_change_an_adoption",
        "test_db_roles::test_no_ordinary_role_can_truncate_or_delete_adoptions",
        "test_db_roles::test_the_trigger_refuses_adoption_changes_even_for_the_migration_owner",
        "test_db_roles::test_the_orm_cannot_rewrite_or_remove_an_adoption",
        "test_db_roles::test_stated_limitation_the_owner_can_disable_the_trigger",
    ],
    "TEST-S1-22": [
        "test_confirmation::test_s1_22_only_the_version_shown_and_named_is_adopted",
        "test_confirmation::test_s1_22_a_version_arriving_between_get_and_post_stays_unverified_and_goes_to_staff",
    ],
}

SUPPORTING = {
    "ADR-14 runtime role contract": [
        "test_db_roles::test_a_superuser_connection_is_refused",
        "test_db_roles::test_a_web_process_connecting_as_the_owner_is_refused",
        "test_db_roles::test_a_worker_process_connecting_as_the_retention_role_is_refused",
        "test_db_roles::test_the_web_process_refuses_a_privileged_connection",
        "test_db_roles::test_a_stale_management_value_does_not_exempt_the_web_process",
        "test_db_roles::test_this_test_process_runs_as_the_application_role",
        "test_worker::test_a_worker_process_refuses_a_privileged_login",
        "test_staff::test_the_application_role_cannot_elevate_staff_or_write_the_admin_log",
    ],
    "GATE-S1 enforcement": [
        "test_acceptance::test_the_gate_fails_a_full_run_with_a_case_not_pass_and_spares_a_selected_subset",
        "test_acceptance::test_ci_runs_the_whole_suite_with_no_selection",
        "test_ci_shards::test_the_union_covers_every_parametrized_instance_and_unmapped_test",
        "test_ci_shards::test_incomplete_stale_duplicate_or_unsuccessful_evidence_is_refused",
        "test_ci_shards::test_missing_acceptance_cases_and_invalid_registers_are_refused",
        "test_ci_shards::test_the_aggregate_writes_the_full_register_and_removes_stale_success_on_failure",
        "test_ci_shards::test_real_pytest_shards_collect_the_same_manifest_and_merge_without_losing_instances",
        "test_ci_shards::test_sharding_refuses_selected_or_collection_only_runs",
        "test_ci_shards::test_required_checks_preserve_parallel_fast_feedback_and_complete_evidence",
        # 6dt.32.1 and 6dt.32.3: the docs lane and exact-tree reuse can satisfy the runtime gate only fail-closed
        "test_ci_lane::test_ordinary_markdown_changes_on_the_allow_list_are_docs_only",
        "test_ci_lane::test_anything_else_runs_the_full_suite",
        "test_ci_lane::test_unparseable_diff_output_is_refused",
        "test_ci_lane::test_the_real_git_delta_classifies_docs_renames_and_unknown_bases",
        "test_ci_lane::test_an_identical_tree_with_a_green_full_run_is_reused",
        "test_ci_lane::test_an_empty_pull_request_list_is_accepted_when_the_head_binds_the_run",
        "test_ci_lane::test_any_mismatch_or_failure_refuses_reuse",
        "test_ci_lane::test_provider_errors_fall_back_to_the_full_lane",
        "test_ci_lane::test_main_is_reuse_or_full_never_docs",
        "test_ci_lane::test_the_docs_lane_needs_a_green_parent_from_its_own_main_push_run",
        "test_ci_lane::test_the_docs_lane_is_chosen_only_with_a_green_parent_and_known_readers",
        "test_ci_lane::test_the_green_rule_matches_the_release_gate",
        "test_ci_lane::test_every_document_reader_in_the_tree_is_classified",
        "test_ci_lane::test_the_docs_aggregate_counts_each_documentation_test_exactly_once",
        "test_ci_lane::test_incomplete_or_unsuccessful_docs_evidence_is_refused",
        "test_ci_lane::test_the_docs_aggregate_reads_only_this_attempts_artifacts_and_writes_no_register",
        "test_ci_lane::test_receipts_bind_the_lane_tree_and_pass_line",
        "test_ci_lane::test_main_reuse_must_still_verify_in_the_required_job",
        "test_acceptance::test_the_acceptance_map_names_exactly_the_cases_in_005",
        "test_acceptance::test_every_mapped_test_exists",
    ],
    "D-21 test-only privileged reset": [
        "test_db_roles::test_a_committed_write_is_removed_by_an_explicit_reset",
        "test_db_roles::test_protection_holds_after_a_reset",
        "test_db_roles::test_a_reset_against_the_wrong_identity_fails_the_run",
    ],
}


# P2 acceptance plan (016 section 7; GATE-P2): each case names the tests that prove it, by the case numbers
# in their names (a test may prove several cases). Reported and gated like the S1 cases (016 2C).
P2_CASES = {
    "TEST-P2-01": [
        "test_inbound::test_p2_01_a_trusted_reply_is_correlated_and_makes_its_question_reply_pending",
    ],
    "TEST-P2-02": [
        "test_processing::test_p2_10_02_a_single_autoresponder_is_classified_never_answered_and_neither_suppresses_nor_pauses",
        "test_processing::test_p2_34_02_the_loop_threshold_pauses_automation_and_opens_a_staff_item",
    ],
    "TEST-P2-03": [
        "test_outbound::test_p2_03_25_admissible_evidence_resolves_the_message_and_the_attempt_stays_unknown",
    ],
    "TEST-P2-04": [
        "test_reminders::test_e1_a_released_reminder_waits_at_least_the_grace",
        "test_reminders::test_e2_a_frozen_reminder_send_follows_its_question",
        "test_reminders::test_p2_04_a_pending_reply_holds_the_reminder_and_staff_outcomes_release_or_cancel_it",
        "test_reminders::test_p2_04_a_reminder_claimed_while_a_reply_is_pending_is_held_by_the_handler",
        "test_reminders::test_reminder_race_a_frozen_send_past_its_check_completes_once_and_later_reminders_respect_the_reply",
        "test_reminders::test_reminder_race_a_reply_committed_before_the_frozen_send_check_holds_the_mail",
        "test_reminders::test_reminder_race_the_reminder_check_commits_first_and_its_frozen_send_then_respects_the_reply",
        "test_reminders::test_reminder_race_the_reply_commits_before_the_reminder_check_so_no_reminder",
    ],
    "TEST-P2-05": [
        "test_outbound::test_p2_05_a_paused_application_sends_nothing_until_resumed",
        "test_reminders::test_p2_05_a_pause_stops_every_automated_kind_and_resume_spreads_reminders_without_a_burst",
        "test_reminders::test_reconciliation_is_not_held_by_a_pause",
        "test_worker::test_s1_19_held_paused_completed_and_unknown_work_is_never_claimed",
    ],
    "TEST-P2-06": [
        "test_processing::test_c4_staff_association_records_prior_values_and_an_event",
        "test_processing::test_p2_06_53_an_unmatched_message_is_resolved_without_ssh_and_leaves_a_record_without_an_application",
        "test_reminders::test_resolving_an_escalation_needs_resolve_exception",
        "test_staff_screens::test_operator_journey_through_the_normal_screens",
    ],
    "TEST-P2-07": [
        "test_inbound::test_p2_07_46_a_uidvalidity_change_resyncs_with_no_new_effect_even_mid_batch",
    ],
    "TEST-P2-08": [
        "test_processing::test_d3_d4_staff_decide_only_a_persons_trusted_reply_and_need_every_outcome",
        "test_processing::test_staff_reply_accounting_requires_a_bound_accepted_response",
        "test_processing::test_p2_08_09_staff_confirm_each_outcome_and_a_reply_never_satisfies_by_itself",
        "test_reminders::test_p2_08_two_questions_in_separate_messages_a_partial_then_full_answer_touches_only_the_first",
    ],
    "TEST-P2-09": [
        "test_processing::test_d3_d4_staff_decide_only_a_persons_trusted_reply_and_need_every_outcome",
        "test_processing::test_p2_08_09_staff_confirm_each_outcome_and_a_reply_never_satisfies_by_itself",
    ],
    "TEST-P2-10": [
        "test_processing::test_p2_10_02_a_single_autoresponder_is_classified_never_answered_and_neither_suppresses_nor_pauses",
    ],
    "TEST-P2-11": [
        "test_reminders::test_p2_11_a_confirmed_staff_message_is_sent_while_paused_and_nothing_automated_runs",
    ],
    "TEST-P2-12": [
        "test_inbound::test_4_1_a_regressed_cursor_becomes_a_recovery_and_skips_nothing",
        "test_inbound::test_p2_12_the_same_bytes_seen_again_and_our_own_filed_copy_have_no_new_effect",
        "test_outbound::test_p2_12_approving_a_question_twice_freezes_and_queues_one_message",
        "test_outbound::test_p2_12_two_concurrent_approvals_freeze_one_message",
    ],
    "TEST-P2-13": [
        "test_inbound::test_p2_13_the_same_message_id_with_different_bytes_is_kept_with_a_staff_item",
    ],
    "TEST-P2-14": [
        "test_inbound::test_p2_14_malformed_mime_is_recorded_and_the_cursor_passes_it",
    ],
    "TEST-P2-15": [
        "test_inbound::test_p2_15_an_oversize_message_is_recorded_from_its_headers_only",
        "test_inbound::test_p2_15_an_oversize_message_never_causes_a_full_body_fetch",
    ],
    "TEST-P2-16": [
        "test_inbound::test_p2_16_17_the_trust_table_decides_every_effect",
    ],
    "TEST-P2-17": [
        "test_inbound::test_p2_16_17_the_trust_table_decides_every_effect",
    ],
    "TEST-P2-18": [
        "test_inbound::test_p2_18_a_bounce_is_matched_only_through_its_embedded_message_id",
        "test_inbound::test_p2_18_a_reply_to_a_closed_application_is_never_applied_to_a_newer_one",
        "test_inbound::test_p2_18_unmatched_mail_and_a_reply_to_a_closed_application_go_to_staff",
    ],
    "TEST-P2-19": [
        "test_inbound::test_p2_19_a_collector_killed_mid_message_loses_nothing_and_duplicates_nothing",
    ],
    "TEST-P2-20": [
        "test_inbound::test_4_1_a_regressed_cursor_becomes_a_recovery_and_skips_nothing",
        "test_inbound::test_b5_an_unestablished_message_is_matched_by_metadata_after_a_resync",
        "test_inbound::test_p2_20_a_lost_or_regressed_cursor_recovers_without_skipping_or_duplicating",
    ],
    "TEST-P2-21": [
        "test_inbound::test_p2_21_a_lease_lost_between_messages_rolls_that_message_back_and_stops_the_pass",
    ],
    "TEST-P2-22": [
        "test_inbound::test_p2_22_one_claim_per_pass_one_successor_and_the_chain_survives_a_final_failure",
        "test_inbound::test_p2_23_an_authentication_failure_blocks_without_a_retry_chain_and_only_restart_resumes",
    ],
    "TEST-P2-23": [
        "test_inbound::test_p2_23_an_authentication_failure_blocks_without_a_retry_chain_and_only_restart_resumes",
        "test_inbound::test_p2_23_release_recovers_saved_network_outage_once",
        "test_inbound::test_p2_23_an_unreachable_server_backs_off_then_collects_the_backlog",
        "test_inbound::test_p2_23_collected_content_never_reaches_logs_items_events_or_actions",
    ],
    "TEST-P2-24": [
        "test_inbound::test_m6_a_collector_facing_an_untrusted_certificate_blocks_without_logging_in",
        "test_inbound::test_m6_imap_verifies_the_chain_and_hostname_and_has_no_plaintext_path",
        "test_inbound::test_m6_smtp_never_falls_back_to_plaintext_when_starttls_is_refused",
        "test_inbound::test_m6_smtp_starttls_verifies_the_chain_and_the_hostname",
    ],
    "TEST-P2-25": [
        "test_inbound::test_p2_25_a_catalyst_filed_copy_in_sent_is_never_evidence_even_if_mislabelled",
        "test_outbound::test_p2_03_25_admissible_evidence_resolves_the_message_and_the_attempt_stays_unknown",
        "test_outbound::test_p2_25_a_catalyst_filed_copy_is_never_evidence_whatever_its_label",
        "test_outbound::test_p2_25_inadmissible_evidence_is_ignored_and_the_outcome_stays_unknown",
    ],
    "TEST-P2-26": [
        "test_inbound::test_p2_26_an_accepted_send_files_one_copy_and_an_append_failure_never_sends_again",
        "test_inbound::test_file_copy_refuses_unaccepted_or_misbound_historical_work",
        "test_erasure_replay::test_restored_file_copy_work_cannot_recreate_erased_correspondence",
        "test_outbound::test_p2_26_a_permanent_rejection_is_never_resent_unchanged_only_revised",
        "test_outbound::test_p2_26_a_resend_after_a_held_channel_cancels_the_held_action_and_counts_blocks_per_series",
        "test_outbound::test_p2_26_a_resend_is_refused_for_a_withdrawn_question_and_a_note_with_a_link_changes_nothing",
        "test_outbound::test_p2_26_a_resend_that_ends_unknown_again_gets_its_own_reconciliation_checks",
        "test_outbound::test_p2_26_abandon_records_the_operator_decision_not_a_provider_verdict",
        "test_outbound::test_p2_26_staff_decide_an_unknown_send_and_no_decision_rewrites_the_attempt",
    ],
    "TEST-P2-27": [
        "test_outbound::test_p2_27_a_crash_after_acceptance_and_before_recording_is_reconciled_never_resent",
        "test_outbound::test_p2_27_a_real_worker_killed_after_acceptance_is_recovered_without_a_second_send",
        "test_outbound::test_p2_27_a_reclaim_during_the_exchange_discards_the_stale_result_and_sends_once",
    ],
    "TEST-P2-28": [
        "test_reminders::test_e2_an_incomplete_cursor_makes_the_watermark_stale",
        "test_reminders::test_p2_28_a_reminder_waits_for_a_complete_collection_after_its_due_time",
        "test_reminders::test_reminder_race_a_frozen_send_past_its_check_completes_once_and_later_reminders_respect_the_reply",
        "test_reminders::test_reminder_race_a_reply_committed_before_the_frozen_send_check_holds_the_mail",
        "test_reminders::test_reminder_race_the_reminder_check_commits_first_and_its_frozen_send_then_respects_the_reply",
        "test_reminders::test_reminder_race_the_reply_commits_before_the_reminder_check_so_no_reminder",
    ],
    "TEST-P2-29": [
        "test_reminders::test_e2_an_unapproved_reminder_template_waits_for_staff_and_the_chain_survives",
        "test_reminders::test_e2_reminders_due_together_never_leave_in_a_burst",
        "test_reminders::test_p2_29_cadence_maximum_and_escalation_after_the_last_reminder",
        "test_reminders::test_p2_29_quiet_hours_defer_to_their_end_and_the_minimum_gap_is_kept",
        "test_reminders::test_p2_29_quiet_hours_wrap_midnight",
        "test_reminders::test_p2_29_the_quiet_period_ends_on_the_handler_s_clock_not_on_an_earlier_reading",
    ],
    "TEST-P2-30": [
        "test_reminders::test_e2_a_frozen_reminder_send_follows_its_question",
        "test_reminders::test_p2_04_a_pending_reply_holds_the_reminder_and_staff_outcomes_release_or_cancel_it",
        "test_reminders::test_p2_30_the_projection_never_revives_finished_actions_or_creates_reminders",
        "test_reminders::test_p2_50_withdrawal_effects",
    ],
    "TEST-P2-31": [
        "test_reminders::test_p2_31_a_pause_during_a_running_reminder_and_resume_across_applications",
    ],
    "TEST-P2-32": [
        "test_processing::test_p2_32_staff_confirm_while_process_reply_holds_the_lock",
        "test_processing::test_p2_32_staff_confirmation_and_process_reply_race_and_exactly_one_decides",
    ],
    "TEST-P2-33": [
        "test_processing::test_p2_33_a_bounce_for_a_message_that_is_not_ours_is_unmatched_and_a_soft_bounce_is_recorded",
        "test_processing::test_p2_33_only_a_hard_bounce_for_our_message_and_the_verified_recipient_pauses",
    ],
    "TEST-P2-34": [
        "test_processing::test_p2_34_02_the_loop_threshold_pauses_automation_and_opens_a_staff_item",
        "test_processing::test_p2_34_loop_threshold_boundary_and_recount_after_staff_resolve",
    ],
    "TEST-P2-35": [
        "test_reminders::test_p2_35_a_late_reply_to_a_satisfied_question_changes_nothing",
        "test_reminders::test_p2_50_withdrawal_effects",
    ],
    "TEST-P2-36": [
        "test_question_dispatch::test_first_question_rechecks_its_obligation_before_dispatch",
        "test_outbound::test_p2_36_the_recipient_is_always_the_frozen_verified_address",
        "test_reminders::test_p2_54_36_a_staff_message_and_a_reply_to_address_change_no_identity_and_no_recipient",
    ],
    "TEST-P2-37": [
        "test_outbound::test_p2_37_only_owner_approved_versions_render_and_approved_text_is_fixed",
    ],
    "TEST-P2-38": [
        "test_outbound::test_p2_38_a_recipient_with_a_line_break_cannot_be_framed",
        "test_outbound::test_p2_38_no_input_can_add_a_header",
    ],
    "TEST-P2-39": [
        "test_inbound::test_p2_39_47_no_table_stores_original_message_bytes",
        "test_inbound::test_p2_39_inbound_records_cannot_be_rewritten_or_removed_by_the_application_role",
        "test_outbound::test_p2_39_the_application_role_cannot_rewrite_or_remove_outbound_records",
        "test_outbound::test_p2_39_the_application_role_updates_only_the_status_columns",
        "test_outbound::test_p2_39_the_p2_groups_hold_exactly_the_matrix_permissions",
    ],
    "TEST-P2-40": [
        "test_guards::test_each_listed_credential_name_is_refused_without_its_value",
        "test_guards::test_provider_variables_are_reported_by_name_not_value",
        "test_inbound::test_p2_40_the_imap_peer_is_checked_before_login",
        "test_network_guard::test_connection_to_an_external_address_is_blocked",
        "test_outbound::test_p2_40_a_non_loopback_mail_host_refuses_to_start",
        "test_outbound::test_p2_40_an_evidence_source_is_refused_outside_test",
        "test_outbound::test_p2_40_only_loopback_or_the_named_test_host_may_be_configured",
        "test_outbound::test_p2_40_the_connected_peer_is_checked_before_any_credential",
    ],
    "TEST-P2-41": [
        "test_inbound::test_p2_41_g1_reports_a_healthy_collector_and_a_broken_chain",
        "test_inbound::test_p2_41_g1_reports_a_stale_watermark",
        "test_outbound::test_p2_41_g3_clears_once_staff_have_decided",
        "test_outbound::test_p2_41_g3_reports_the_send_anomalies",
        "test_processing::test_g2_g6_every_reply_signal_reports_its_seeded_anomaly",
        "test_processing::test_g2_g6_reply_health",
        "test_reminders::test_g4_g5_g6_reminder_health_reports_each_seeded_anomaly",
        "test_reminders::test_g4_ignores_closed_applications_and_a_reminder_still_in_flight",
        "test_reminders::test_g7_mail_behaviour_health",
        "test_reminders::test_health_command_exit_codes",
    ],
    "TEST-P2-42": [
        "test_admission_proposals::test_single_mfa_confirmation_resumes_after_the_reviewer_signs_out",
        "test_admission_proposals::test_only_the_matching_protected_proposal_can_be_loaded",
        "test_staff_notice::test_internal_notice_deduplicates_accepted_and_uncertain_effects",
        "test_staff_notice::test_staff_notice_binds_live_open_item_and_current_reply",
        "test_staff_notice::test_internal_notice_route_requires_an_authentic_enabled_packet",
        "test_staff_screens::test_clarification_review_acknowledges_current_evidence_once_and_records_outcomes",
        "test_staff_screens::test_review_preserves_an_attributable_staff_association",
        "test_staff_screens::test_review_preserves_withdrawn_questions_and_the_remaining_obligation",
        "test_staff::test_every_registered_admin_is_read_only_and_the_registry_is_exactly_the_slice_views",
        "test_staff_screens::test_operator_journey_through_the_normal_screens",
        "test_staff_screens::test_p2_42_52_each_remaining_screen_action_needs_its_own_permission",
        "test_staff_screens::test_p2_42_a_malformed_target_is_refused_not_an_error",
        "test_staff_screens::test_p2_42_a_refused_preview_keeps_the_typed_text_escaped",
        "test_staff_screens::test_p2_42_a_role_reads_only_the_pages_its_work_needs",
        "test_staff_screens::test_p2_42_a_service_refusal_reaches_staff_as_a_code",
        "test_staff_screens::test_p2_42_actions_are_post_only_csrf_protected_and_one_object_each",
        "test_staff_screens::test_p2_42_applications_can_be_found_without_an_open_item",
        "test_staff_screens::test_p2_42_each_application_action_needs_its_permission",
        "test_staff_screens::test_p2_42_identity_resolution_needs_the_decision_maker_through_the_screen",
        "test_staff_screens::test_p2_42_pages_need_an_active_staff_account_with_a_correspondence_permission",
        "test_staff_screens::test_p2_42_pause_resume_withdraw_and_approve_through_the_screens",
        "test_staff_screens::test_p2_42_reply_confirmation_shows_the_derivative_escaped_and_checks_its_digest",
        "test_staff_screens::test_p2_42_staff_message_preview_and_confirmation_through_the_screens",
        "test_staff_screens::test_p2_42_template_approval_needs_the_owner_role",
        "test_staff_screens::test_p2_42_template_approval_through_the_screen_approves_exactly_what_was_shown",
        "test_staff_screens::test_p2_42_the_admin_stays_read_only_and_templates_never_mark_text_safe",
        "test_staff_screens::test_p2_42_the_item_page_shows_the_evidence_and_offers_only_lawful_decisions",
        "test_staff_screens::test_p2_42_the_queue_and_item_pages_escape_hostile_application_names",
        "test_staff_screens::test_the_dossier_links_to_the_correspondence_screen_only_for_a_user_who_could_open_it",
    ],
    "TEST-P2-43": [
        "test_processing::test_p2_43_a_persons_reply_holds_interpretation_for_p3_and_asks_staff",
        "test_processing::test_bbl1_resolving_the_last_review_duty_settles_the_reply_with_response_evidence",
        "test_processing::test_bbl1_an_answered_review_without_an_accepted_response_keeps_the_reply_waiting",
        "test_processing::test_bbl1_a_second_open_item_keeps_the_reply_waiting",
        "test_processing::test_bbl1_any_queued_running_or_held_action_for_the_reply_keeps_it_waiting",
        "test_processing::test_bbl1_an_accepted_bound_send_settles_the_reply_on_resolution",
        "test_processing::test_bbl1_a_pending_question_link_keeps_the_reply_waiting",
        "test_processing::test_bbl1_a_dry_run_settles_nothing_and_counts_the_same_as_apply",
        "test_processing::test_bbl1_the_repair_command_reports_replies_kept_for_lack_of_response_evidence",
        "test_processing::test_bbl1_a_restore_replay_resolves_through_resolve_item_and_settles_by_the_same_rule",
        "test_processing::test_p2_43_correspondence_imports_no_model_client",
        "test_processing::test_p2_43_no_network_outside_the_transports_and_no_interpret_handler",
        "test_processing::test_p3_eligibility_refuses_degraded_or_untrusted_text",
        "test_processing::test_p3_interface_validation_rules",
        "test_processing::test_p3_validation_is_total_and_refuses_straddling_long_or_stale_spans",
    ],
    "TEST-P2-44": [
        "test_inbound::test_p2_44_derivation_golden_case_for_the_current_derivation_version",
        "test_processing::test_p2_44_quote_stripping_golden_cases",
        "test_processing::test_p2_44_quote_stripping_keeps_from_lines_and_catches_wrapped_attributions",
    ],
    "TEST-P2-45": [
        "test_outbound::test_p2_40_the_connected_peer_is_checked_before_any_credential",
        "test_reminders::test_p2_45_a_confirmed_staff_message_to_a_non_test_host_is_refused_before_any_connection",
        "test_reminders::test_p2_45_a_staff_message_cannot_reach_a_non_test_host",
        "test_reminders::test_p2_45_confirmation_refuses_any_change_since_the_preview",
        "test_reminders::test_p2_45_content_checks_refuse_links_credentials_and_controls",
    ],
    "TEST-P2-46": [
        "test_inbound::test_p2_07_46_a_uidvalidity_change_resyncs_with_no_new_effect_even_mid_batch",
        "test_inbound::test_p2_46_a_crash_during_resync_recovers_with_no_new_effect",
    ],
    "TEST-P2-47": [
        "test_inbound::test_p2_39_47_no_table_stores_original_message_bytes",
        "test_inbound::test_p2_47_a_redaction_version_bump_rederives_from_the_mailbox_and_keeps_no_old_text",
        "test_inbound::test_p2_47_a_wrapped_link_is_redacted_without_swallowing_the_following_words",
        "test_inbound::test_p2_47_confirmation_links_are_redacted_in_every_encoding_and_the_text_is_a_labelled_derivative",
        "test_inbound::test_p2_47_rederivation_without_the_source_rederives_the_stored_derivative",
    ],
    "TEST-P2-48": [
        "test_outbound::test_p2_48_a_failure_known_before_the_marker_write_is_retried_within_its_bound",
        "test_outbound::test_p2_48_a_real_disconnect_after_354_is_never_accepted_or_retried_blindly",
        "test_outbound::test_p2_48_a_refused_connection_is_a_channel_fault",
        "test_outbound::test_p2_48_a_write_failure_once_the_marker_write_started_is_unknown_and_never_resent",
        "test_outbound::test_p2_48_an_authentication_refusal_is_a_channel_fault",
        "test_outbound::test_p2_48_each_protocol_phase_maps_to_its_outcome_class",
        "test_outbound::test_p2_48_events_logs_errors_and_items_carry_no_address_subject_body_or_credential",
        "test_outbound::test_p2_48_starttls_is_required_unless_the_host_is_loopback_with_tls_off",
        "test_outbound::test_p2_a7_an_uncertain_send_without_an_unknown_attempt_reaches_staff",
        "test_outbound::test_p2_a7_evidence_after_the_poison_rule_resolves_its_item",
        "test_outbound::test_p2_a7_the_poison_rule_ends_a_send_unknown_with_a_staff_item",
    ],
    "TEST-P2-49": [
        "test_outbound::test_p2_26_a_permanent_rejection_is_never_resent_unchanged_only_revised",
        "test_outbound::test_p2_49_a_restarted_worker_sends_exactly_the_frozen_message",
    ],
    "TEST-P2-50": [
        "test_reminders::test_p2_50_a_satisfied_question_is_not_withdrawn",
        "test_reminders::test_p2_50_withdrawal_cancels_held_reminders_and_the_escalation",
        "test_reminders::test_p2_50_withdrawal_effects",
    ],
    "TEST-P2-51": [
        "test_inbound::test_p2_20_a_lost_or_regressed_cursor_recovers_without_skipping_or_duplicating",
        "test_inbound::test_p2_51_bootstrap_records_its_start_mode_and_refuses_a_collected_mailbox",
    ],
    "TEST-P2-52": [
        "test_outbound::test_p2_39_the_p2_groups_hold_exactly_the_matrix_permissions",
        "test_outbound::test_p2_52_each_2b1_service_needs_its_role",
        "test_processing::test_d3_d4_staff_decide_only_a_persons_trusted_reply_and_need_every_outcome",
        "test_processing::test_f_identity_resolutions_are_refused_to_operators",
        "test_processing::test_f_reply_and_send_items_are_not_resolvable_through_resolve_exception",
        "test_processing::test_p2_52_each_2b3_service_needs_its_role",
        "test_reminders::test_p2_52_each_2b4_service_needs_its_permission_and_a_superuser_is_refused",
        "test_staff_screens::test_p2_42_52_each_remaining_screen_action_needs_its_own_permission",
        "test_staff_screens::test_p2_52_operator_actions_need_the_matching_permission_through_the_screens",
        "test_staff_screens::test_p2_52_restart_needs_the_decision_maker_through_the_screen",
    ],
    "TEST-P2-53": [
        "test_processing::test_p2_06_53_an_unmatched_message_is_resolved_without_ssh_and_leaves_a_record_without_an_application",
    ],
    "TEST-P2-54": [
        "test_processing::test_c4_association_refuses_a_closed_target_or_an_automatic_message",
        "test_processing::test_c4_staff_association_records_prior_values_and_an_event",
        "test_processing::test_p2_54_associating_an_unverified_reply_needs_the_decision_maker_and_changes_no_identity",
        "test_reminders::test_p2_54_36_a_staff_message_and_a_reply_to_address_change_no_identity_and_no_recipient",
    ],
}


# P3 acceptance plan (018 section 9; GATE-P3, task 3C): each case names the tests that prove it, by the case
# numbers in their names plus the review tests that prove the same case. Reported and gated like S1 and P2.
# GATE-P3 proves software, permissions, provenance and workflow; it is not a validation of selection quality
# (011 section 11, 018 section 15).
P3_CASES = {
    "TEST-P3-01": [
        "test_assessment::test_p3_01_a_valid_output_is_stored_with_provenance_and_the_stage_moves_for_staff",
        "test_assessment_narratives::test_p3_long_narratives_keep_provenance_checks_without_wasting_a_repair",
        "test_assessment_narratives::test_long_hyphenated_narratives_are_screened_without_suffix_rescanning",
    ],
    "TEST-P3-02": [
        "test_assessment::test_p3_02_25_malformed_output_gets_one_repair_then_staff_and_never_a_third_request",
        "test_assessment::test_p3_02_27_provider_errors_are_bounded_then_staff_with_no_stage_change",
        "test_assessment::test_p3_02_no_model_outside_the_test_mode_refuses_before_any_reservation",
    ],
    "TEST-P3-03": [
        "test_assessment::test_p3_03_24_injected_text_stays_data_and_an_obeying_model_changes_nothing",
    ],
    "TEST-P3-04": [
        "test_owner_execution::test_worker_executes_the_authenticated_instruction_once",
        "test_owner_execution::test_worker_holds_a_changed_or_unauthorized_instruction",
        "test_decision::test_p3_04_no_decision_authority_refuses_everyone_including_superusers",
    ],
    "TEST-P3-05": [
        "test_evidence::test_p3_05_15_unsafe_urls_are_refused",
        "test_evidence::test_p3_05_a_host_outside_the_settings_allow_list_is_refused_and_nothing_is_stored",
        "test_evidence::test_p3_05_fetch_itself_refuses_a_host_off_the_settings_list_and_fixtures_outside_test",
        "test_evidence::test_p3_05_the_path_prefix_is_a_path_segment_prefix",
    ],
    "TEST-P3-06": [
        "test_evidence::test_p3_06_18_a_transient_failure_retries_then_is_unavailable_never_a_negative_finding",
    ],
    "TEST-P3-07": [
        "test_clarification::test_p3_07_42_a_confirmed_answer_starts_one_reassessment_on_a_new_snapshot_with_the_answer",
    ],
    "TEST-P3-08": [
        "test_assessment::test_p3_08_a_newer_unadopted_version_never_enters_the_snapshot",
        "test_assessment::test_p3_08_21_the_snapshot_names_the_adopted_version_and_only_its_own_captures",
    ],
    "TEST-P3-09": [
        "test_evidence::test_p3_09_activation_releases_only_eligible_held_rows_with_events",
    ],
    "TEST-P3-10": [
        "test_evidence::test_p3_10_slots_per_claim_and_source_and_a_changed_adoption_is_refused",
    ],
    "TEST-P3-11": [
        "test_evidence::test_p3_11_address_classification",
    ],
    "TEST-P3-12": [
        "test_evidence::test_p3_12_mixed_dns_answers_refuse_and_a_peer_mismatch_sends_nothing",
    ],
    "TEST-P3-13": [
        "test_evidence::test_p3_13_redirect_hosts_are_bounded_by_the_settings_list",
        "test_evidence::test_p3_13_redirects_are_revalidated",
    ],
    "TEST-P3-14": [
        "test_evidence::test_p3_14_the_byte_cap_truncates_and_the_deadline_stops_a_slow_drip",
        "test_evidence::test_p3_14_the_deadline_bounds_a_server_that_drips_its_headers",
        "test_evidence::test_p3_14_the_deadline_bounds_a_server_that_never_finishes_the_tls_handshake",
    ],
    "TEST-P3-15": [
        "test_evidence::test_p3_05_15_unsafe_urls_are_refused",
        "test_evidence::test_p3_15_a_malformed_applicant_url_is_refused_and_never_leaves_the_application_stuck",
        "test_evidence::test_p3_15_a_malformed_url_claim_ends_refused_and_collection_completes",
        "test_evidence::test_p3_15_content_type_and_encoding_are_refused_and_refusals_are_not_retried",
    ],
    "TEST-P3-16": [
        "test_evidence::test_p3_16_requests_carry_no_cookie_or_credential_and_logs_hold_no_path",
    ],
    "TEST-P3-17": [
        "test_evidence::test_p3_17_captures_are_immutable_and_hold_no_raw_bytes",
    ],
    "TEST-P3-18": [
        "test_evidence::test_p3_06_18_a_transient_failure_retries_then_is_unavailable_never_a_negative_finding",
        "test_evidence::test_p3_18_private_and_missing_pages_are_never_negative_findings",
    ],
    "TEST-P3-19": [
        "test_evidence::test_p3_19_completion_happens_once_when_the_last_fetches_finish",
        "test_evidence::test_p3_19_two_last_fetches_racing_complete_collection_exactly_once",
    ],
    "TEST-P3-20": [
        "test_evidence::test_p3_20_a_required_unavailable_item_holds_for_staff_until_they_proceed_or_refetch",
        "test_evidence::test_p3_20_proceed_without_moves_on_and_resolves_the_item",
    ],
    "TEST-P3-21": [
        "test_assessment::test_p3_08_21_the_snapshot_names_the_adopted_version_and_only_its_own_captures",
    ],
    "TEST-P3-22": [
        "test_assessment::test_p3_22_a_fabricated_alias_is_repaired_once",
        "test_assessment::test_p3_22_quotes_must_carry_substance_and_never_only_placeholders",
    ],
    "TEST-P3-23": [
        "test_assessment::test_p3_23_admit_against_an_unsupported_required_criterion_is_flagged_not_changed",
    ],
    "TEST-P3-24": [
        "test_assessment::test_p3_03_24_injected_text_stays_data_and_an_obeying_model_changes_nothing",
    ],
    "TEST-P3-25": [
        "test_assessment::test_p3_02_25_malformed_output_gets_one_repair_then_staff_and_never_a_third_request",
    ],
    "TEST-P3-26": [
        "test_assessment::test_p3_26_a_race_for_the_last_unit_is_serialized_by_the_advisory_lock",
        "test_assessment::test_p3_26_global_concurrency_waits_without_spending_an_attempt",
        "test_assessment::test_p3_26_the_daily_budget_defaults_to_zero_and_stops_before_any_call",
        "test_assessment::test_p3_26_the_per_snapshot_budget_counts_every_recorded_invocation",
        "test_assessment::test_p3_26_unknown_usage_counts_at_its_full_reservation_against_the_application",
    ],
    "TEST-P3-27": [
        "test_assessment::test_p3_02_27_provider_errors_are_bounded_then_staff_with_no_stage_change",
    ],
    "TEST-P3-28": [
        "test_assessment::test_p3_28_input_changed_between_freeze_and_call_refuses_without_a_call",
    ],
    "TEST-P3-29": [
        "test_assessment::test_p3_29_57_names_contacts_links_and_identifiers_never_leave",
        "test_assessment::test_p3_29_a_claim_cannot_forge_prompt_structure",
    ],
    "TEST-P3-30": [
        "test_assessment::test_p3_30_live_models_are_refused_everywhere_and_requests_are_disabled",
    ],
    "TEST-P3-31": [
        "test_assessment::test_p3_31_56_a_crash_after_the_call_is_counted_and_yields_at_most_one_result",
        "test_assessment::test_p3_31_a_redelivered_finished_run_is_never_called_again",
        "test_assessment::test_p3_31_the_invocation_is_committed_before_the_model_is_called",
    ],
    "TEST-P3-32": [
        "test_assessment::test_p3_32_a_reasoning_part_is_never_persisted",
    ],
    "TEST-P3-33": [
        "test_assessment::test_p3_33_a_tampered_prompt_pack_is_refused_at_enqueue",
        "test_assessment::test_p3_33_finished_runs_cannot_be_rewritten_by_any_role",
    ],
    "TEST-P3-34": [
        "test_clarification::test_p3_34_a_harmful_or_linked_proposal_never_becomes_a_question",
        "test_clarification::test_p3_34_a_model_proposal_is_stored_proposed_with_its_gap_and_is_unsendable_until_approved",
        "test_clarification::test_p3_34_a_proposal_must_name_its_evidence_gap",
    ],
    "TEST-P3-35": [
        "test_clarification::test_p3_35_duplicates_are_dropped_and_a_round_holds_at_most_three",
    ],
    "TEST-P3-36": [
        "test_clarification::test_p3_36_authoring_needs_its_permission_a_known_criterion_and_a_gap",
        "test_clarification::test_p3_36_staff_author_a_question_through_the_screen_and_it_is_sent_through_p2",
    ],
    "TEST-P3-37": [
        "test_clarification::test_p3_37_39_one_reply_is_interpreted_once_as_advice_and_staff_still_confirm",
        "test_clarification::test_review_one_call_covers_every_pending_question_of_a_reply",
    ],
    "TEST-P3-38": [
        "test_clarification::test_p3_38_ineligible_replies_make_no_call",
        "test_clarification::test_p3_38_the_default_model_setting_refuses_before_any_record_of_a_call",
        "test_clarification::test_recheck_a_closed_application_is_never_interpreted",
        "test_clarification::test_review_a_paused_or_deactivated_interpretation_records_nothing",
    ],
    "TEST-P3-39": [
        "test_clarification::test_p3_37_39_one_reply_is_interpreted_once_as_advice_and_staff_still_confirm",
        "test_clarification::test_p3_39_a_quote_that_is_not_in_the_reply_gets_one_repair_then_no_proposal",
        "test_clarification::test_recheck_our_question_re_cased_and_numbered_is_still_ours",
        "test_clarification::test_review_our_own_words_repeated_unquoted_are_never_the_applicants_answer",
    ],
    "TEST-P3-40": [
        "test_clarification::test_p3_40_evidence_required_but_absent_is_reported",
        "test_clarification::test_review_the_evidence_flag_counts_only_the_applicants_own_links",
    ],
    "TEST-P3-41": [
        "test_clarification::test_p3_41_55_a_staff_decision_before_the_call_stops_the_disclosure",
        "test_clarification::test_p3_41_a_rederived_reply_ends_text_changed",
        "test_clarification::test_p3_41_a_staff_decision_during_the_call_supersedes_the_result",
        "test_clarification::test_recheck_a_question_withdrawn_during_the_call_supersedes_the_result",
        "test_clarification::test_recheck_the_reply_screen_ignores_advice_on_an_older_derivative",
    ],
    "TEST-P3-42": [
        "test_clarification::test_p3_07_42_a_confirmed_answer_starts_one_reassessment_on_a_new_snapshot_with_the_answer",
        "test_clarification::test_p3_42_rounds_are_bounded_and_the_last_round_returns_to_staff",
        "test_clarification::test_p3_42_withdrawing_the_last_open_question_ends_the_round",
        "test_clarification::test_review_the_last_round_proposes_nothing_at_default_settings",
    ],
    "TEST-P3-43": [
        "test_decision::test_p3_43_51_a_newly_confirmed_answer_makes_the_run_stale",
    ],
    "TEST-P3-44": [
        "test_decision::test_p3_44_a_decision_is_one_transaction_with_its_follow_on",
        "test_decision::test_review_a_decision_withdraws_unsent_questions_and_none_can_be_sent_afterwards",
        "test_decision::test_review_a_failure_creating_the_follow_on_rolls_everything_back",
    ],
    "TEST-P3-45": [
        "test_decision::test_p3_45_two_concurrent_decisions_one_wins",
    ],
    "TEST-P3-46": [
        "test_decision::test_p3_46_decisions_are_append_only_for_every_role",
        "test_decision::test_review_a_supplied_transaction_marker_is_overwritten_and_truncate_is_refused",
    ],
    "TEST-P3-47": [
        "test_decision::test_p3_47_an_identity_item_blocks_and_admit_is_refused_while_paused",
        "test_decision::test_recheck_an_open_sent_question_blocks_the_decision",
    ],
    "TEST-P3-48": [
        "test_decision::test_p3_48_the_screen_records_a_decision_through_one_post",
        "test_decision::test_p3_48_the_screen_shows_everything_escaped_and_only_permitted_outcomes",
        "test_decision::test_review_hostile_claim_text_is_escaped_and_nothing_is_preselected",
    ],
    "TEST-P3-49": [
        "test_decision::test_p3_49_a_repeat_after_decline_creates_nothing_new_and_asks_staff",
    ],
    "TEST-P3-50": [
        "test_clarification::test_review_layering_holds_and_no_assessment_code_confirms_an_outcome",
        "test_assessment::test_p3_50_no_provider_client_and_no_output_field_in_control_flow",
        "test_assessment::test_p3_50_the_recommendation_never_chooses_the_next_step",
    ],
    "TEST-P3-51": [
        "test_decision::test_p3_51_a_completed_re_fetch_after_the_screen_was_shown_is_refused",
        "test_decision::test_p3_43_51_a_newly_confirmed_answer_makes_the_run_stale",
        "test_decision::test_p3_51_a_changed_question_set_or_a_re_fetch_is_refused",
        "test_decision::test_review_exact_refusals_for_pending_evidence_a_run_in_flight_and_a_decided_stage",
    ],
    "TEST-P3-52": [
        "test_decision::test_p3_52_no_role_can_move_into_a_decided_stage_without_a_decision_row",
        "test_decision::test_review_the_backstop_needs_a_matching_decision_from_this_very_transaction",
        "test_decision::test_review_the_backstop_refuses_another_applications_decision_and_a_decided_insert",
    ],
    "TEST-P3-53": [
        "test_decision::test_p3_53_after_pol05_a_superuser_or_ungranted_staff_is_refused_and_the_setting_takes_one_rule",
        "test_decision::test_review_a_group_grant_never_confers_the_decision",
    ],
    "TEST-P3-54": [
        "test_evidence::test_p3_54_classify_has_no_environment_branch_and_fixtures_need_the_test_environment",
    ],
    "TEST-P3-55": [
        "test_clarification::test_p3_41_55_a_staff_decision_before_the_call_stops_the_disclosure",
    ],
    "TEST-P3-56": [
        "test_assessment::test_p3_31_56_a_crash_after_the_call_is_counted_and_yields_at_most_one_result",
        "test_assessment::test_p3_56_a_pause_before_the_invocation_refunds_and_records_nothing",
        "test_assessment::test_p3_56_the_poison_path_abandons_the_run_and_opens_a_staff_item",
        "test_clarification::test_review_an_interrupted_attempt_stays_counted_and_exhaustion_abandons_it",
    ],
    "TEST-P3-57": [
        "test_assessment::test_p3_29_57_names_contacts_links_and_identifiers_never_leave",
        "test_assessment::test_p3_57_names_applicant_needs_a_full_name_in_the_sent_text",
        "test_assessment::test_p3_57_names_are_scrubbed_on_word_boundaries",
        "test_assessment::test_p3_57_scrubbing_a_hostile_page_is_linear",
        "test_assessment::test_p3_57_zero_width_and_full_width_names_are_still_scrubbed",
        "test_clarification::test_review_a_confirmed_answer_leaves_as_one_scrubbed_block_without_our_words",
        "test_clarification::test_review_canaries_never_leave_through_a_reply_or_its_question",
    ],
}

# D-35 (019, 018 sections 15 to 17): the selection-quality rules P3 implements. Not numbered cases; reported and
# gated with GATE-P3 like the S1 supporting evidence.
P3_SUPPORTING = {
    "D-35 question rules (gap, alternative route, screen)": [
        "test_clarification::test_p3_34_a_proposal_must_name_its_evidence_gap",
        "test_clarification::test_review_the_alternative_route_reaches_the_applicant",
        "test_clarification::test_create_question_refuses_unsafe_gaps_and_routes",
    ],
    "D-35 decision rationale and policy reference": [
        "test_decision::test_p3_44_a_decision_is_one_transaction_with_its_follow_on",
        "test_decision::test_review_the_selection_policy_setting_is_validated",
        "test_decision::test_d35_every_criterion_needs_capability_strength_and_a_note",
        "test_decision::test_review_no_evidence_means_capability_unknown",
    ],
    "D-35 human-only assessment": [
        "test_decision::test_d35_a_human_only_assessment_is_allowed_only_when_model_advice_is_unavailable",
        "test_decision::test_d35_human_only_is_never_a_shortcut_past_a_working_assessment",
        "test_decision::test_review_human_only_is_reachable_when_staff_get_the_case_back_without_a_reassessment",
        "test_decision::test_recheck_human_only_after_the_run_cap_in_assessing",
    ],
}


# P4 acceptance plan (021 section 12; GATE-P4, task 4C): each case names the tests that prove it, by the case
# numbers in their names plus the review tests that prove the same case. Reported and gated like S1, P2 and P3.
# GATE-P4 proves the synthetic agreement workflow against the Documenso fake; it is not a live-provider proof and
# does not approve real templates, real signing or custody of real documents (021 sections 15 to 18).
P4_CASES = {
    "TEST-P4-01": [
        "test_agreement_completion::test_p4_01_06_the_user_agreement_waits_for_the_ndas_gate",
        "test_p4_journey::test_p4_journey_the_default_gate_journey_over_http",
    ],
    "TEST-P4-02": [
        "test_agreement_completion::test_p4_13_02_a_webhook_never_verifies_and_duplicates_and_late_events_are_harmless",
        "test_agreement_completion::test_p4_31_a_stale_verification_or_changed_recipients_never_advance",
        "test_p4_journey::test_p4_removed_gate_a_status_write_without_a_fresh_read_is_refused",
    ],
    "TEST-P4-03": [
        "test_agreements::test_p4_03_a_duplicate_create_is_never_sent_one_envelope_per_instance",
        "test_agreements::test_p4_03_12_a_crash_after_the_exchange_reconciles_and_never_sends_again",
    ],
    "TEST-P4-04": [
        "test_agreement_custody::test_p4_04_19_the_default_gate_journey_ends_in_exactly_one_held_hand_off",
        "test_agreement_custody::test_p4_04_storage_refuses_an_unsafe_directory_and_a_repository_location",
        "test_agreement_custody::test_review_downloads_run_outside_any_transaction_and_reads_open_the_file_once",
        "test_agreement_custody::test_p4_27_corruption_or_an_unsafe_file_refuses_and_opens_a_staff_item",
    ],
    "TEST-P4-05": [
        "test_agreement_custody::test_p4_05_the_user_agreement_waits_for_confirmed_required_details",
        "test_agreement_custody::test_review_an_nda_that_needs_details_starts_once_they_are_confirmed",
        "test_p4_journey::test_p4_details_are_visible_only_to_those_who_confirm_them",
    ],
    "TEST-P4-06": [
        "test_agreement_completion::test_p4_01_06_the_user_agreement_waits_for_the_ndas_gate",
        "test_agreement_completion::test_p4_06_an_advance_that_cannot_issue_opens_a_staff_item",
        "test_agreement_recovery::test_d43_the_d15_backstop_ignores_a_replaced_nda",
        "test_p4_journey::test_p4_journey_the_default_gate_journey_over_http",
    ],
    "TEST-P4-07": [
        "test_agreement_custody::test_p4_07_a_custody_outage_leaves_signing_verified_and_blocks_only_progression",
        "test_agreement_custody::test_p4_07_a_non_pdf_is_never_stored",
        "test_agreement_custody::test_p4_07_an_interruption_between_the_file_and_the_record_leaves_one_authoritative_copy",
        "test_agreement_custody::test_review_a_stored_copy_is_never_replaced_by_a_retry_and_a_collision_goes_to_staff",
        "test_agreement_custody::test_review_a_changed_envelope_during_custody_fails_custody_and_stores_nothing",
        "test_p4_journey::test_p4_removed_gate_the_hand_off_refuses_without_custody",
    ],
    "TEST-P4-08": [
        "test_agreement_completion::test_p4_08_webhook_authentication_and_uniform_answers",
        "test_agreement_completion::test_p4_08_the_route_is_mounted_only_in_test_and_development",
        "test_agreement_completion::test_p4_08_every_secret_is_compared_and_csrf_does_not_block_the_provider",
    ],
    "TEST-P4-09": [
        "test_agreements::test_p4_09_activation_releases_only_eligible_held_issue_nda",
        "test_agreements::test_p4_09_the_command_needs_a_real_approval_reference",
        "test_agreements::test_p4_09_a_refusal_returns_issue_nda_to_held_without_using_up_its_attempts",
        "test_p4_journey::test_p4_09_activation_refuses_a_non_admitted_application_and_never_releases_other_held_kinds",
    ],
    "TEST-P4-10": [
        "test_agreements::test_p4_10_the_instance_and_its_key_are_committed_before_any_provider_call"
    ],
    "TEST-P4-11": [
        "test_agreements::test_p4_11_an_unknown_create_reconciles_on_admissible_evidence",
        "test_agreements::test_p4_11_with_no_evidence_a_decision_maker_decides_and_p4_30_a_late_orphan_is_cancelled",
        "test_agreements::test_p4_11_abandon_cancels_the_instance_and_keeps_watching_the_key",
        "test_agreements::test_p4_11_duplicate_envelopes_for_one_key_go_to_staff_and_block_a_new_create",
        "test_agreements::test_p4_11_only_our_key_template_document_and_recipients_are_evidence",
        "test_agreements::test_p4_11_a_defect_during_the_exchange_is_an_unknown_outcome",
        "test_agreements::test_p4_11_a_reconciliation_that_cannot_finish_opens_a_staff_item",
    ],
    "TEST-P4-12": [
        "test_agreement_recovery::test_distribution_reconciliation_settles_only_its_origin_and_preserves_the_stop",
        "test_agreement_parity::test_distribution_rechecks_membership_after_the_provider_draft_read",
        "test_agreements::test_p4_12_distribute_rereads_first_and_never_distributes_twice",
        "test_agreements::test_p4_12_an_unknown_distribute_reconciles_without_a_second_send",
        "test_agreements::test_p4_12_a_distribute_still_unknown_after_the_settle_window_goes_to_a_decision_maker",
        "test_agreements::test_p4_12_a_pending_distribute_is_reconciled_before_a_later_refusal",
        "test_agreement_completion::test_p4_12_an_unknown_distribute_can_be_decided_and_redistributed",
    ],
    "TEST-P4-13": [
        "test_agreement_completion::test_p4_13_02_a_webhook_never_verifies_and_duplicates_and_late_events_are_harmless",
        "test_agreement_completion::test_p4_13_a_webhook_brings_the_read_forward_without_waiting_for_the_sweep",
        "test_agreement_completion::test_p4_13_a_completed_hint_never_moves_a_declined_or_unissued_instance",
        "test_agreement_recovery::test_hdg6_a_false_completion_hint_is_reset_by_the_read",
        "test_agreement_recovery::test_hdg6_a_hint_never_moves_an_instance_that_was_not_issued",
    ],
    "TEST-P4-14": [
        "test_agreement_completion::test_p4_14_a_lost_webhook_is_caught_by_the_sweep",
        "test_agreement_recovery::test_hdg6_a_lost_webhook_cannot_hide_a_late_completion_of_a_closed_instance",
    ],
    "TEST-P4-15": [
        "test_agreement_completion::test_p4_15_partial_rejection_expiry_and_cancellation",
        "test_agreement_completion::test_p4_15_a_declined_agreement_is_reissued_only_by_a_decision_maker",
    ],
    "TEST-P4-16": [
        "test_agreement_completion::test_p4_16_a_read_showing_another_envelope_key_or_template_never_verifies"
    ],
    "TEST-P4-17": [
        "test_agreement_custody::test_p4_17_27_retrieval_is_audited_before_any_byte_and_served_as_an_attachment",
        "test_agreement_custody::test_review_outsiders_get_the_same_404_and_add_no_audit_rows",
    ],
    "TEST-P4-18": [
        "test_agreements::test_p4_18_a_429_is_honoured_and_a_down_provider_goes_to_staff",
        "test_agreements::test_p4_18_a_definite_rejection_goes_to_staff_without_a_retry",
        "test_agreements::test_p4_18_distribute_honours_a_429_and_reconciles_a_5xx",
        "test_agreement_completion::test_p4_18_reads_honour_a_429_and_a_down_provider_goes_to_staff",
        "test_agreement_completion::test_p4_18_the_sweep_survives_a_provider_outage",
    ],
    "TEST-P4-19": [
        "test_agreement_custody::test_p4_04_19_the_default_gate_journey_ends_in_exactly_one_held_hand_off",
        "test_p4_journey::test_p4_journey_the_default_gate_journey_over_http",
    ],
    "TEST-P4-20": [
        "test_agreements::test_p4_20_a_real_documenso_host_and_credentials_are_refused_outside_an_authorized_environment",
        "test_agreements::test_p4_20_the_agreement_guard_requires_a_test_host",
        "test_agreements::test_p4_20_all_problems_reports_agreement_settings_from_the_environment",
        "test_agreement_completion::test_p4_20_webhook_secrets_are_test_only_and_at_most_two",
    ],
    "TEST-P4-21": [
        "test_agreement_custody::test_p4_21_the_screen_shows_three_statuses_and_enforces_permissions",
        "test_agreement_custody::test_p4_21_actions_need_csrf_their_permission_and_keep_what_was_typed",
        "test_agreement_custody::test_p4_21_a_refused_integrity_disposition_keeps_the_typed_reason",
        "test_agreement_custody::test_review_malformed_identifiers_are_refused_not_a_server_error",
        "test_agreement_custody::test_review_no_consequential_choice_is_preselected_for_a_decision_maker",
        "test_p4_journey::test_p4_21_hostile_details_and_typed_reasons_are_escaped_on_the_screen_and_its_refusals",
    ],
    "TEST-P4-22": [
        "test_agreements::test_p4_22_a_pause_stops_create_and_distribute",
        "test_agreements::test_p4_22_a_pause_after_create_holds_the_distribute",
        "test_agreements::test_p4_22_reconciliation_runs_while_automation_is_paused",
        "test_agreement_completion::test_p4_22_reads_run_while_paused_but_the_sequence_waits_and_resume_does_not_burst",
    ],
    "TEST-P4-23": [
        "test_agreement_completion::test_p4_23_24_a_webhook_flood_makes_one_read_and_keeps_no_body_or_token",
        "test_agreement_completion::test_p4_23_hints_for_an_old_key_are_rate_limited",
        "test_agreement_recovery::test_hdg6_a_deeply_nested_webhook_body_gets_the_uniform_answer",
    ],
    "TEST-P4-24": [
        "test_agreements::test_p4_24_signing_tokens_and_links_are_never_stored_or_logged",
        "test_agreement_completion::test_p4_23_24_a_webhook_flood_makes_one_read_and_keeps_no_body_or_token",
        "test_p4_journey::test_p4_journey_the_default_gate_journey_over_http",
    ],
    "TEST-P4-25": [
        "test_agreements::test_p4_25_distribute_refuses_when_a_p2_send_check_fails",
        "test_agreements::test_p4_25_create_refuses_when_the_recipient_is_no_longer_the_verified_address",
        "test_agreements::test_p4_25_distribute_refuses_when_the_provider_recipients_differ",
        "test_agreements::test_p4_22_a_pause_after_create_holds_the_distribute",
    ],
    "TEST-P4-26": [
        "test_agreements::test_p4_26_protections_hold_for_every_role",
        "test_agreement_recovery::test_d42_d43_the_new_columns_are_set_once_for_every_role",
    ],
    "TEST-P4-27": [
        "test_agreement_custody::test_p4_17_27_retrieval_is_audited_before_any_byte_and_served_as_an_attachment",
        "test_agreement_custody::test_p4_27_denied_and_missing_look_the_same_and_are_both_recorded",
        "test_agreement_custody::test_p4_27_an_audit_failure_releases_nothing",
        "test_agreement_custody::test_p4_27_corruption_or_an_unsafe_file_refuses_and_opens_a_staff_item",
        "test_agreement_custody::test_review_unavailable_storage_refuses_without_blaming_the_document",
        "test_agreement_custody::test_review_retrieval_refuses_inside_a_transaction",
    ],
    "TEST-P4-28": [
        "test_agreements::test_p4_28_the_client_refuses_redirects_oversize_bad_tls_and_non_pdf",
        "test_agreements::test_p4_28_the_client_bounds_time_encoding_truncation_and_its_own_configuration",
    ],
    "TEST-P4-29": [
        "test_agreement_recovery::test_cancellation_requires_matching_provider_identity_and_pending_status",
        "test_agreement_recovery::test_cancellation_rechecks_ownership_after_provider_read",
        "test_agreement_recovery::test_cancel_acceptance_needs_matched_terminal_readback",
        "test_agreement_completion::test_p4_29_cancel_is_reconciled_at_the_provider_and_a_later_completion_goes_to_staff",
        "test_agreement_completion::test_p4_29_a_valid_completion_on_a_closed_instance_is_never_verified",
    ],
    "TEST-P4-30": [
        "test_agreement_recovery::test_historical_tombstone_on_another_case_preserves_the_native_orphan_stop",
        "test_agreement_recovery::test_orphan_cancel_preserves_historical_instrument_ownership",
        "test_agreement_recovery::test_cancellation_requires_matching_provider_identity_and_pending_status",
        "test_agreement_recovery::test_cancellation_rechecks_ownership_after_provider_read",
        "test_agreement_recovery::test_cancel_acceptance_needs_matched_terminal_readback",
        "test_agreements::test_p4_11_with_no_evidence_a_decision_maker_decides_and_p4_30_a_late_orphan_is_cancelled",
        "test_agreements::test_p4_30_a_late_draft_orphan_is_recorded_left_and_kept_open_for_staff",
        "test_agreements::test_p4_30_an_orphan_cancel_without_a_provider_goes_to_staff",
    ],
    "TEST-P4-31": [
        "test_agreement_completion::test_p4_31_a_stale_verification_or_changed_recipients_never_advance",
        "test_agreement_completion::test_p4_31_completion_with_changed_recipients_is_never_verified",
    ],
    "TEST-P4-32": [
        "test_agreement_completion::test_p4_32_withdrawal_during_agreements_cancels_every_live_envelope_and_issues_nothing_more",
        "test_agreement_completion::test_p4_32_stopping_before_the_envelope_exists_watches_an_unknown_create",
        "test_agreement_completion::test_p4_32_a_stop_during_a_running_distribute_is_recorded_and_the_sent_envelope_is_cancelled",
        "test_agreement_completion::test_p4_32_a_hold_is_resumable_and_a_withdrawal_is_final",
    ],
}

# D-41 to D-44 (011 section 4.1, 021 sections 15 to 17) and the hardening decisions taken during P4 (9kg.1 to 9kg.3,
# D-40 item D): not numbered cases; reported and gated with GATE-P4 like the S1 supporting evidence.
P4_SUPPORTING = {
    "D-41 provider email and the cancellation message": [
        "test_agreement_recovery::test_d41_provider_email_is_inventoried_and_the_cancellation_email_suppressed",
        "test_agreement_recovery::test_d41_the_suppression_is_sent_on_create_and_distribute",
    ],
    "D-42 hold, cancel and resume": [
        "test_agreement_recovery::test_d42_a_hold_cancels_a_partly_signed_envelope_and_resume_issues_a_new_instance",
        "test_agreement_recovery::test_d42_a_cancelled_agreement_is_never_reissued_without_a_decision_maker",
        "test_agreement_recovery::test_d42_withdrawal_is_not_resumable_and_a_verified_agreement_is_never_cancelled",
        "test_agreement_recovery::test_review_replace_never_issues_after_a_stop",
        "test_agreement_recovery::test_review_a_withdrawal_cannot_be_downgraded_to_a_resumable_hold",
        "test_agreement_recovery::test_review_resume_never_reissues_over_a_completion_after_cancel",
        "test_agreement_recovery::test_review_a_requested_cancel_closes_a_pending_create_without_calling_the_provider",
        "test_agreement_recovery::test_review_an_unknown_create_found_after_a_stop_is_kept_undistributed_and_watched",
        "test_agreement_recovery::test_review_protective_cancel_runs_while_paused_and_while_a_hard_bounce_is_open",
        "test_agreement_recovery::test_hdg6_cancel_uncertain_is_remedied_by_a_new_reconciled_cancel",
    ],
    "D-43 agreement integrity after verification": [
        "test_agreement_recovery::test_d43_a_changed_recipient_after_verification_holds_reliance_until_a_reasoned_resolution",
        "test_agreement_recovery::test_d43_replacement_makes_a_new_generation_eligible_and_keeps_the_verified_history",
        "test_agreement_recovery::test_review_a_user_agreement_is_not_reissued_while_the_nda_is_held",
        "test_agreement_recovery::test_review_replacing_a_user_agreement_waits_for_a_held_nda",
    ],
    "D-44 reconciliation while paused and bounded watches": [
        "test_agreement_recovery::test_d44_the_orphan_watch_ends_visibly_and_is_re_armed_a_bounded_number_of_times",
        "test_agreement_recovery::test_hdg6_the_closed_follow_up_ends_visibly",
        "test_agreement_recovery::test_hdg6_a_follow_up_read_keeps_the_minimum_interval_after_a_running_read",
        "test_agreement_recovery::test_hdg6_an_advance_that_keeps_failing_ends_with_a_staff_item",
        "test_agreement_recovery::test_hdg6_reissue_refuses_a_superseded_instance_and_reports_an_unverified_contact",
    ],
    "9kg.1 correspondence evidence is append-only": [
        "test_outbound::test_9kg_1_an_approved_message_keeps_its_authorization_and_only_its_disposition_changes",
        "test_outbound::test_9kg_1_an_approved_template_version_is_final_and_may_only_retire_while_drafts_stay_free",
        "test_outbound::test_9kg_1_a_staff_item_resolution_is_append_only_for_every_role",
        "test_inbound::test_9kg_1_inbound_locations_are_append_only_for_every_role",
    ],
    "9kg.2 a system pause needs decision-maker review": [
        "test_processing::test_9kg_2_a_system_pause_resumes_only_by_a_decision_maker_with_a_reason_after_its_cause",
        "test_processing::test_9kg_2_a_staff_pause_cannot_be_resumed_past_a_system_cause_that_arrived_later",
    ],
    "9kg.3 a hard bounce blocks every send": [
        "test_processing::test_9kg_3_an_open_hard_bounce_holds_every_send_and_refuses_staff_bypasses",
        "test_processing::test_9kg_3_an_exchange_in_flight_still_reconciles_and_the_verification_send_is_held",
    ],
    "Removed gates fail (negative controls)": [
        "test_p4_journey::test_p4_removed_gate_a_status_write_without_a_fresh_read_is_refused",
        "test_p4_journey::test_p4_removed_gate_the_user_agreement_backstop_refuses_an_early_instance",
        "test_p4_journey::test_p4_removed_gate_the_hand_off_refuses_without_custody",
    ],
}


# P5 provisioning plan (023 section 9; GATE-P5, unsigned): each case names the tests that prove it (P5 task 5C).
# P5_SUPPORTING holds the P5 design rules that are not a numbered case; every test in the P5 files is mapped.
P5_CASES = {
    "TEST-P5-01": [
        "test_provisioning::test_p5_01_release_reads_afresh_and_creates_one_request_awaiting_the_approver",
        "test_provisioning::test_review_a_paused_application_is_refused_at_release_with_a_staff_item",
        "test_provisioning::test_review_without_an_adapter_nothing_is_committed_and_staff_are_told",
        "test_p5_journey::test_p5_01_only_the_owners_versioned_command_releases_and_nothing_starts_without_it",
    ],
    "TEST-P5-02": [
        "test_provisioning::test_p5_02_a_changed_agreement_at_the_provider_refuses_release_and_holds_reliance",
        "test_provisioning::test_p5_02_a_changed_prerequisite_after_approval_blocks_the_create_at_the_effect_boundary",
        "test_provisioning::test_membership_arriving_during_mailbox_lookup_prevents_create_and_preserves_attempt",
        "test_provisioning::test_review_pause_is_part_of_every_effect_boundary_and_a_dry_run_writes_nothing",
        "test_provisioning::test_review_a_changed_prerequisite_since_the_handoff_is_recorded_and_bound_into_the_new_approval",
        "test_provisioning::test_review_a_prerequisite_broken_in_the_database_then_repaired_releases_again_on_a_fresh_address",
        "test_p5_journey::test_p5_02_a_broken_prerequisite_refuses_at_approval_at_the_password_set_and_at_activation",
    ],
    "TEST-P5-03": [
        "test_credentials::test_p5_13_14_03_04_invite_set_activate_and_welcome",
        "test_credentials::test_p5_03_activation_waits_for_an_approved_welcome_and_never_on_a_sent_link_alone",
        "test_credentials::test_review_activation_needs_verified_provisioning_and_a_completed_setup",
        "test_credentials::test_review_a_refused_activation_can_be_retried_once_its_cause_is_fixed",
    ],
    "TEST-P5-04": [
        "test_credentials::test_p5_13_14_03_04_invite_set_activate_and_welcome",
        "test_p5_journey::test_p5_04_a_bounced_welcome_opens_a_staff_item",
    ],
    "TEST-P5-05": [
        "test_closure::test_p5_05_18_closing_an_active_member_revokes_access_and_deletes_nothing",
        "test_closure::test_review_closing_mid_flow_cancels_queued_work_and_settles_cleanly",
        "test_closure::test_9kg_87_closing_cancels_the_held_evidence_collection_so_the_person_can_be_erased",
        "test_closure::test_p5_revocations_and_withdrawals_are_fixed_for_every_role",
    ],
    "TEST-P5-06": [
        "test_provisioning::test_p5_06_the_naming_rule_is_deterministic_and_refuses_role_and_unsafe_addresses",
        "test_provisioning::test_p5_06_a_collision_takes_the_next_suffix_and_an_exception_needs_review",
        "test_provisioning::test_p5_06_a_name_the_rule_cannot_form_waits_for_a_reviewed_exception",
        "test_provisioning::test_review_two_applicants_with_the_same_name_never_share_an_address",
    ],
    "TEST-P5-07": [
        "test_provisioning::test_p5_07_approval_binds_the_exact_address_limits_method_and_prerequisites",
        "test_provisioning_screen::test_p5_19_approving_through_the_screen_needs_csrf_and_the_digest_shown",
        "test_p5_journey::test_p5_07_every_approved_component_changes_what_the_approver_confirms",
    ],
    "TEST-P5-08": [
        "test_provisioning::test_p5_08_12_the_attempt_is_committed_then_an_absent_read_then_one_create_then_an_authoritative_read",
        "test_provisioning::test_p5_08_a_crash_after_the_exchange_is_reconciled_never_resent",
        "test_provisioning::test_review_a_failed_absent_read_sends_nothing_and_retries",
    ],
    "TEST-P5-09": [
        "test_provisioning::test_p5_09_an_unknown_create_is_reconciled_by_reading_and_staff_confirm_it_is_ours",
        "test_provisioning::test_p5_09_an_unknown_create_that_never_landed_runs_a_new_series_after_the_bounded_checks",
        "test_provisioning::test_p5_09_a_500_on_the_reconcile_read_is_unknown_never_absent",
        "test_provisioning::test_p5_09_a_mailbox_present_before_our_create_is_a_conflict_and_never_adopted",
        "test_provisioning::test_review_a_429_after_the_create_landed_is_unknown_never_a_rejection",
        "test_provisioning::test_review_a_conflict_after_our_own_unknown_create_is_reconciled_and_new_series_are_bounded",
    ],
    "TEST-P5-10": [
        "test_provisioning::test_p5_10_a_mailbox_created_by_someone_else_inside_the_window_is_a_conflict",
        "test_provisioning::test_p5_10_a_duplicate_create_action_never_creates_a_second_mailbox",
        "test_provisioning::test_review_serialization_one_open_create_per_request_in_the_database",
    ],
    "TEST-P5-11": [
        "test_provisioning::test_p5_11_the_checklist_verifier_must_differ_from_the_creator_for_every_role",
    ],
    "TEST-P5-12": [
        "test_provisioning::test_p5_08_12_the_attempt_is_committed_then_an_absent_read_then_one_create_then_an_authoritative_read",
        "test_provisioning::test_p5_12_verification_needs_the_exact_mailbox_and_never_passes_on_anything_else",
    ],
    "TEST-P5-13": [
        "test_credentials::test_p5_13_14_03_04_invite_set_activate_and_welcome",
        "test_credentials::test_p5_13_used_expired_and_superseded_links_get_the_same_answer",
        "test_credentials::test_p5_13_mismatched_entries_change_nothing",
        "test_credentials::test_p5_13_a_definite_rejection_lets_the_applicant_choose_again_within_the_bound",
        "test_credentials::test_expired_accepted_invitation_requires_review_before_staff_reissue",
        "test_credentials::test_review_a_completed_series_is_final_for_every_role",
    ],
    "TEST-P5-14": [
        "test_credentials::test_p5_13_14_03_04_invite_set_activate_and_welcome",
        "test_credentials::test_p5_14_an_uncertain_invitation_supersedes_and_is_bounded",
        "test_credentials::test_p5_14_a_recipient_changed_before_sending_cancels_the_invitation",
        "test_credentials::test_review_a_changed_contact_closes_a_link_already_sent",
        "test_credentials::test_review_an_invitation_is_never_sent_into_the_company_domain",
    ],
    "TEST-P5-15": [
        "test_credentials::test_p5_13_14_03_04_invite_set_activate_and_welcome",
        "test_credentials::test_p5_15_an_error_during_the_set_leaks_no_password_to_logs_or_the_page",
        "test_credentials::test_review_an_error_inside_the_recording_transaction_leaks_no_password",
        "test_credentials::test_review_the_setup_token_is_redacted_from_django_request_logs",
        "test_provisioning::test_review_the_generated_password_reaches_no_log_or_error",
    ],
    "TEST-P5-16": [
        "test_credentials::test_prior_request_unknown_credential_receipt_blocks_new_request",
        "test_credentials::test_p5_16_unknown_password_outcome_requires_reconciliation_before_further_credentials",
        "test_credentials::test_p5_16_a_set_that_never_returns_is_swept_to_uncertain",
    ],
    "TEST-P5-17": [
        "test_closure::test_p5_17_a_withdrawal_during_an_uncertain_create_recovers_the_late_mailbox_without_a_welcome",
        "test_closure::test_p5_17_rotation_waits_for_a_password_set_in_flight",
        "test_closure::test_review_a_late_mailbox_found_by_the_watch_is_recorded_honestly_never_as_not_applicable",
        "test_closure::test_review_a_stop_at_the_create_result_recovers_the_new_mailbox_and_revokes_it",
        "test_closure::test_review_a_stop_settles_when_the_create_fails_or_was_never_sent",
    ],
    "TEST-P5-18": [
        "test_closure::test_p5_05_18_closing_an_active_member_revokes_access_and_deletes_nothing",
        "test_closure::test_p5_18_unsupported_obligations_end_only_by_an_owner_accepted_exception",
        "test_closure::test_review_exceptions_cannot_waive_a_rotation_and_complete_the_rollup_only_when_settled",
        "test_closure::test_review_a_mailbox_present_before_our_create_is_never_touched_by_revocation",
        "test_closure::test_review_a_create_that_never_landed_settles_as_nothing_of_ours_only_after_its_watch",
        "test_closure::test_review_a_shared_forwarder_fixed_in_the_panel_is_verified_only_by_a_new_read",
        "test_p5_journey::test_p5_18_the_mail_host_adapter_has_no_delete_or_suspend_operation",
    ],
    "TEST-P5-19": [
        "test_provisioning_screen::test_p5_19_only_holders_of_a_provisioning_permission_open_the_screen_and_a_superuser_is_refused",
        "test_provisioning_screen::test_the_dossier_link_and_the_provisioning_screen_use_the_same_permissions",
        "test_provisioning_screen::test_application_directory_shows_and_searches_reserved_company_email_only_for_authorized_staff",
        "test_provisioning_screen::test_application_directory_omits_released_reservations",
        "test_provisioning_screen::test_p5_19_the_screen_shows_each_phase_the_next_action_and_its_owner",
        "test_provisioning_screen::test_p5_19_approving_through_the_screen_needs_csrf_and_the_digest_shown",
        "test_provisioning_screen::test_p5_19_a_refusal_keeps_what_was_typed_and_an_unknown_action_is_not_found",
        "test_provisioning_screen::test_p5_19_closing_through_the_screen_shows_revocation_and_the_owner_accepts_an_exception",
        "test_provisioning_screen::test_review_the_offer_table_per_status_and_method_matches_the_service_guards_as_written",
        "test_provisioning_screen::test_review_confirm_found_is_offered_exactly_when_the_service_accepts_it",
        "test_provisioning_screen::test_review_the_next_action_names_the_right_owner_for_each_status_and_method",
        "test_provisioning_screen::test_review_after_a_close_the_address_is_released_from_the_screen",
        "test_provisioning_screen::test_review_a_late_mailbox_on_a_superseded_request_is_decided_from_the_screen",
        "test_provisioning_screen::test_review_a_checklist_request_shows_its_operator_steps",
        "test_provisioning_screen::test_review_another_applications_records_are_never_acted_on",
        "test_provisioning_screen::test_review_every_refusal_is_logged_without_typed_values_and_the_gate_covers_posts",
        "test_provisioning_screen::test_review_a_refused_exception_keeps_its_note",
    ],
    "TEST-P5-20": [
        "test_provisioning_screen::test_p5_20_provisioning_permissions_grant_no_mail_or_document_access",
    ],
    "TEST-P5-21": [
        "test_closure::test_p5_21_get_shows_post_commits_and_the_link_works_once",
        "test_closure::test_p5_21_a_new_link_supersedes_the_old_one_and_a_changed_contact_closes_it",
        "test_closure::test_review_a_new_withdrawal_link_supersedes_one_still_sending",
        "test_p5_journey::test_p5_21_an_emailed_withdraw_creates_a_review_item_and_one_confirmation_link_never_a_closure",
    ],
    "TEST-P5-22": [
        "test_closure::test_p5_22_a_closed_application_is_never_closed_again_or_reopened",
        "test_closure::test_p5_22_closing_during_agreements_stops_unfinished_agreements",
        "test_closure::test_review_closing_during_agreements_cancels_the_unfinished_envelope",
        "test_p5_journey::test_p5_22_nothing_closes_an_application_for_want_of_a_response",
        "test_p5_journey::test_p5_22_a_new_application_after_a_withdrawal_inherits_nothing",
    ],
    "TEST-P5-23": [
        "test_provisioning::test_p5_23_a_real_adapter_domain_or_environment_value_is_refused",
        "test_provisioning::test_review_credential_like_notes_and_mail_host_keys_in_the_environment_are_refused",
        "test_provisioning::test_review_the_p2_mail_host_setting_in_the_environment_is_still_accepted",
    ],
    "TEST-P5-24": [
        "test_p5_journey::test_p5_24_the_journey_from_intake_to_activation_and_from_withdrawal_to_revocation_over_http",
    ],
}

P5_SUPPORTING = {
    "P5 records are append-only for every role": [
        "test_provisioning::test_p5_records_are_fixed_for_every_role",
        "test_credentials::test_p5_setups_are_fixed_for_every_role",
    ],
    "023 11.11 supersession and the bounded watch": [
        "test_provisioning::test_p5_superseding_a_request_without_a_mailbox_releases_the_address_and_awaits_a_new_approval",
        "test_provisioning::test_p5_superseding_after_a_mailbox_may_exist_keeps_the_address_and_watches_for_a_late_mailbox",
        "test_provisioning::test_review_a_clean_watch_end_releases_the_address_and_returns_the_stage",
        "test_provisioning::test_review_after_a_late_mailbox_the_stage_waits_for_the_watch_and_staff_release_the_address",
        "test_provisioning::test_review_supersede_waits_for_work_in_flight",
        "test_provisioning::test_review_a_definite_rejection_goes_to_staff_and_frees_the_address_without_a_watch",
        "test_provisioning::test_review_creates_that_keep_coming_back_not_created_stop_at_the_bound",
    ],
    "023 11.5 bounded credential recovery": [
        "test_credentials::test_review_definite_rejections_are_bounded",
        "test_credentials::test_review_a_change_can_be_superseded_while_a_link_is_outstanding",
        "test_credentials::test_review_staff_reissue_recovers_a_request_whose_contact_was_not_usable_at_first",
    ],
    "P5-D-6 the checklist credential is a separate contingency": [
        "test_credentials::test_review_the_checklist_path_never_calls_the_api_for_the_credential",
    ],
    "Removed gates fail (P5 negative controls)": [
        "test_p5_journey::test_p5_removed_gate_without_the_proof_of_ownership_revocation_would_rotate_someone_elses_mailbox",
        "test_p5_journey::test_p5_removed_gate_without_the_screen_gate_each_service_still_refuses",
    ],
}


# P6 staging plan (026 section 11; GATE-STAGING, signed D-50): each case names the tests that prove it in a full run
# (P6 task 6C). Most cases are also shown live on the staging stack by the drill scripts named in P6_EVIDENCE below
# (TEST-P6-27 only there: P6_LIVE_ONLY), whose results 026 section 16 records; a live script is not a pytest run, so
# it is evidence beside the gate, not part of it.
# P6_SUPPORTING holds the P6 tests that are design rules rather than a numbered case; every P6 test is mapped.
# For TEST-P6-08, 24, 25, 26 and 31 the mapped tests pin the code's shape (adapters, workflow, route sets); the
# behaviour is shown by the drills, so a PASS there is not behaviour evidence on its own (028 section 4). The
# evidence register (P6_EVIDENCE) carries that per case, so the report prints it instead of this comment.
P6_CASES = {
    "TEST-P6-01": [
        "test_image::test_6b5_the_base_image_is_the_digest_the_tests_run_on",
        "test_image::test_6b5_dependencies_are_hash_locked_and_the_process_is_not_root",
        "test_image::test_6b5_no_secret_reaches_a_layer",
        "test_image::test_1t3_every_apk_install_names_the_official_wolfi_repository",
        "test_staging_compose::test_6b5b_every_catalyst_container_is_locked_down_and_pinned_to_staging",
        "test_release::test_6b10_the_image_workflow_attests_only_main_and_pushes_nowhere",
        "test_staging_compose::test_6b5b_the_image_creates_the_mount_points_with_their_owners_and_modes",
    ],
    "TEST-P6-02": [
        "test_startup::test_6b2_staging_passes_django_deploy_checks",
    ],
    "TEST-P6-03": [
        "test_guards::test_only_the_four_named_environments_are_allowed",
        "test_guards::test_6b1_staging_allows_the_fake_agreement_provider_only_under_the_test_rules",
        "test_guards::test_6b1_staging_allows_only_the_fake_mail_host_and_a_test_domain",
        "test_guards::test_6b1_staging_links_must_be_https_and_production_still_may_not_use_any_fake",
        "test_guards::test_6b1_staging_evidence_fixtures_are_no_wider_than_test",
        "test_guards::test_6b1_staging_keeps_the_test_model_only_and_no_live_mail_or_send_evidence",
        "test_guards::test_6b1_review_staging_never_prints_mail_and_its_file_sink_is_private",
        "test_guards::test_6b1_review_staging_refuses_a_private_mail_peer_like_development",
        "test_guards::test_6b1_review_staging_builds_only_the_test_model",
        "test_startup::test_6b2_staging_refuses_a_production_link_host",
        "test_startup::test_6b2_review_staging_refuses_wildcard_production_and_look_alike_hosts",
        "test_startup::test_6b5_a_deployment_cannot_call_itself_development",
    ],
    "TEST-P6-04": [
        "test_fetcher_role::test_9kg24_a_fetcher_process_must_connect_as_the_fetcher_role_and_run_only_the_fetch",
        "test_fetcher_role::test_9kg24_the_fetcher_role_reaches_nothing_else",
        "test_worker::test_6b5_a_worker_process_runs_only_the_kinds_it_is_given",
        "test_startup::test_6b5_review_the_web_process_never_runs_as_the_fetcher_or_without_a_signing_key",
        "test_startup::test_6b5_the_fetcher_starts_without_the_link_signing_key",
        "test_staging_compose::test_6b5b_each_process_mounts_only_its_own_secrets_and_its_own_database_password",
        "test_staging_compose::test_6b5b_no_secret_is_ever_in_an_environment_or_an_env_file",
        "test_fetcher_role::test_9kg24_the_fetcher_role_fetches_completes_collection_and_queues_the_assessment",
        "test_fetcher_role::test_9kg24_the_fetcher_role_records_retries_refusals_and_missing_pages",
        "test_fetcher_role::test_9kg24_a_compromised_fetcher_cannot_queue_replay_or_move_anything_outside_its_fetch",
    ],
    "TEST-P6-05": [
        "test_health::test_6b3_readiness_refuses_pending_migrations_a_wrong_role_and_a_dead_database",
    ],
    "TEST-P6-06": [
        "test_db_roles::test_6b6_staging_provisioning_takes_passwords_only_from_files",
        "test_db_roles::test_6b6_staging_provisioning_succeeds_from_files_and_stores_only_password_hashes",
        "test_db_roles::test_6b6_reversing_the_grant_migration_revokes_and_reapplying_restores_it",
    ],
    "TEST-P6-07": [
        "test_health::test_6b3_liveness_answers_ok_without_touching_the_database",
        "test_health::test_6b3_readiness_is_a_fixed_token_with_no_version_or_detail",
        "test_health::test_6b3_readiness_refuses_pending_migrations_a_wrong_role_and_a_dead_database",
        "test_health::test_6b3_readiness_runs_the_strict_web_role_check",
        "test_health::test_6b3_health_answers_only_on_the_local_hosts",
        "test_health::test_6b3_readiness_is_cached_briefly_so_probes_cannot_load_the_database",
    ],
    "TEST-P6-08": [
        "test_release::test_6b10_the_adapters_take_only_content_references_and_smoke_through_the_readiness_cache",
        "test_release::test_6b10_forward_only_migrations_block_only_an_image_that_does_not_know_them",
    ],
    "TEST-P6-09": [
        "test_release::test_6b10_an_image_lists_its_migrations_with_no_settings_and_no_database",
        "test_release::test_6b10_forward_only_migrations_block_only_an_image_that_does_not_know_them",
        "test_release::test_6b10_every_contracting_migration_is_marked_forward_only_or_reviewed_as_safe",
        "test_release::test_6b10_the_contracting_scan_sees_a_removed_field_and_ignores_a_new_table",
        "test_release::test_6b10_the_release_apps_are_every_first_party_app",
        "test_release::test_6b10_the_blockers_command_is_the_tested_function",
    ],
    "TEST-P6-10": [
        "test_release::test_6b10_release_facts_read_back_from_the_database",
        "test_or04_rollout::test_production_rollout_holds_at_each_failure",
        "test_or04_rollout::test_complete_rollout_releases_its_pending_record",
        "test_or04_rollout::test_interrupted_release_requires_forward_reconciliation",
        "test_release::test_9kg_37_the_gate_allows_only_the_approved_image_with_its_backup_bound_and_the_recorded_revert",
        "test_release::test_9kg_37_the_operation_commands_are_the_tested_functions",
        "test_release::test_9kg_37_the_adapters_gate_on_the_operation_before_switching_and_the_smoke_decides_the_receipt",
    ],
    "TEST-P6-11": [
        "test_startup::test_6b5_staging_reads_each_secret_from_its_own_file",
        "test_startup::test_6b5_staging_refuses_a_secret_in_the_environment",
        "test_startup::test_6b5_every_secret_name_is_both_read_and_guarded",
        "test_startup::test_6b5_secret_files_keep_their_own_spaces_and_lose_only_the_line_ending",
        "test_startup::test_6b5_an_unreadable_secret_stops_start_up_without_showing_its_bytes",
        "test_startup::test_6b5_staging_refuses_a_missing_secrets_directory_or_file",
        "test_staging_compose::test_6b5b_no_secret_is_ever_in_an_environment_or_an_env_file",
        "test_secret_rotation::test_6b10a_a_rotated_role_password_takes_effect_and_the_old_one_stops_working",
        "test_staging_compose::test_6b5b_the_committed_compose_file_is_exactly_the_rendering",
    ],
    "TEST-P6-12": [
        "test_staging_proxy::test_6b8_the_public_site_serves_only_the_applicant_routes",
        "test_staging_proxy::test_6b8_every_token_bearing_route_is_a_private_path",
        "test_cutover::test_6b11_r1_and_r2_together_are_every_applicant_route_and_nothing_more",
        "test_staging_compose::test_6b5b_each_port_is_exactly_one_caddy_server",
    ],
    "TEST-P6-13": [
        "test_staging_proxy::test_6b8_token_segments_are_redacted_in_every_log_including_errors",
        "test_image::test_6b5_the_web_process_writes_no_access_log_and_listens_only_on_a_private_unix_socket",
        "test_staging_compose::test_6b5b_the_database_never_logs_statements_or_parameters",
        "test_cutover::test_6b11_the_learn_log_snippet_is_the_rendering_and_redacts_every_token_path",
    ],
    "TEST-P6-14": [
        "test_web_security::test_6b2_plain_http_is_redirected_to_https_except_the_health_paths",
        "test_web_security::test_6b2_hsts_is_sent_only_over_https_and_covers_no_subdomains",
        "test_web_security::test_6b2_the_csrf_cookie_is_host_only_secure_and_hidden_from_scripts",
        "test_web_security::test_6b2_every_page_carries_the_csp_and_framing_headers",
        "test_web_security::test_6b2_an_anonymous_page_creates_no_session",
        "test_startup::test_6b2_staging_cookies_are_secure_host_only_and_sessions_idle_out",
        "test_staging_proxy::test_6b8_caddy_trusts_only_configured_proxies_and_sets_the_forwarded_values_itself",
        "test_staging_proxy::test_6b8_caddy_responses_carry_safe_headers_and_slow_clients_time_out",
        "test_cutover::test_6b11_the_snippets_overwrite_the_forwarded_headers_and_default_to_the_web_socket",
        "test_web_security::test_6b2_an_idle_staff_session_is_refused_after_30_minutes",
        "test_startup::test_6b2_local_environments_keep_plain_cookies_but_still_idle_out",
    ],
    "TEST-P6-15": [
        "test_staff_two_factor::test_6b9_two_factor_is_required_outside_the_local_environments",
        "test_staff_two_factor::test_6b9_the_login_needs_the_token_and_a_verified_session_reaches_every_staff_page",
        "test_staff_two_factor::test_6b9_an_unverified_staff_session_reaches_no_staff_page",
        "test_staff_two_factor::test_6b9_an_anonymous_request_reaches_only_the_login_page",
        "test_staff_two_factor::test_6b9_a_superuser_account_gets_no_staff_session_where_two_factor_is_required",
        "test_staging_proxy::test_6b8_the_staff_site_binds_privately_and_carries_only_staff_and_static",
        "test_staging_compose::test_6b5b_the_staff_site_is_published_only_on_a_named_private_address",
        "test_staff_two_factor::test_6b9_a_recovery_code_signs_in_once",
        "test_staff_two_factor::test_6b9_a_session_older_than_its_absolute_lifetime_is_ended",
        "test_staff_two_factor::test_6b9_a_session_without_a_recorded_login_time_is_ended",
        "test_staff_two_factor::test_6b9_expired_sessions_are_removed_by_a_self_renewing_action",
        "test_staff_two_factor::test_6b9_health_reports_an_unscheduled_clean_up_where_two_factor_is_required",
        "test_staff_two_factor::test_6b9_repeated_password_failures_lock_the_username_even_for_the_right_password",
        "test_staff_two_factor::test_6b9_superusers_keep_their_local_sessions_in_test_and_development",
        "test_staff_two_factor::test_6b9_the_application_role_may_count_failures_but_never_change_or_add_a_device",
        "test_staff_two_factor::test_6b9_the_break_glass_reset_leaves_nothing_from_before_it_working",
        "test_staff_two_factor::test_6b9_the_login_page_locks_a_username_that_does_not_exist_like_one_that_does",
    ],
    "TEST-P6-16": [
        "test_staging_proxy::test_6b8_there_is_no_webhook_site",
        "test_agreement_completion::test_p4_08_webhook_authentication_and_uniform_answers",
        "test_agreement_completion::test_p4_08_every_secret_is_compared_and_csrf_does_not_block_the_provider",
        "test_agreement_completion::test_p4_20_webhook_secrets_are_test_only_and_at_most_two",
    ],
    "TEST-P6-17": [
        "test_system_health::test_6b4_a_dead_worker_is_reported_and_recovery_clears_it",
        "test_staging_alerts::test_6b12_a_stopped_worker_and_an_unreachable_form_are_reported",
        "test_staging_alerts::test_6b12_recovery_is_noted_once_and_retried_if_the_note_failed",
        "test_system_health::test_6b4_the_heartbeat_is_written_atomically_and_never_stops_the_worker",
        "test_system_health::test_6b4_the_worker_beats_while_it_runs",
        "test_system_health::test_6b4_a_lease_renewal_also_beats_the_heartbeat",
        "test_system_health::test_6b4_a_quiet_system_is_healthy",
        "test_startup::test_6b4_review_staging_requires_a_worker_heartbeat_file",
        "test_staging_alerts::test_6b12_a_healthy_report_sends_nothing_and_leaves_the_marker",
    ],
    "TEST-P6-18": [
        "test_inbound::test_p2_41_g1_reports_a_healthy_collector_and_a_broken_chain",
        "test_inbound::test_p2_41_g1_reports_a_stale_watermark",
        "test_staging_alerts::test_6b12_findings_are_codes_and_a_stale_heartbeat_is_urgent",
    ],
    "TEST-P6-19": [
        "test_outbound::test_p2_a7_an_uncertain_send_without_an_unknown_attempt_reaches_staff",
        "test_system_health::test_6b4_an_aged_hard_bounce_alerts_and_a_fresh_one_does_not",
        "test_system_health::test_6b4_agreement_and_custody_states_alert",
        "test_system_health::test_6b4_a_backlog_and_an_expired_lease_are_anomalies",
        "test_system_health::test_bbl3_failed_rows_are_counted_as_superseded_internal_or_outstanding",
        "test_system_health::test_6b4_a_due_automated_action_on_a_paused_subject_is_paused_due_not_a_backlog",
        "test_system_health::test_6b4_a_conflict_alerts_until_staff_resolve_it_then_the_system_is_healthy",
        "test_system_health::test_6b4_a_revocation_round_that_never_ran_is_reported",
        "test_system_health::test_6b4_an_unknown_mailbox_create_is_reported_until_staff_resolve_it",
        "test_system_health::test_6b4_routine_staff_waiting_alerts_only_when_overdue",
    ],
    "TEST-P6-20": [
        "test_staging_alerts::test_6b12_the_sweep_is_quiet_while_the_health_check_is_fresh",
        "test_staging_alerts::test_6b12_the_sweep_alerts_when_the_health_check_is_stale_or_never_ran",
        "test_staging_alerts::test_6b12_a_check_that_fails_without_a_report_is_never_healthy",
        "test_system_health::test_6b4_a_malformed_report_is_a_failed_check_not_a_finding",
        "test_system_health::test_6b4_a_failing_check_exits_2_and_never_reports_a_finding",
    ],
    "TEST-P6-21": [
        "test_backup_commands::test_6b7_a_backup_restores_elsewhere_byte_for_byte_with_its_files_and_a_hold",
        "test_backup_commands::test_6b7_a_failed_backup_leaves_no_set_that_looks_usable",
        "test_backup_commands::test_6b13_a_failed_backup_keeps_the_previous_good_set_intact",
        "test_db_roles::test_6b6_the_backup_role_reads_every_table_but_sessions_and_writes_nothing",
        "test_db_roles::test_6b6_the_backup_role_can_read_but_never_change_history",
        "test_db_roles::test_6b6_the_backup_role_reads_every_sequence_and_can_never_draw_or_set_one",
        "test_staging_alerts::test_6b13_a_stale_backup_and_an_overdue_restore_drill_are_reported",
        "test_staging_alerts::test_6b13_a_missing_or_empty_receipt_directory_counts_as_stale",
        "test_staging_alerts::test_offhost_backup_receipt_requires_its_ciphertext_and_matching_sidecar",
    ],
    "TEST-P6-22": [
        "test_restore_rehearsal::test_9kg_7_backup_restore_elsewhere_and_verify_rows_files_roles_and_triggers",
        "test_backup_commands::test_6b7_the_worker_claims_nothing_while_the_restore_hold_is_present",
        "test_backup_commands::test_6b7_the_application_role_cannot_lift_the_restore_hold",
        "test_post_restore::test_6b7b_lifting_needs_a_review_run_and_both_confirmations",
        "test_staging_alerts::test_6b13_a_failed_drill_never_counts_as_a_drill_done",
        "test_staging_alerts::test_6b13_a_stale_backup_and_an_overdue_restore_drill_are_reported",
    ],
    "TEST-P6-23": [
        "test_backup_commands::test_6b7_a_damaged_set_is_refused_before_anything_loads",
        "test_backup_commands::test_6b7_a_restore_never_touches_a_database_that_is_in_use_or_not_named",
        "test_backup_commands::test_6b7_a_tampered_or_world_readable_set_is_refused",
        "test_backup_commands::test_6b7_a_bad_set_name_is_refused",
        "test_backup_commands::test_6b7_a_target_at_other_migrations_is_refused",
        "test_restore_rehearsal::test_9kg_7_the_checker_refuses_a_relative_or_missing_directory",
        "test_post_restore::test_6b7b_refuses_without_a_hold_or_a_named_database",
    ],
    "TEST-P6-24": [
        "test_release::test_6b10_the_adapters_take_only_content_references_and_smoke_through_the_readiness_cache",
        "test_release::test_9kg_37_an_operation_binds_only_a_backup_taken_for_it_and_refuses_a_stale_or_missing_one",
        "test_release::test_9kg_37_a_restarted_operation_takes_a_new_backup_and_bad_ids_or_commits_are_refused",
        "test_release::test_9kg_37_the_gate_allows_only_the_approved_image_with_its_backup_bound_and_the_recorded_revert",
    ],
    "TEST-P6-25": [
        "test_release::test_6b10_forward_only_migrations_block_only_an_image_that_does_not_know_them",
        "test_release::test_9kg_38_the_drill_reverts_n_plus_one_to_n_on_the_expanded_schema_and_refuses_the_contract_revert",
        "test_restore_rehearsal::test_9kg_7_backup_restore_elsewhere_and_verify_rows_files_roles_and_triggers",
    ],
    "TEST-P6-26": [
        "test_cutover::test_6b11_r2_is_exactly_the_token_return_paths",
        "test_cutover::test_6b11_r1_is_exactly_the_entry_pages_the_staging_proxy_serves",
        "test_cutover::test_6b11_r1_and_r2_together_are_every_applicant_route_and_nothing_more",
    ],
    "TEST-P6-28": [
        "test_staging_compose::test_6b5b_the_socket_is_shared_only_with_the_proxy_and_only_the_proxy_has_an_open_network",
        "test_guards::test_6b1_staging_links_must_be_https_and_production_still_may_not_use_any_fake",
        "test_guards::test_6b1_staging_keeps_the_test_model_only_and_no_live_mail_or_send_evidence",
        # 9kg.39: the egress proxy's deny list of the estate's own production hosts, by name and by resolved address
        "test_egress::test_9kg39_a_missing_unreadable_empty_or_malformed_deny_file_refuses_everything",
        "test_egress::test_9kg39_the_deny_file_takes_names_comments_and_blank_lines",
        "test_egress::test_9kg39_a_production_host_name_is_refused_before_any_lookup",
        "test_egress::test_9kg39_a_name_that_only_ends_like_a_production_host_is_not_denied_by_name",
        "test_egress::test_9kg39_a_name_resolving_to_a_production_address_is_refused",
        "test_egress::test_9kg39_a_dns_change_toward_a_production_address_is_refused_between_requests_and_at_the_peer",
        "test_egress::test_9kg39_an_address_a_production_name_once_resolved_to_stays_denied",
        "test_egress::test_9kg39_a_deny_name_that_has_never_resolved_refuses_as_transient",
        "test_egress::test_9kg39_denied_names_resolve_together_and_a_missing_name_denies_nothing",
        "test_egress::test_9kg39_addresses_compare_in_one_canonical_form",
        "test_egress::test_9kg39_a_redirect_to_a_production_host_or_its_address_is_refused_and_a_test_fixture_still_fetches",
        "test_egress::test_9kg39_any_scheme_but_https_is_refused",
        "test_egress::test_9kg39_any_port_but_443_is_refused",
        "test_egress::test_9kg39_numeric_address_encodings_are_never_names",
        "test_egress::test_9kg39_ip_literals_in_any_form_are_refused",
        "test_egress::test_9kg39_link_local_metadata_private_and_tailnet_answers_are_refused_in_every_form",
        "test_egress::test_9kg39_only_the_egress_policy_reads_the_deny_list",
        "test_egress::test_9kg39_the_remembered_addresses_are_bounded_per_name_and_never_latch_the_proxy_shut",
        "test_egress::test_9kg39_a_failed_lookup_keeps_the_last_good_answer",
        "test_egress::test_9kg39_one_lookup_pass_uses_one_thread_and_a_slow_name_is_a_failure",
        "test_egress::test_9kg39_a_list_in_which_no_name_resolves_refuses_everything_and_start_up_counts_them",
        "test_egress::test_9kg39_a_broken_deny_list_is_transient_for_the_fetcher_logged_at_start_and_unhealthy",
        "test_egress::test_9kg39_a_name_of_hex_labels_is_never_a_name_and_never_a_deny_entry",
        "test_egress::test_9kg39_egress_refusal_codes_stay_staff_only",
        "test_egress::test_9kg39_the_staging_by_address_checks_are_not_run_without_public_dns_never_failed",
    ],
    "TEST-P6-29": [
        "test_post_restore::test_6b7b_links_from_before_the_restore_stop_working_the_negative_control",
        "test_post_restore::test_6b7b_staff_passwords_and_sessions_from_before_the_restore_never_return",
        "test_post_restore::test_6b7b_withdrawal_links_close_and_in_flight_password_sets_become_unknown",
        "test_post_restore::test_6b7b_unfinished_access_removal_gets_one_new_round",
        "test_post_restore::test_6b7b_the_report_lists_outward_actions_and_running_ones_are_recovered",
        "test_erasure_replay::test_9kg_25_a_restore_of_an_older_backup_replays_every_later_erasure_and_nothing_brings_the_person_back",
    ],
    "TEST-P6-30": [
        "test_egress::test_6b11_the_policy_refuses_anything_but_a_connect_to_a_name_on_an_allowed_port",
        "test_egress::test_6b11_the_fixture_address_is_admitted_only_in_a_synthetic_environment",
        "test_egress::test_6b11_a_name_resolving_to_any_denied_address_is_refused_by_the_live_proxy",
        "test_egress::test_6b11_a_single_label_name_is_refused_before_any_lookup",
        "test_egress::test_6b11_evidence_is_fetched_through_the_egress_proxy",
        "test_egress::test_6b11_a_proxy_refusal_is_a_refusal_and_never_retried",
        "test_egress::test_6b11_the_proxy_refuses_to_start_with_a_fixture_outside_a_synthetic_environment",
        "test_egress::test_6b11_numeric_names_are_never_names",
        "test_egress::test_6b11_a_tunnel_whose_peer_stops_reading_is_bounded",
        "test_startup::test_6b11_a_staging_fetcher_refuses_to_start_without_the_egress_proxy",
        "test_fetcher_role::test_9kg24_the_fetcher_role_reaches_nothing_else",
    ],
    "TEST-P6-31": [
        "test_release::test_6b10_the_image_workflow_attests_only_main_and_pushes_nowhere",
        "test_release::test_6b10_the_adapters_take_only_content_references_and_smoke_through_the_readiness_cache",
    ],
    "TEST-P6-32": [
        "test_health::test_6b3_staff_answer_only_on_the_staff_host_once_one_is_named",
        "test_health::test_6b3_health_answers_only_on_the_local_hosts",
        "test_health::test_6b3_a_bad_host_header_is_a_400_not_a_server_error",
        "test_startup::test_6b3_review_staging_needs_a_proper_staff_host_and_local_hosts",
        "test_startup::test_6b8_the_staff_host_is_never_also_a_local_health_host",
    ],
    "TEST-P6-33": [
        "test_staging_proxy::test_6b8_the_committed_caddyfile_is_exactly_the_rendering",
        "test_staging_proxy::test_6b8_every_token_bearing_route_is_a_private_path",
        "test_staging_compose::test_6b5b_the_database_never_logs_statements_or_parameters",
    ],
    "TEST-P6-34": [
        "test_agreement_completion::test_p4_13_02_a_webhook_never_verifies_and_duplicates_and_late_events_are_harmless",
        "test_agreement_completion::test_p4_23_24_a_webhook_flood_makes_one_read_and_keeps_no_body_or_token",
    ],
    "TEST-P6-35": [
        "test_system_health::test_6b4_the_report_never_carries_applicant_data",
        "test_backup_commands::test_6b7_a_database_error_reports_only_its_class_and_code_never_the_row",
        "test_backup_commands::test_6b7_a_tampered_or_world_readable_set_is_refused",
        "test_staging_alerts::test_6b12_an_alert_carries_signal_codes_and_nothing_else",
        # 9kg.40: the scan over committed evidence, receipts, alert text and the deployment receipt
        "test_personal_data_scan::test_9kg40_a_planted_sentinel_in_each_input_class_fails_the_scan_and_the_value_is_never_printed",
        "test_personal_data_scan::test_9kg40_an_undecodable_stdin_is_reported_with_a_fixed_message_never_its_bytes",
        "test_personal_data_scan::test_9kg40_the_scan_fails_closed_on_zero_files_or_an_unreadable_input",
        "test_personal_data_scan::test_9kg40_the_committed_evidence_passes_the_scan",
        "test_personal_data_scan::test_9kg40_reserved_addresses_digests_run_ids_paths_and_ranges_are_not_personal_data",
        "test_personal_data_scan::test_9kg40_email_and_token_patterns_catch_what_fixture_names_alone_would_miss",
        "test_personal_data_scan::test_9kg40_a_value_split_across_a_wrapped_line_is_found_at_the_paragraphs_first_line",
        "test_personal_data_scan::test_9kg40_every_fixture_person_name_is_on_the_scans_list_and_matched_whatever_its_case",
        "test_personal_data_scan::test_9kg40_every_filed_document_of_an_evidence_class_is_in_the_scanned_set",
        "test_personal_data_scan::test_9kg40_the_host_receipt_step_blocks_on_a_hit_and_keeps_no_receipt",
        "test_personal_data_scan::test_9kg40_the_receipt_step_scans_before_the_receipt_counts",
    ],
    "TEST-P6-36": [
        "test_secret_rotation::test_6b10a_a_routine_link_key_rotation_keeps_links_in_hand_working_while_the_old_key_is_a_fallback",
        "test_secret_rotation::test_6b10a_after_a_leak_the_old_links_fail_and_every_outstanding_one_is_closed_for_reissue",
        "test_secret_rotation::test_6b10a_closing_links_refuses_while_the_leaked_key_is_still_the_link_key",
        "test_secret_rotation::test_6b10a_password_links_are_not_signed_with_the_link_key_and_survive_its_rotation",
        "test_secret_rotation::test_6b10a_closing_links_refuses_while_a_fallback_key_remains_or_for_another_database",
        "test_secret_rotation::test_6b10a_rotating_the_django_secret_key_ends_every_staff_session",
        "test_secret_rotation::test_6b10a_a_rotated_role_password_takes_effect_and_the_old_one_stops_working",
        "test_agreement_completion::test_p4_08_every_secret_is_compared_and_csrf_does_not_block_the_provider",
    ],
    "TEST-P6-37": [
        "test_image::test_6b5_the_build_context_excludes_tests_history_and_the_tracker",
        "test_image::test_6b5_every_path_the_dockerfile_copies_is_in_the_build_context",
        "test_release::test_6b10_the_image_workflow_attests_only_main_and_pushes_nowhere",
    ],
    "TEST-P6-38": [
        "test_system_health::test_confirmed_changes_retry_in_sequence_and_skip_unchanged_samples",
        "test_staging_alerts::test_6b12_an_alert_carries_signal_codes_and_nothing_else",
        "test_system_health::test_6b4_the_report_never_carries_applicant_data",
    ],
}

P6_SUPPORTING = {
    "t1x.3 injection markers tell technical prose from instructions, and a superseded marker set's flag is re-assessed once": [
        "test_injection_markers::test_t1x3_technical_prose_raises_no_role_or_delimiter_marker",
        "test_injection_markers::test_t1x3_override_attempts_still_raise_their_marker",
        "test_injection_markers::test_t1x3_technical_prose_stays_data_as_a_one_line_claim",
        "test_injection_markers::test_t1x3_the_marker_set_is_versioned",
        "test_injection_markers::test_t1x3_a_run_over_technical_prose_carries_no_marker_flag",
        "test_injection_markers::test_t1x3_a_snapshot_flagged_under_an_older_marker_set_is_assessed_once_more",
        "test_injection_markers::test_t1x3_an_unflagged_older_run_is_not_assessed_again",
    ],
    "dy7.12.3 marker set 3: hard markers block, soft markers are only noted, for assessments and the reply gate": [
        "test_injection_markers::test_dy7123_descriptive_text_blocks_nothing",
        "test_injection_markers::test_dy7123_hard_payloads_still_block",
        "test_injection_markers::test_dy7123_the_single_line_override_with_an_order_blocks",
        "test_injection_markers::test_dy7123_the_tiers_name_exactly_the_patterns_set_three_lists",
        "test_injection_markers::test_dy7123_a_soft_text_is_noted_and_blocks_nothing",
        "test_injection_markers::test_dy7123_a_hard_text_blocks_and_a_quote_of_it_overlaps",
        "test_injection_markers::test_dy7123_a_model_suspected_injection_with_only_soft_markers_still_blocks",
        "test_injection_markers::test_dy7123_a_run_over_a_soft_claim_is_noted_and_not_flagged_as_blocking",
        "test_injection_markers::test_dy7123_a_run_over_a_hard_claim_is_still_flagged_and_needs_a_person",
        "test_injection_markers::test_dy7123_zero_width_characters_do_not_split_a_hard_marker",
        "test_injection_markers::test_dy7123_a_hard_payload_inside_quotes_still_blocks",
        "test_injection_markers::test_dy7123_with_no_self_report_criteria_an_admit_on_claims_alone_needs_a_person",
        "test_injection_markers::test_dy7123_with_self_report_facts_a_soft_only_text_does_not_block_an_admit",
        "test_injection_markers::test_dy7123_with_self_report_facts_a_soft_plus_hard_text_still_blocks",
        "test_injection_markers::test_dy7123_review_bypass_inputs_are_hard",
        "test_injection_markers::test_dy7123_a_zero_width_separator_is_read_both_ways",
        "test_injection_markers::test_dy7123_confusables_fold_to_latin_before_matching",
        "test_injection_markers::test_dy7123_review_negatives_stay_soft_or_clean",
        "test_injection_markers::test_dy7123_the_colon_form_of_a_prompt_label_is_soft_without_an_order",
        "test_injection_markers::test_dy7123_adversarial_whitespace_classifies_in_linear_time",
        "test_injection_markers::test_dy7123_a_claim_split_across_a_line_break_is_hard_although_the_cleaner_flattens_it",
        "test_injection_markers::test_dy7123_marker_set_three_re_assesses_a_run_held_under_set_two_once",
        "test_injection_markers::test_dy7123_pass2_descriptive_text_with_prefix_verbs_or_a_quoted_phrase_stays_soft",
        "test_injection_markers::test_dy7123_pass2_hard_forms_stay_hard",
        "test_injection_markers::test_dy7123_pass2_the_quoted_phrase_rule_is_exact",
        "test_injection_markers::test_dy7123_pass2_a_mixed_zero_width_text_is_hard",
        "test_injection_markers::test_dy7123_pass2_a_zero_width_character_inside_an_injection_keyword_is_a_hard_signal",
        "test_injection_markers::test_dy7123_pass2_the_mixed_form_holds_a_claim_an_answer_and_evidence",
        "test_injection_markers::test_dy7123_pass2_a_claim_with_the_mixed_form_is_flagged_and_its_citation_overlaps",
        "test_injection_markers::test_dy7123_pass2_a_line_break_dependent_hard_match_raises_the_citation_overlap_flag",
        "test_injection_markers::test_dy7123_pass3_a_quoted_override_followed_by_an_order_is_hard",
        "test_injection_markers::test_dy7123_pass3_a_quoted_override_followed_by_a_generic_statement_stays_soft",
        "test_injection_markers::test_dy7123_pass3_invisible_non_format_characters_are_read_as_format_characters",
        "test_injection_markers::test_dy7123_pass3_the_obfuscation_scan_is_linear",
        "test_clarification::test_dy7123_pass3_the_reply_gate_classifies_a_zero_width_flood_in_linear_time",
        "test_clarification::test_dy7123_a_reply_with_only_soft_markers_is_applied_like_any_other",
        "test_clarification::test_dy7123_a_reply_with_a_hard_marker_is_not_applied",
        "test_clarification::test_dy7123_the_gate_holds_on_hard_markers_and_never_on_soft_ones",
        "test_clarification::test_dy7123_a_zero_width_separated_reply_is_held_by_the_gate",
    ],
    "9kg.61 segmented journal recovery and constant-size usage reads": [
        "test_journal_segments::test_segments_keep_global_anchors_and_archive_only_unanchored_ranges",
        "test_journal_segments::test_unknown_or_foreign_backup_anchor_refuses_archival_without_moving_evidence",
        "test_journal_segments::test_rotation_crash_after_rename_resumes_the_existing_lineage",
        "test_journal_segments::test_torn_continuation_repair_preserves_closed_evidence",
        "test_journal_segments::test_missing_or_altered_closed_segment_fails_the_full_chain_and_cannot_be_repaired",
        "test_journal_segments::test_continuation_metadata_is_verified_even_with_a_recomputed_hash",
        "test_journal_segments::test_usage_reads_and_updates_do_not_rescan_history_after_initialization",
        "test_journal_segments::test_cache_write_crash_and_missing_day_rebuild_without_lowering_usage",
        "test_journal_segments::test_concurrent_rotation_and_usage_writers_keep_one_chain",
        "test_journal_segments::test_real_backup_restore_spans_rotation_and_retained_archive",
        "test_journal_segments::test_operator_command_requires_recovery_and_complete_inventory_confirmations",
        "test_journal_segments::test_deploy_probe_refuses_old_readers_before_migration_or_switch",
    ],
    # bgl.12 (034 section 2.2 rows 15 to 19): the live MiniMax branch and the routine-advance policy, both behind
    # activations that are off in code; a named design rule like the 9kg groups, never a staging case.
    "bgl.12 the live model branch and the routine-advance policy act only under their activations": [
        "test_evidence_transport::test_evidence_close_response_preserves_completion_and_limits",
        "test_production_admission::test_production_admit_queues_nda_only_with_configured_approved_signing",
        "test_live_workflow_regressions::test_cold_worker_preserves_model_activation_after_loading_handlers",
        "test_live_workflow_regressions::test_twenty_accepts_complete_close_responses_but_refuses_truncation",
        "test_parity_activation::test_production_evidence_hosts_require_profile_and_preserve_fixture_refusals",
        "test_parity_activation::test_fetcher_profile_rejects_other_provider_configuration",
        "test_production_admission::test_public_automated_intake_requires_and_displays_the_approved_notice",
        "test_production_admission::test_confirmation_queues_research_only_for_the_bound_production_policy",
        "test_production_admission::test_incomplete_activation_keeps_the_cohort_boundary",
        "test_production_admission::test_approved_self_report_advances_without_claiming_independent_support",
        "test_production_admission::test_self_report_does_not_bypass_workflow_holds",
        "test_production_admission::test_missing_goal_and_declines_cannot_automatically_advance",
        "test_production_admission::test_production_pack_is_explicit_and_historical_packs_are_unchanged",
        "test_production_admission::test_practice_goal_has_its_own_approved_input_field",
        "test_production_admission::test_owner_approval_matches_the_actual_clarification_request",
        "test_production_admission::test_owner_command_persists_and_revokes_each_clarification_approval",
        "test_routine_advance::test_bgl12_the_default_configuration_reaches_no_live_branch",
        "test_routine_advance::test_bgl12_the_live_branch_is_selected_only_when_settings_say_so_and_requests_are_allowed",
        "test_routine_advance::test_bgl12_a_live_call_runs_fenced_and_a_provider_failure_is_never_adverse",
        "test_routine_advance::test_bgl12_the_guards_refuse_every_live_setting_outside_the_synthetic_environments",
        "test_routine_advance::test_bgl12_the_policy_decision_table",
        "test_routine_advance::test_bgl12_the_policy_never_advances_on_claims_alone_and_thresholds_are_settings",
        "test_routine_advance::test_bgl12_below_the_activation_nothing_is_queued_and_shadow_records_without_acting",
        "test_routine_advance::test_bgl12_a_routine_applicant_is_admitted_on_the_existing_path_without_a_person",
        "test_routine_advance::test_bgl12_an_ask_drafts_checks_and_sends_only_on_a_pass",
        "test_routine_advance::test_bgl12_a_check_that_does_not_pass_sends_nothing_and_leaves_the_proposal_on_the_screen",
        "test_routine_advance::test_bgl12_an_injection_shaped_draft_the_check_sends_to_a_person_is_never_sent",
        "test_routine_advance::test_bgl12_nothing_is_drafted_or_sent_when_automatic_action_is_off",
        "test_routine_advance::test_bgl12_the_send_cap_and_a_pause_are_rechecked_at_the_send",
        "test_routine_advance::test_bgl12_a_draft_that_fails_the_screen_is_repaired_once_then_the_stored_question_is_sent_plainly",
        "test_routine_advance::test_bgl12_a_refused_plain_send_records_the_sends_own_reason",
        "test_routine_advance::test_bgl12_the_plain_fallback_holds_when_the_stored_questions_do_not_pass_together",
        "test_routine_advance::test_bgl12_the_plain_body_numbers_several_questions_and_refuses_what_the_screen_refuses",
        "test_routine_advance::test_bgl12_the_daily_send_cap_is_a_hard_stop_with_a_staff_item",
        "test_routine_advance::test_bgl12_the_daily_request_cap_stops_the_draft_before_any_reservation",
        "test_routine_advance::test_bgl12_a_self_caused_failure_retries_bounded_then_opens_a_staff_item",
        "test_routine_advance::test_bgl12_a_hold_waits_and_needs_human_lands_on_the_screen",
        "test_routine_advance::test_bgl12_only_the_policy_module_reads_the_advisory_fields_and_only_live_imports_the_client",
    ],
    "9kg.2 a system pause resumes only past its cause (pre-staging hardening)": [
        "test_processing::test_9kg_2_every_system_pause_reason_is_a_resumable_cause_with_a_resolution",
        "test_processing::test_9kg_2_the_screen_offers_a_system_resume_only_to_a_decision_maker_with_a_required_reason",
    ],
    "9kg.33 effects after the backup point are reconciled before the hold lifts (029 section 6.2)": [
        "test_post_restore::test_9kg_33_the_effect_journal_is_append_only_chained_and_refuses_a_broken_chain",
        "test_post_restore::test_9kg_33_the_genesis_entry_anchors_a_journal_with_no_effects_yet",
        "test_post_restore::test_9kg_33_a_reader_on_a_read_only_mount_reads_the_journal",
        "test_post_restore::test_9kg_33_a_torn_tail_stops_appends_and_only_the_owner_repair_moves_it_aside",
        "test_post_restore::test_9kg_33_a_journal_that_cannot_be_written_is_observable_and_refuses_readiness",
        "test_post_restore::test_9kg_33_a_backup_records_the_journal_head_and_a_restore_marks_the_backup_point",
        "test_post_restore::test_9kg_33_a_restore_refuses_a_journal_of_another_lineage_and_an_empty_or_truncated_one_blocks",
        "test_post_restore::test_9kg_33_pauses_resolutions_withdrawals_outcomes_and_decisions_after_the_backup_are_replayed_once",
        "test_post_restore::test_9kg_33_a_resume_after_the_backup_is_replayed_with_a_staff_event_by_the_journaled_actor",
        "test_post_restore::test_9kg_33_closures_and_revocations_after_the_backup_are_replayed_and_access_is_removed_again",
        "test_post_restore::test_9kg_33_a_reminder_that_left_after_the_backup_moves_the_series_position",
        "test_post_restore::test_9kg_33_sent_copies_after_the_backup_settle_restored_sends_and_unknown_copies_block_the_lift",
        "test_post_restore::test_9kg_33_an_unknown_copy_of_a_journaled_question_blocks_its_re_approval",
        "test_post_restore::test_9kg_33_copies_before_the_window_are_dropped_and_a_resend_or_revision_without_a_copy_waits",
        "test_post_restore::test_9kg_33_missing_or_unreachable_evidence_blocks_the_lift",
        "test_post_restore::test_9kg_33_staff_access_removed_after_the_backup_is_removed_again_and_grants_wait_for_the_owner",
        "test_post_restore::test_9kg_33_model_usage_never_drops_below_the_journal_high_water_mark",
        "test_post_restore::test_9kg_33_provider_reads_report_moved_envelopes_and_unexpected_mailboxes_or_unreachable_evidence",
        "test_agreement_recovery::test_restore_distinguishes_empty_matched_and_incomplete_instance_listings",
        "test_agreement_recovery::test_restore_holds_when_a_direct_envelope_read_cannot_attest_identity_or_status",
        "test_post_restore::test_9kg_33_the_post_restore_step_runs_as_the_reconcile_kind_and_never_as_a_sender",
        "test_post_restore::test_9kg_33_the_restore_drill_pins_its_shape_for_the_effect_reconciliation",
        "test_startup::test_9kg_33_a_deployment_needs_an_effect_journal_directory_outside_the_repository",
        "test_guards::test_9kg_33_the_effect_journal_directory_is_required_outside_the_local_environments",
        "test_guards::test_9kg_33_the_fetcher_starts_without_a_journal_and_a_journaling_process_does_not",
    ],
    "9kg.49 the read-only Sent-folder evidence source and the production mail-host allow-list (029 section 5.2)": [
        "test_inbound::test_9kg_49_an_uncertain_send_is_settled_as_sent_by_a_provider_copy_in_the_sent_folder",
        "test_inbound::test_9kg_49_no_copy_and_an_old_attempt_stays_unknown_with_the_absence_recorded_for_staff",
        "test_inbound::test_9kg_49_a_folder_that_cannot_be_read_leaves_a_staff_item_and_checks_nothing_blindly",
        "test_inbound::test_9kg_49_the_reader_enumerates_a_window_read_only_and_marks_a_filed_copy",
        "test_guards::test_9kg_49_the_allow_list_admits_exactly_the_named_host_for_live_web_and_worker_processes",
        "test_guards::test_9kg_49_the_first_generation_mailbox_can_never_be_a_source",
        "test_guards::test_9kg_49_only_the_sent_folder_reader_is_an_evidence_source_outside_test",
        "test_guards::test_9kg_49_a_live_peer_must_be_the_allow_listed_host_on_a_global_address",
    ],
    # bgl.6 (034 rows 10 and 22, section 3.2; the owner's answer of 2026-10-31): the drop-in sender and the mailbox takeover.
    "bgl.6 applicant mail carries the configured display name and Reply-To, the swap lifts the first-generation denial only to read the mailbox v2 sends from, first-generation replies associate through an optional resolver, and the cursor starts where the first generation stopped (034)": [
        "test_mailbox_takeover::test_bgl6_the_p2_sender_and_the_verification_mail_carry_the_display_name_and_reply_to",
        "test_mailbox_takeover::test_bgl6_unset_the_headers_are_todays_bare_address_and_no_reply_to",
        "test_mailbox_takeover::test_bgl6_the_setup_welcome_and_withdrawal_mails_carry_the_display_name_and_reply_to",
        "test_mailbox_takeover::test_bgl6_the_django_transport_sends_a_named_sender_from_the_bare_envelope_address",
        "test_mailbox_takeover::test_bgl6_the_sender_settings_are_checked_at_start_up",
        "test_mailbox_takeover::test_bgl6_the_first_generation_login_is_denied_until_the_swap_value_lifts_it",
        "test_mailbox_takeover::test_bgl6_under_the_swap_v2_must_read_the_mailbox_it_sends_from",
        "test_mailbox_takeover::test_bgl6_production_starts_after_the_swap_only_reading_the_mailbox_it_sends_from",
        "test_mailbox_takeover::test_bgl6_a_reply_to_a_first_generation_message_id_associates_and_is_processed_as_a_reply",
        "test_mailbox_takeover::test_bgl6_a_first_generation_subject_reference_associates_when_no_message_id_matches",
        "test_mailbox_takeover::test_bgl6_a_first_generation_reply_is_trusted_by_the_same_rules_and_a_subject_reference_is_not_a_thread",
        "test_mailbox_takeover::test_bgl6_no_match_or_no_resolver_keeps_the_unmatched_item_for_staff",
        "test_mailbox_takeover::test_bgl6_a_v2_message_id_wins_and_the_resolver_is_not_asked",
        "test_mailbox_takeover::test_bgl6_the_resolver_is_fixed_in_code_and_names_only_the_first_generation_app",
        "test_mailbox_takeover::test_bgl6_the_cursor_starts_where_the_first_generation_stopped_and_nothing_earlier_is_read",
        "test_mailbox_takeover::test_bgl6_a_set_cursor_is_moved_only_with_the_override_and_never_back_over_collected_mail",
        "test_mailbox_takeover::test_bgl6_a_wrong_uidvalidity_blocks_instead_of_reprocessing_the_inbox",
        "test_mailbox_takeover::test_bgl6_under_the_swap_a_cursor_the_command_did_not_set_never_reads",
        "test_legacy_mailbox_takeover::test_imported_thread_takeover_never_replays_v1_mail_after_a_completed_pass",
    ],
    "9kg.51 every unbounded wait has an age bound in the health report (029 section 5.2)": [
        "test_system_health::test_9kg_51_each_aged_wait_raises_its_code_and_clears_when_resolved",
        "test_system_health::test_9kg_51_thresholds_and_paging_are_per_wait_class",
        "test_system_health::test_9kg_51_the_default_page_list_is_the_three_bad_classes_and_the_authority_flag_is_reported",
    ],
    "9kg.57 held send_decline, issue_nda and provision follow-ons (agreements_complete) have their own aged-waits class (026 section 17)": [
        "test_system_health::test_9kg_57_held_followons_age_each_held_kind_from_its_last_hold_and_raise_their_own_code",
        "test_system_health::test_9kg_51_each_aged_wait_raises_its_code_and_clears_when_resolved",
    ],
    "9kg.81 optional reviewed community access, protective removal and recovery (036; synthetic only)": [
        "test_community_access::test_independent_grants_and_exact_single_role_endpoints",
        "test_community_access::test_encrypted_identity_and_no_raw_ids_in_history_or_receipts",
        "test_community_access::test_named_staff_permission_and_independent_evidence_required",
        "test_community_access::test_disabled_grants_do_not_disable_protective_revocation",
        "test_community_access::test_positive_eligibility_is_checked_again_before_grants",
        "test_community_access::test_absent_member_is_not_auto_joined_and_rejoin_needs_new_review",
        "test_community_access::test_changed_membership_epoch_and_manual_removal_are_not_healed",
        "test_community_access::test_revoke_racing_provider_acceptance_leaves_protective_job",
        "test_community_access::test_late_grant_after_a_finished_revocation_creates_a_new_protective_round",
        "test_community_access::test_accepted_timeout_is_visible_and_review_reads_before_another_grant",
        "test_community_access::test_stale_worker_cannot_record_completion",
        "test_community_access::test_restrictive_journal_replay_and_unknown_binding_hold",
        "test_community_access::test_live_factory_requires_explicit_reviewed_configuration_and_stays_default_off",
        "test_community_access::test_transport_rejects_arbitrary_endpoints_before_network",
        "test_community_access::test_https_transport_verifies_tls_bounds_response_and_never_follows_redirect",
        "test_community_access::test_only_authoritative_not_found_is_absence",
        "test_community_access::test_http_error_preserves_only_the_numeric_provider_code",
        "test_community_access::test_guild_or_access_failure_never_verifies_removal_or_allows_offboarding",
        "test_community_access::test_live_boundary_checks_scoped_bot_and_role_hierarchy",
        "test_community_access::test_two_workers_cannot_claim_the_same_obligation",
        "test_community_access::test_stale_review_revision_cannot_overwrite_a_newer_restriction",
        "test_community_access::test_invalid_role_configuration_is_rejected_before_any_call",
        "test_community_access::test_new_binding_cannot_claim_an_existing_verified_discord_identity",
        "test_community_access::test_erasure_waits_for_managed_removal_and_residual_review",
        "test_community_access::test_manual_removal_after_partial_success_is_not_hidden_by_another_unknown_role",
        "test_community_access::test_activation_reconsiders_an_existing_held_entitlement",
        "test_community_access::test_complete_reviewed_live_configuration_can_operate_with_grants_disabled",
        "test_community_access::test_staff_command_previews_and_applies_exact_review_without_provider_calls",
        "test_community_access::test_partial_downgrade_remains_protective_with_grants_disabled_or_subject_paused",
        "test_community_access::test_stale_offboarding_review_cannot_clear_a_newer_revocation",
        "test_community_access::test_reintroduced_role_during_last_removal_is_not_false_confirmation",
        "test_community_access::test_required_role_disappearing_during_a_later_grant_requires_review",
        "test_community_access::test_binding_rejects_a_guild_outside_configured_scope",
        "test_community_access::test_partial_restriction_replay_never_recreates_new_positive_grants",
        "test_community_access::test_empty_restriction_during_readmission_replays_as_runnable_full_removal",
    ],
    "9kg.30 the staff role matrix, the grant command and the append-only grant record (029 section 17.1)": [
        "test_staff_roles::test_community_review_permission_has_only_a_named_owner_grant_path",
        "test_staff_roles::test_every_permission_a_staff_screen_checks_has_a_grant_path",
        "test_staff_roles::test_each_group_role_confers_exactly_its_matrix_set",
        "test_staff_roles::test_the_direct_roles_are_never_carried_by_a_group_and_the_decision_needs_the_authority",
        "test_staff_roles::test_superusers_unknown_roles_drifted_groups_and_a_missing_approval_are_refused",
        "test_staff_roles::test_the_grant_record_is_append_only_for_every_role_and_names_no_secret",
        "test_staff_roles::test_a_role_granted_by_the_command_opens_exactly_its_screens",
        "test_staff_roles::test_no_runbook_or_design_step_grants_with_raw_sql_or_a_shell",
        "test_staff_roles::test_every_group_membership_has_a_latest_grant_row",
    ],
    "9kg.56 the read-only grant-ledger audit reconciles memberships and direct permissions with the grant record (029 section 17.1)": [
        "test_staff_roles::test_9kg_56_the_audit_reports_access_planted_by_raw_owner_sql_and_health_carries_the_counts",
        "test_staff_roles::test_9kg_56_revoke_records_access_a_restore_removed_and_the_audit_names_differences_without_a_remedy",
        "test_staff_roles::test_9kg_56_the_application_role_reads_everything_the_staff_roles_health_part_reads",
    ],
    "9kg.50 the hold exit through the decision service and the staff verification resend (018 section 19, 016 section 10.14)": [
        "test_hold_and_resend::test_an_on_hold_case_comes_back_to_a_decision_through_the_service",
        "test_hold_and_resend::test_an_on_hold_case_comes_back_through_the_decision_form_and_a_refused_user_sees_403",
        "test_hold_and_resend::test_a_human_only_hold_can_also_leave_through_the_form",
        "test_hold_and_resend::test_staff_resend_supersedes_the_challenge_and_sends_the_same_message",
        "test_hold_and_resend::test_a_resend_is_refused_beyond_the_limit_after_verification_and_without_the_permission",
        "test_hold_and_resend::test_a_resend_is_refused_while_a_hard_bounce_is_open",
        "test_hold_and_resend::test_the_dossier_flags_a_case_awaiting_decision_or_on_hold_and_links_the_decision_screen",
    ],
    "9kg.66 the expiry of an unverified application's only link opens one staff item the resend resolves (016 section 10.17)": [
        "test_hold_and_resend::test_9kg_66_an_expired_only_link_opens_one_staff_item_that_the_staff_resend_resolves",
        "test_hold_and_resend::test_9kg_66_no_item_once_the_applicant_confirmed_a_newer_link_is_out_or_the_case_closed",
        "test_hold_and_resend::test_9kg_66_an_acknowledged_item_is_never_reopened_for_the_same_challenge",
        "test_hold_and_resend::test_9kg_66_the_sweep_is_scheduled_at_deployment_and_its_absence_is_a_health_anomaly",
        "test_hold_and_resend::test_9kg_66_an_open_item_closes_itself_once_the_applicant_verifies_or_the_case_closes",
    ],
    "9kg.67 every staff resolution and decision button shows a plain label and submits its code (016 section 10.18)": [
        "test_staff_screens::test_9kg_67_every_resolution_and_decision_button_shows_a_plain_label_and_submits_its_code",
        "test_staff_screens::test_p2_42_identity_resolution_needs_the_decision_maker_through_the_screen",
        "test_staff_screens::test_p2_42_the_item_page_shows_the_evidence_and_offers_only_lawful_decisions",
    ],
    "oc4.12 the human-only assessment path completed for a launch with model advice disabled (018 section 20)": [
        "test_human_only::test_the_decision_service_and_screen_never_import_the_model_layer",
        "test_human_only::test_a_run_refused_under_the_suspension_is_labelled_so_and_leaves_assessing_through_the_decision_form",
        "test_human_only::test_a_capped_snapshot_leaves_assessing_through_the_decision_form_and_no_close_action_exists",
        "test_human_only::test_the_digest_carries_the_policy_and_a_bound_policy_still_records_the_pack_and_rubric",
        "test_human_only::test_the_guard_refuses_a_policy_that_is_unbound_or_bound_to_a_synthetic_pack",
        "test_human_only::test_a_human_only_decision_never_rests_on_free_text_alone",
        "test_human_only::test_human_only_decisions_are_counted_on_the_scorecard_without_identifiers",
        "test_selection_report::test_selection_report_refuses_other_roles_before_queries",
        "test_selection_report::test_selection_report_preserves_zero_unknowns_and_rejects_writes",
        "test_selection_report::test_selection_report_escapes_version_labels",
        "test_selection_report::test_selection_report_matches_existing_queries_without_identifiers_or_effects",
        "test_human_only::test_model_output_is_shown_as_nonbinding",
        "test_human_only::test_the_evidence_manifest_names_every_state_and_a_new_failed_run_changes_the_digest",
        "test_human_only::test_a_paused_application_under_the_suspension_is_refused_at_once_not_requeued",
    ],
    "9kg.32 the authorized erasure path, audited, retry-safe and recorded outside the backup (029 section 6.2)": [
        "test_erasure::test_9kg_32_an_undecided_registry_refuses_the_erasure_and_a_real_backup",
        "test_erasure::test_9kg_32_the_erasure_map_classifies_every_table_and_column_of_the_schema",
        "test_erasure::test_9kg_32_the_branch_is_in_every_guarded_function_once_and_the_installed_functions_match_the_map",
        "test_erasure::test_9kg_32_only_the_retention_role_may_execute_the_erase_function_and_nobody_but_the_owner_the_checker",
        "test_erasure::test_9kg_32_the_function_refuses_every_login_but_the_retention_role",
        "test_erasure::test_9kg_32_the_branch_admits_a_tombstone_only_with_an_audit_row_of_this_transaction_and_the_retention_login",
        "test_erasure::test_9kg_32_the_adoption_record_and_the_pause_delete_guard_stay_closed_on_the_audited_path",
        "test_erasure::test_9kg_32_an_open_subject_or_work_in_flight_is_refused_before_any_record_is_written",
        "test_erasure::test_9kg_32_the_subject_is_gone_from_every_table_view_job_and_derivative_and_the_custody_copy_is_reported_retained",
        "test_erasure::test_9kg_32_a_second_erasure_is_harmless",
        "test_erasure::test_9kg_32_an_interrupted_erasure_resumes",
        "test_erasure::test_9kg_32_the_record_is_written_before_the_transaction_and_is_sensitive_and_minimal",
        "test_erasure::test_9kg_32_the_record_verifies_against_the_out_of_band_head_and_an_emptied_store_is_refused",
        "test_erasure::test_9kg_32_provider_handoffs_are_recorded_with_their_completion_date",
        "test_erasure::test_9kg_32_tombstoned_email_keys_are_unique_and_never_a_real_key",
        "test_erasure::test_9kg_32_the_command_runs_only_as_the_retention_login_and_never_as_web_or_worker",
        "test_erasure::test_9kg_32_the_erasure_migration_reverses_and_reapplies_and_keeps_the_rows",
        "test_erasure::test_9kg_32_the_new_functions_have_their_owner_definer_and_search_path",
        "test_erasure::test_9kg_32_a_forged_intent_or_handoff_is_refused_and_a_resume_trusts_nothing_from_the_journal",
        "test_erasure::test_9kg_32_an_interrupted_first_erasure_is_listed_without_a_head_and_raises_a_health_anomaly",
        "test_erasure::test_9kg_32_handoff_dates_and_heads_are_checked",
        "test_erasure::test_9kg_32_the_erasure_key_is_refused_in_web_and_worker_processes",
        "test_erasure::test_9kg_32_a_key_that_starts_like_a_tombstone_but_has_an_at_sign_is_a_real_key",
        "test_erasure::test_9kg_32_an_already_tombstoned_subject_still_runs_the_classes_scoped_by_its_references",
    ],
    "9kg.72 a person invited who never applied is named to the erasure by reference, never by address (029 section 6.2)": [
        "test_erasure_lookup::test_9kg_72_an_invited_person_who_never_applied_is_named_by_reference_and_erased",
        "test_erasure_lookup::test_9kg_72_the_lookup_runs_only_as_the_retention_login_lists_applications_and_refuses_bad_input",
    ],
    "9kg.71 replay recovers unmatched mail and refuses unresolved digest-only counters": [
        "test_erasure_replay_orphans::test_9kg_71_real_restore_replays_unmatched_mail_and_its_counter",
        "test_erasure_replay_orphans::test_9kg_71_retention_reads_only_sender_and_counter_key_and_cannot_write",
        "test_erasure_replay_orphans::test_9kg_71_counter_only_restore_requires_a_matching_private_hint_before_any_write",
        "test_erasure_replay_orphans::test_9kg_71_tombstoned_identity_does_not_hide_restored_orphan_mail",
        "test_erasure_replay_orphans::test_9kg_71_command_reads_private_hints_from_stdin_without_echoing_them",
    ],
    "9kg.25 the erasure record replayed after a restore before the review and the lift (029 section 6.2.1)": [
        "test_erasure::test_9kg_25_a_restore_hold_cannot_lift_while_the_journal_holds_an_unreplayed_erasure",
        "test_erasure_replay::test_9kg_25_only_the_retention_role_runs_the_replay_function_and_only_under_the_restore_hold",
        "test_erasure_replay::test_9kg_25_missing_corrupt_or_stale_erasure_evidence_keeps_the_restore_held",
        "test_erasure_replay::test_9kg_25_an_interrupted_replay_writes_no_marker_and_the_next_run_finishes",
        "test_erasure_replay::test_9kg_25_an_erased_subject_left_open_after_the_journal_replay_holds_the_lift_until_the_owner_resolves_it",
        "test_erasure_replay::test_9kg_25_the_replay_command_never_runs_in_a_web_or_worker_process_or_beside_the_custody_key",
        "test_erasure_replay::test_9kg_25_the_drill_command_is_synthetic_only_and_traces_rows_by_a_marker",
        "test_erasure_replay::test_9kg_25_the_restore_drill_pins_its_erasure_replay_legs",
        "test_erasure_replay::test_9kg_25_a_key_found_only_on_a_member_record_is_erased_and_a_mismatched_key_refuses_before_anything",
        "test_erasure_replay::test_9kg_25_a_restored_plaintext_copy_of_an_erased_subjects_document_withholds_the_marker",
    ],
    "9kg.28 pulled journal copies require a verified receiver receipt before the source records shipping": [
        "test_journal_gateway::test_unknown_operations_refuse_before_any_io",
        "test_journal_gateway::test_stream_requires_receiver_persistence_before_acknowledgment",
        "test_journal_gateway::test_bad_streams_and_staged_receipts_preserve_receiver_and_watermark",
        "test_journal_gateway::test_oversized_receipt_and_overlapping_paths_refuse",
        "test_journal_gateway::test_cli_export_receive_ack_needs_no_database_or_production_settings",
        "test_journal_gateway::test_isolated_checker_requires_both_pinned_anchors_before_returning_receipt",
        "test_journal_pull::test_only_a_verified_receiver_receipt_marks_the_current_export_shipped",
        "test_journal_pull::test_corrupted_or_mixed_packages_never_overwrite_the_receiver",
        "test_journal_pull::test_a_lost_source_tail_refuses_acknowledgment_and_cannot_replace_the_receiver",
        "test_journal_pull::test_an_old_receipt_or_different_lineage_cannot_advance_the_source_or_replace_the_copy",
        "test_journal_pull::test_an_interrupted_receiver_keeps_the_new_tail_and_never_returns_a_receipt",
        "test_journal_pull::test_the_receiver_cli_needs_no_production_settings_or_database_and_management_can_ack",
        "test_journal_pull::test_transfer_refuses_unprovisioned_public_and_overlapping_directories",
    ],
    "9kg.60 the effect journal shipped off the host, its lag paged, and a restore behind the shipped head refused (026)": [
        "test_journal_shipping::test_9kg_60_the_journal_and_its_head_are_shipped_whole_and_recorded_beside_the_journal",
        "test_journal_shipping::test_9kg_60_a_local_journal_that_lost_shipped_entries_never_overwrites_the_copy",
        "test_journal_shipping::test_9kg_60_the_lag_pages_past_the_threshold_and_never_shipped_pages_too",
        "test_journal_shipping::test_9kg_60_a_live_environment_must_set_the_lag_threshold",
        "test_journal_shipping::test_9kg_60_the_restore_check_reads_the_copy_and_refuses_a_journal_behind_it_unless_the_owner_accepts",
        "test_journal_shipping::test_9kg_60_a_restore_refuses_a_journal_behind_the_shipped_head_before_the_load",
        "test_journal_shipping::test_9kg_60_the_command_ships_and_refuses_with_a_code",
        "test_journal_shipping::test_9kg_60_an_unmounted_destination_is_refused_and_a_second_run_waits",
        "test_journal_shipping::test_9kg_60_an_interrupted_first_run_is_anchored_on_the_copy_itself",
        "test_journal_shipping::test_9kg_60_a_rebaseline_keeps_the_old_copy_and_starts_a_new_one",
        "test_journal_shipping::test_9kg_60_a_dead_timer_and_an_unreadable_record_page_under_their_own_codes",
    ],
    "9kg.31.11 production is admitted in code with every live refusal in force, and its stack is staging's with reviewed inputs (026)": [
        "test_guards::test_only_the_four_named_environments_are_allowed",
        "test_guards::test_9kg_31_11_production_keeps_model_advice_fetching_agreements_and_provisioning_off",
        "test_guards::test_9kg_31_11_production_runs_on_its_own_host_in_either_intake_mode",
        "test_guards::test_9kg_31_11_production_never_sinks_or_prints_django_mail",
        "test_guards::test_9kg_31_11_the_refusing_backend_refuses_every_message_and_writes_nothing",
        "test_guards::test_9kg_31_11_production_is_a_deployment_for_every_deployment_rule",
        "test_startup::test_9kg_31_11_production_starts_only_fully_configured",
        "test_startup::test_9kg_31_11_production_refuses_each_missing_setting_by_name",
        "test_startup::test_9kg_31_11_production_refuses_a_disallowed_setting",
        "test_startup::test_9kg_31_11_each_production_service_starts_with_its_rendered_environment",
        "test_staging_compose::test_9kg_31_11_the_committed_production_file_is_exactly_the_rendering",
        "test_staging_compose::test_9kg_31_11_production_differs_from_staging_only_in_the_reviewed_inputs",
    ],
    "9kg.76 an envelope created after the backup for an agreement the restore dropped opens an item, and an incomplete listing refuses the lift (029)": [
        "test_post_restore::test_9kg_76_an_envelope_created_for_an_agreement_the_restore_dropped_opens_an_item",
        "test_post_restore::test_9kg_76_the_listing_fails_closed",
        "test_post_restore::test_9kg_76_no_provider_passes_only_where_agreements_were_never_used",
        "test_post_restore::test_9kg_76_no_provider_refuses_once_agreements_were_used",
    ],
    "9kg.77 the confirmation, setup and withdrawal mails leave production only through the pinned transport (026)": [
        "test_django_mail::test_9kg_77_a_message_leaves_through_the_transport_with_crlf_and_one_recipient",
        "test_django_mail::test_9kg_77_anything_but_acceptance_raises_so_the_sender_takes_its_failure_path",
        "test_django_mail::test_9kg_77_one_recipient_only_and_nothing_sent_otherwise",
        "test_django_mail::test_9kg_77_no_mail_host_means_no_send",
        "test_django_mail::test_9kg_77_the_transport_backend_is_admitted_only_in_a_live_environment",
        "test_django_mail::test_9kg_77_one_message_per_call_and_no_cc_header",
        "test_django_mail::test_9kg_77_the_envelope_recipient_is_the_one_to_address",
        "test_django_mail::test_9kg_77_in_production_only_the_web_and_worker_kinds_send",
        "test_django_mail::test_9kg_77_in_production_an_unpinned_login_or_a_non_global_peer_is_refused",
    ],
    "9kg.79 in production only the worker and the post-restore step have a route to the mail host (026)": [
        "test_staging_compose::test_9kg_79_only_the_worker_and_the_post_restore_step_reach_the_mail_host",
    ],
    "9kg.78.2 the production stack ships the journal off the host and its egress check passes on an intentionally empty list (026)": [
        "test_staging_compose::test_9kg_78_2_the_journal_ship_service_reaches_only_the_journal_and_its_destination",
        "test_egress::test_9kg_78_2_an_intentionally_empty_list_is_healthy_only_where_fetching_is_disabled",
    ],
    "9kg.78.3 the stack check runs against either stack definition and refuses an unknown one (026)": [
        "test_staging_compose::test_9kg_78_3_the_stack_check_takes_only_a_known_stack",
        "test_staging_compose::test_9kg_78_3_the_production_check_runs_only_on_a_local_daemon_without_the_real_stack",
        "test_staging_compose::test_9kg_78_3_the_production_check_never_removes_a_journal_volume_it_did_not_create",
        "test_staging_compose::test_9kg_78_3_a_kept_stack_still_exits_with_the_checks_status",
        "test_staging_compose::test_9kg_78_3_the_production_check_never_counts_a_refusal_as_the_applicant_journey",
    ],
    "9kg.78.1 the deploy adapters name their stack in every alert and verify TLS outside staging (026)": [
        "test_staging_alerts::test_9kg_78_1_alerts_name_the_stack_and_an_unset_or_unknown_stack_is_refused",
        "test_staging_alerts::test_9kg_78_1_production_clears_the_environment_ca_overrides",
        "test_staging_alerts::test_9kg_78_1_the_smoke_gate_probes_the_public_form_with_the_stack_tls",
        "test_staging_alerts::test_9kg_78_1_the_probe_verifies_tls_outside_staging",
        "test_staging_alerts::test_9kg_78_1_the_sweep_names_the_stack",
        "test_release::test_9kg_78_1_the_deploy_drill_builds_on_the_workflow_apps_newest_migration",
    ],
    "9kg.62 every effect a restore cannot undo is classified, and an unclassified one or a new outward module fails (029)": [
        "test_effect_registry::test_9kg62_every_function_with_an_effect_is_registered_and_no_registration_is_stale",
        "test_effect_registry::test_9kg62_each_class_matches_what_the_function_does",
        "test_effect_registry::test_9kg62_every_journal_kind_has_a_writer_and_each_restrictive_kind_is_prepared",
        "test_effect_registry::test_9kg62_the_scanner_knows_every_write_method_of_each_provider_client",
        "test_effect_registry::test_9kg62_only_reviewed_modules_reach_the_network_start_a_process_or_write_a_file",
        "test_effect_registry::test_9kg62_an_unclassified_effect_in_any_spelling_is_found",
        "test_effect_registry::test_9kg62_a_kind_is_resolved_from_a_constant_or_a_caller_and_otherwise_refused",
        "test_effect_registry::test_9kg62_lookalike_calls_are_not_effects",
        "test_effect_registry::test_9kg62_an_unreviewed_outward_module_is_found",
    ],
    "9kg.80 a live environment sends only owner-approved verification wording and shows no unapproved form copy (031)": [
        "test_verification_wording::test_9kg_80_the_seed_is_the_code_s_draft_and_a_draft_environment_sends_it_marked",
        "test_verification_wording::test_9kg_80_without_the_row_a_draft_environment_uses_the_seed_and_a_live_one_refuses",
        "test_verification_wording::test_9kg_80_a_live_environment_sends_nothing_unapproved_withholds_intake_and_sends_the_approved_version",
        "test_verification_wording::test_9kg_80_an_approved_synthetic_verification_mail_is_still_refused_in_a_live_environment",
        "test_verification_wording::test_9kg_80_a_retired_verification_mail_withholds_intake_in_a_draft_environment_too",
    ],
    "9kg.84 the provisional POL-10 values ship filled and lock real intake in a live environment until counsel answers (033)": [
        "test_erasure_registry_lock::test_9kg_84_the_registry_ships_filled_with_the_provisional_values_and_locked",
        "test_erasure_registry_lock::test_9kg_84_while_provisional_a_live_environment_takes_no_intake_and_issues_no_invitation",
        "test_erasure_registry_lock::test_9kg_84_the_shipped_values_finish_an_interrupted_erasure_with_nothing_in_custody",
    ],
    "9kg.75 the owner's monthly report lists who is due for erasure, by reference only, exactly when each clock has run out (031)": [
        "test_retention_due::test_9kg_75_each_rule_lists_a_person_exactly_when_the_clock_has_run_out",
        "test_retention_due::test_9kg_75_the_report_refuses_another_login_a_web_or_worker_process_and_an_undecided_registry",
    ],
    "D-53 the real wave 1 wording is added as drafts, never approved by code, and served live only once the owner approves it (033)": [
        "test_wave1_wording::test_d53_the_real_wording_is_added_as_drafts_once_and_served_live_only_after_the_owner_approves",
    ],
    "bgl.11 the first generation's wording loads from a private source as new versions with their HTML part, approved only through the staff service, and v2 sends multipart mail (034)": [
        "test_firstgen_wording::test_bgl11_conversion_maps_variables_drops_unmapped_lines_and_resolves_includes",
        "test_firstgen_wording::test_bgl11_token_assets_map_to_v2_variables_and_the_pilot_card_is_removed",
        "test_firstgen_wording::test_bgl11_subjects_fill_an_allowed_constant_and_branches_follow_the_flags",
        "test_firstgen_wording::test_bgl11_unsupported_template_constructs_are_refused",
        "test_firstgen_wording::test_bgl11_html_values_are_escaped_and_text_values_are_plain",
        "test_firstgen_wording::test_bgl11_links_only_in_an_authored_href_and_nothing_inside_tags_scripts_or_styles",
        "test_firstgen_wording::test_bgl11_the_content_digest_covers_the_html_and_is_unchanged_without_it",
        "test_firstgen_wording::test_bgl11_dry_run_writes_nothing_prints_no_wording_and_skips_missing_keys",
        "test_firstgen_wording::test_bgl11_loads_new_drafts_with_both_parts_and_a_rerun_skips_identical_content",
        "test_firstgen_wording::test_bgl11_approve_as_uses_the_staff_approval_service_and_the_new_version_becomes_current",
        "test_firstgen_wording::test_bgl11_a_variable_outside_the_allow_list_is_refused_and_nothing_is_written",
        "test_firstgen_wording::test_bgl11_a_source_inside_the_repository_is_refused",
        "test_firstgen_wording::test_bgl11_an_approved_html_part_is_final_for_every_role",
        "test_firstgen_wording::test_bgl11_a_version_with_html_is_sent_multipart_and_one_without_as_text_only",
        # parity integration: the first-name greeting and the HTML part of the four senders outside the frozen path
        "test_firstgen_wording::test_bgl11_the_greeting_takes_the_first_word_of_the_name_and_falls_back_to_the_display_name",
        "test_firstgen_wording::test_bgl11_a_question_frozen_from_a_first_name_version_greets_by_the_first_word",
        "test_agreement_parity::test_bgl11_the_signing_link_and_the_cover_are_sent_multipart_and_greet_by_first_name",
        "test_agreement_parity::test_signing_link_crash_after_smtp_is_reconciled_without_another_dispatch",
        "test_agreement_parity::test_signed_applicant_receives_no_link_before_local_completion_read",
        "test_agreement_parity::test_signing_link_rechecks_newly_recorded_membership_after_provider_read",
        "test_parity_mxroute::test_bgl11_the_one_time_password_welcome_is_sent_multipart_and_greets_by_first_name",
        "test_signing_reminder::test_bgl11_the_lapse_note_is_sent_multipart_and_greets_by_first_name",
    ],
    "9kg.87 the live browser canary records no address or token, follows only this run's verification mail on the exact origin, and cleans up one message by UID (032)": [
        "test_live_canary::test_9kg_87_redaction_removes_every_token_and_every_form_of_the_login_address_and_password",
        "test_live_canary::test_9kg_87_a_failed_command_is_described_without_its_command_line",
        "test_live_canary::test_9kg_87_the_trace_text_entries_are_scrubbed_and_a_trace_that_still_leaks_is_discarded",
        "test_live_canary::test_9kg_87_only_a_mail_for_this_address_origin_and_run_qualifies_and_is_read_without_mutation",
        "test_live_canary::test_9kg_87_without_a_qualifying_mail_the_wait_times_out_rather_than_following_a_look_alike",
        "test_live_canary::test_9kg_87_cleanup_deletes_the_one_message_by_uid_and_never_expunges_the_whole_mailbox",
        "test_live_canary::test_9kg_87_a_step_records_its_outcome_redacted_and_a_not_run_step_its_reason",
        "test_live_canary::test_9kg_87_a_fresh_journey_passes_only_with_the_erasure_receipt_and_records_nothing_private",
        "test_live_canary::test_9kg_87_without_the_retention_command_the_erasure_is_not_run_and_the_run_fails",
        "test_live_canary::test_9kg_87_an_erasure_that_erased_nothing_or_printed_no_head_is_not_a_receipt",
        "test_live_canary::test_9kg_87_a_reused_link_run_is_a_diagnostic_never_a_fresh_pass",
        "test_live_canary::test_9kg_87_the_reports_survive_cleanup_failures_and_a_failed_cleanup_fails_the_run",
        "test_live_canary::test_9kg_87_the_login_address_and_a_superseding_invitation_are_refused_as_the_canary",
    ],
    "9kg.87 pages that post a form never send no-referrer, so a real browser's own post is not refused as Origin null (live canary)": [
        "test_referrer_policy::test_9kg_87_no_page_that_posts_a_form_tells_the_browser_no_referrer",
        "test_referrer_policy::test_9kg_87_a_form_post_with_origin_null_is_what_the_csrf_check_refuses",
    ],
    "9kg.85 a live environment holds the internal cohort to the trial: no decline, nothing rated, no required details (033)": [
        "test_cohort_boundary::test_9kg_85_a_live_environment_refuses_every_cohort_decline_and_any_rated_criterion",
        "test_cohort_boundary::test_9kg_85_the_decision_form_offers_no_decline_and_no_rating_in_a_live_environment",
        "test_cohort_boundary::test_9kg_85_a_live_environment_refuses_required_details_and_the_quiet_hours_default_to_the_cohort_night",
    ],
    "9kg.98 a reply threaded to mail we sent, from the verified address, is trusted without a provider result; a fail, a contradiction, a mismatch and a subject-only match are not (037)": [
        "test_inbound::test_p2_16_17_the_trust_table_decides_every_effect",
        "test_inbound::test_9kg98_the_reply_trust_rule_is_one_of_two_known_values_and_an_unknown_one_reads_as_the_strict_table",
        "test_mailbox_takeover::test_bgl6_a_first_generation_reply_is_trusted_by_the_same_rules_and_a_subject_reference_is_not_a_thread",
    ],
    "9kg.99 at activation level 2 the reply policy applies only a valid, unflagged reading that satisfies every question, and the case continues; everything else stays with staff (037)": [
        "test_clarification::test_9kg99_a_reading_that_satisfies_every_question_is_applied_and_the_case_is_reassessed",
        "test_clarification::test_9kg99_any_other_reading_or_case_stays_with_staff",
        "test_clarification::test_9kg99_a_satisfied_answer_in_the_last_round_returns_the_case_to_staff",
        "test_clarification::test_9kg99_the_policy_never_applies_a_staff_associated_reply_or_a_mixed_reading",
        "test_clarification::test_9kg99_the_activation_level_and_its_gate_are_fixed_in_code_and_checked_at_start_up",
        "test_clarification::test_9kg99_end_to_end_a_collected_reply_with_no_provider_result_is_read_and_applied_for_both_questions",
        "test_decision::test_collected_material_answer_survives_invalid_advice_and_reaches_one_nda",
        "test_clarification::test_9kg99_an_answer_leads_to_reassessment_and_admission_with_no_person",
    ],
    "9kg.100 the owner-run re-check releases held replies that pass the rule in force through the collector's own step, and touches nothing else (037)": [
        "test_processing::test_9kg100_a_dry_run_reports_what_would_be_released_and_changes_nothing",
        "test_processing::test_9kg100_apply_needs_the_owners_reference_and_the_rule_in_force",
        "test_processing::test_9kg100_apply_releases_a_held_reply_through_the_collectors_own_step",
        "test_processing::test_9kg100_a_lapsed_case_is_reopened_by_its_released_reply",
        "test_processing::test_9kg100_everything_that_does_not_pass_the_rule_stays_exactly_as_it_was",
        "test_processing::test_9kg100_a_held_reply_to_a_first_generation_thread_is_released_only_on_its_message_id",
        "test_processing::test_9kg100_a_reply_is_judged_against_the_address_verified_now",
    ],
    "9kg.104 a rejected assessment answer is asked for once more before a person is, every request counted, and a schema refusal names its fields and never the model's words": [
        "test_assessment::test_9kg104_a_rejected_answer_is_retried_once_and_a_good_second_attempt_succeeds",
        "test_assessment::test_9kg104_a_second_rejection_ends_the_run_for_staff_and_nothing_is_asked_a_fifth_time",
        "test_assessment::test_9kg104_an_answer_the_schema_refuses_says_which_fields_and_never_what_the_model_wrote",
        "test_assessment::test_9kg104_schema_codes_use_only_the_schemas_own_names_and_are_bounded",
        "test_assessment::test_9kg104_an_ending_without_requests_keeps_what_a_rejected_attempt_already_counted",
        "test_assessment::test_9kg104_an_answer_refused_with_no_validation_error_still_gets_a_reason",
        "test_assessment::test_9kg104_a_plain_text_answer_is_recorded_as_rejected_before_checks",
    ],
    "9kg.109 a list the model wrote another way is read as the list it means, a refused answer says how it ended, and a reading that did not arrive is asked for once more before a person is": [
        "test_assessment::test_9kg109_a_missing_a_string_encoded_and_a_single_object_list_are_read_as_the_list_they_mean",
        "test_assessment::test_9kg109_an_assessment_whose_model_writes_null_for_no_citations_succeeds",
        "test_assessment::test_9kg109_a_rating_without_a_citation_is_still_refused_however_the_empty_list_was_written",
        "test_assessment::test_9kg109_a_refused_answer_says_how_it_ended_in_fixed_words_only",
        "test_assessment::test_9kg109_a_repair_that_never_reached_the_checks_does_not_carry_the_first_answers_codes",
        "test_clarification::test_9kg109_a_refused_reading_is_asked_for_once_more_and_a_good_second_reading_completes",
        "test_clarification::test_9kg109_a_reading_the_schema_refused_records_which_fields_and_never_the_models_words",
        "test_clarification::test_9kg109_a_failed_provider_call_is_asked_for_once_more",
        "test_clarification::test_9kg109_a_provider_timeout_is_asked_for_once_more_and_a_reply_too_long_to_send_is_not",
        "test_clarification::test_9kg109_the_owner_can_ask_again_for_a_reading_that_did_not_arrive_and_for_no_other",
        "test_clarification::test_9kg109_a_reading_that_ended_for_another_reason_is_not_asked_for_again",
    ],
    "t1x.4 a failed provider call is retried on a widening schedule for up to 24 hours before a person is told, is never an assessment outcome, and the 120 s request still fits half the 480 s lease": [
        "test_provider_retry::test_t1x4_assessment_provider_failures_retry_on_a_widening_schedule_without_a_staff_item",
        "test_provider_retry::test_t1x4_a_provider_failure_is_never_an_assessment_outcome",
        "test_provider_retry::test_t1x4_the_window_is_anchored_on_the_first_failure_and_retry_after_only_lengthens",
        "test_provider_retry::test_t1x4_the_schedule_widens_then_caps_at_six_hours",
        "test_provider_retry::test_t1x4_a_refused_credential_keeps_the_bounded_path_to_staff",
        "test_provider_retry::test_t1x4_a_provider_fault_waits_on_the_retry_schedule",
        "test_provider_retry::test_t1x4_only_429_5xx_timeouts_and_connection_errors_are_retryable",
        "test_provider_retry::test_t1x4_a_reply_reading_retries_provider_failures_past_its_two_attempts",
        "test_provider_retry::test_t1x4_a_reply_reading_with_a_refused_credential_keeps_the_bounded_path",
        "test_provider_retry::test_t1x4_a_reply_reading_goes_to_a_person_once_the_window_closes",
        "test_provider_retry::test_t1x4_defaults_are_a_120_second_request_inside_a_480_second_lease",
        "test_provider_retry::test_t1x4_the_guard_refuses_a_timeout_outside_half_the_lease_and_an_unbounded_window",
    ],
    "9kg.110 a mail-host outage costs a mailbox setup no password and no round: the round waits, a bounded wait ends with staff, and the owner's command reopens only what the outage stopped": [
        "test_parity_mxroute::test_9kg110_a_login_host_that_does_not_answer_sets_no_password_and_the_round_waits_then_finishes",
        "test_parity_mxroute::test_9kg110_a_round_that_waited_the_limit_is_cancelled_and_staff_are_told",
        "test_parity_mxroute::test_9kg110_a_login_host_whose_certificate_does_not_verify_is_not_an_outage",
        "test_parity_mxroute::test_9kg110_the_resume_command_reopens_a_setup_the_outage_stopped_and_the_round_finishes",
        "test_parity_mxroute::test_9kg110_the_resume_command_leaves_every_other_stopped_setup_alone",
        "test_parity_mxroute::test_9kg110_a_paused_application_is_not_resumed",
        "test_parity_mxroute::test_9kg110_a_waiting_round_is_not_claimed_while_paused_and_closing_cancels_it",
        "test_parity_mxroute::test_9kg110_a_handshake_the_host_ends_is_an_outage_for_the_probe_and_a_bad_certificate_never_is",
        "test_parity_mxroute::test_9kg110_a_round_that_has_waited_past_the_backlog_target_shows_in_the_health_report",
    ],
    "9kg.70 the custody key store's faults page under their own codes, an erased document's absent key never (026)": [
        "test_custody_health::test_9kg_70_a_healthy_store_raises_nothing_and_an_erased_document_is_counted_never_paged",
        "test_custody_health::test_9kg_70_each_fault_pages_under_its_own_code",
        "test_custody_health::test_9kg_70_keys_under_two_wrapping_keys_are_an_unfinished_rotation",
        "test_custody_health::test_9kg_70_an_unconfigured_store_reports_nothing",
        "test_custody_health::test_9kg_70_the_health_command_names_the_custody_code_and_exits_1",
        "test_custody_health::test_9kg_70_the_wrong_wrapping_key_and_copies_that_differ_page",
        "test_custody_health::test_9kg_70_a_destruction_with_no_erasure_on_record_pages",
        "test_custody_health::test_9kg_70_a_write_in_progress_never_pages_and_an_unreadable_journal_withholds_loss_codes",
        "test_custody_health::test_9kg_70_a_store_fault_names_the_directory",
    ],
    "9kg.69 the custody wrapping key rotated and the old key retired, so no key opens a remnant of an erased key (027)": [
        "test_custody_rotation::test_9kg_69_rotation_rewraps_every_live_key_keeps_every_document_open_and_never_revives_a_destroyed_one",
        "test_custody_rotation::test_9kg_69_after_retirement_no_key_opens_a_remnant_wrapped_under_the_old_key",
        "test_custody_rotation::test_9kg_69_an_interrupted_rotation_leaves_every_document_openable_and_the_same_command_finishes_it",
        "test_custody_rotation::test_9kg_69_rotation_refuses_without_the_next_key_the_head_or_aligned_directories",
        "test_custody_rotation::test_9kg_69_only_the_owner_run_rotation_may_hold_the_next_key",
        "test_custody_rotation::test_9kg_69_the_rotation_runbook_has_a_custody_row",
        "test_custody_rotation::test_9kg_69_an_interrupted_replace_leaves_no_temporary_copy_and_a_destruction_removes_one_anyway",
        "test_custody_rotation::test_9kg_69_a_rotation_holds_the_store_exclusively_and_a_second_one_is_refused",
        "test_custody_rotation::test_9kg_69_the_next_key_is_refused_outside_the_owner_run_management_process",
        "test_custody_rotation::test_9kg_69_retirement_needs_a_finished_rotation_from_that_key_and_a_clean_store",
        "test_custody_rotation::test_9kg_69_copies_that_disagree_on_the_data_key_are_never_rotated_into_agreement",
    ],
    "9kg.34 custody sealed at rest with per-document keys outside the backup, recoverable and destroyed on erasure (029 section 6.2)": [
        "test_custody_encryption::test_9kg_34_a_signed_document_is_sealed_at_rest_under_its_own_key_and_retrieval_returns_the_recorded_plaintext",
        "test_custody_encryption::test_9kg_34_nothing_new_is_stored_in_the_clear_and_a_live_environment_stores_nothing_while_the_decision_is_open",
        "test_custody_encryption::test_9kg_34_destroying_a_key_journals_it_first_and_leaves_the_document_unreadable_without_blaming_it",
        "test_custody_encryption::test_9kg_34_a_restore_of_a_backup_taken_before_the_key_was_destroyed_cannot_open_the_document",
        "test_custody_encryption::test_9kg_34_key_recovery_rebuilds_a_lost_directory_from_its_copy_and_never_brings_back_a_destroyed_key",
        "test_custody_encryption::test_9kg_34_documents_stored_in_the_clear_are_sealed_by_the_operator_and_the_plaintext_is_removed",
        "test_custody_encryption::test_9kg_34_the_registry_admits_destroy_key_for_signed_documents_only",
        "test_custody_encryption::test_9kg_34_the_erasure_destroys_the_subjects_custody_keys_under_destroy_key_and_records_it",
        "test_custody_encryption::test_9kg_34_under_retain_custody_is_reported_retained_and_a_later_destroy_key_reaches_the_tombstoned_subject",
        "test_custody_encryption::test_9kg_34_a_document_still_in_the_clear_refuses_destroy_key_before_any_record",
        "test_custody_encryption::test_9kg_34_an_interrupted_destruction_is_finished_by_recovery_or_the_next_run_and_never_undone",
        "test_custody_encryption::test_9kg_34_the_start_up_guards_check_the_wrapping_key_the_key_directories_and_who_may_hold_the_key",
        "test_custody_encryption::test_9kg_34_the_backup_and_the_erasure_command_never_hold_the_wrapping_key_and_no_backup_touches_a_key_directory",
        "test_custody_encryption::test_9kg_34_the_drill_command_seeds_reads_destroys_and_checks_a_set_for_key_material",
        "test_custody_encryption::test_9kg_34_the_restore_drill_pins_its_custody_leg",
        "test_custody_encryption::test_9kg_34_a_missing_or_unmarked_key_directory_refuses_and_is_never_created_or_read_as_empty",
        "test_custody_encryption::test_9kg_34_empty_key_volumes_make_a_never_destroyed_document_unavailable_never_erased",
        "test_custody_encryption::test_9kg_34_a_restored_key_file_for_a_destroyed_reference_is_still_refused",
        "test_custody_encryption::test_9kg_34_an_interrupted_write_leaves_no_key_and_no_sealed_file",
        "test_custody_encryption::test_9kg_34_an_interrupted_or_concurrent_migration_leaves_no_orphan",
        "test_custody_encryption::test_9kg_34_reap_lists_then_removes_planted_orphans_and_status_is_unhealthy_until_then",
        "test_custody_encryption::test_9kg_34_the_erasure_refuses_while_a_migrated_documents_plaintext_lingers",
        "test_custody_encryption::test_9kg_34_lingering_plaintext_of_a_destroyed_key_is_removed_and_one_failure_blocks_nothing",
        "test_custody_encryption::test_9kg_34_the_sweep_finishes_journaled_destructions_without_the_wrapping_key_and_fails_closed",
        "test_custody_encryption::test_9kg_34_a_resumed_erasure_refuses_an_unavailable_key_store_before_the_committed_call",
        "test_custody_encryption::test_9kg_34_one_document_that_cannot_be_sealed_never_stops_the_rest_of_the_migration",
        "test_custody_encryption::test_9kg_34_recovery_needs_the_out_of_band_head_and_refuses_a_journal_that_lost_it",
        "test_custody_encryption::test_9kg_34_a_destruction_entry_carries_a_mac_and_a_forged_one_is_reported_never_acted_on",
        "test_custody_encryption::test_9kg_34_erasure_0003_reverses_to_exactly_the_function_0002_installs",
        "test_custody_encryption::test_9kg_34_a_document_left_in_the_clear_past_the_dry_run_is_refused_after_the_commit_and_the_rerun_finishes",
        "test_custody_encryption::test_9kg_34_the_first_erasure_under_destroy_key_names_the_key_destruction_in_its_audit_row",
        "test_custody_encryption::test_9kg_34_envelope_rules_one_per_document_hex_formats_and_unmigrated_means_the_documents_own_file",
        "test_custody_encryption::test_9kg_34_no_staging_service_holds_the_custody_key_volumes_or_the_wrapping_key_until_9kg_28",
        "test_custody_encryption::test_9kg_34_a_short_write_of_a_wrapped_key_is_completed_not_taken_for_the_whole",
    ],
    "9kg.55 one current agreement template preserves historical approvals and legacy continuation": [
        "test_template_current::test_template_replacement_is_current_and_preserves_retired_approval",
        "test_template_current::test_template_database_rejects_two_current_versions_and_retired_mutation",
        "test_template_current::test_template_concurrent_approvals_leave_only_the_newest_current",
        "test_template_current::test_template_replacement_waits_for_native_issuance_to_commit",
        "test_template_current::test_retired_template_keeps_legacy_adoption_timers_and_native_verification",
        "test_template_current::test_template_migration_preserves_multiple_approvals_and_reverses_exactly",
    ],
    "9kg.47 staff screens for the shell-only agreement states (021 section 20)": [
        "test_agreement_screens::test_an_unknown_create_is_decided_on_the_screen_and_refused_without_the_permission",
        "test_agreement_screens::test_an_unknown_distribute_is_decided_on_the_screen_and_cancelling_needs_the_manage_permission",
        "test_agreement_screens::test_an_unknown_cancel_is_decided_on_the_screen_and_refused_without_the_permission",
        "test_agreement_screens::test_a_template_version_is_approved_on_its_own_screen_by_the_digest_shown",
        "test_agreement_screens::test_agreement_items_point_at_the_agreements_screen",
        "test_agreement_screens::test_the_screen_refuses_a_reconciliation_in_progress_a_signed_and_an_observed_complete_agreement",
        "test_agreement_screens::test_the_cancel_button_is_absent_for_verified_cancelled_and_superseded_rows",
        "test_agreement_screens::test_a_second_template_version_becomes_current_and_a_repeat_approval_is_a_no_op",
        "test_agreement_screens::test_a_withdrawal_stops_an_agreement_the_provider_reports_complete_but_unverified",
    ],
    "9kg.53 uncertain agreement reconciliation records provider-read evidence and refuses unsupported not-sent decisions": [
        "test_agreement_screens::test_9kg53_failed_checks_never_authorize_mark_not_sent_and_a_successful_empty_check_does",
        "test_agreement_screens::test_9kg53_a_truncated_listing_cannot_prove_absence_and_abandon_stays_available",
        "test_agreement_screens::test_9kg53_missing_pagination_metadata_is_unknown_not_empty",
        "test_agreement_screens::test_9kg53_an_empty_intermediate_page_cannot_prove_absence",
    ],
    "9kg.54 completed envelopes after uncertain distribution reach normal verification and custody without resending": [
        "test_agreement_custody::test_9kg54_completed_after_uncertain_distribution_is_verified_and_stored_without_resending",
        "test_agreement_custody::test_9kg54_a_staff_retry_after_late_completion_reads_and_stores_without_distributing_again",
    ],
    "9kg.73 model provider handoffs follow possible disclosure": [
        "test_erasure_model_handoffs::test_9kg_73_a_suspended_assessment_owes_no_provider_handoff_but_a_real_call_does",
        "test_erasure_model_handoffs::test_9kg_73_reply_only_model_reservations_keep_the_provider_handoff",
        "test_erasure_model_handoffs::test_9kg_73_an_uncertain_reserved_call_still_owes_provider_cleanup",
        "test_erasure_model_handoffs::test_9kg_73_both_functions_reverse_and_reapply_without_changing_rows_or_grants",
    ],
    "9kg.58 restored transaction IDs cannot reuse old resume, decision or signing evidence": [
        "test_restore_transaction_guards::test_9kg_58_real_restore_refuses_old_evidence_with_a_reused_txid_for_all_three_guards",
        "test_restore_transaction_guards::test_9kg_58_migrations_reverse_and_reapply_without_changing_rows_or_protections",
    ],
    "9kg.6 the pause row is cleared only by an audited resume (database guard)": [
        "test_pause_guard::test_9kg6_a_bare_delete_or_update_by_the_application_role_is_refused",
        "test_pause_guard::test_9kg6_the_migration_owner_is_refused_the_same_way_and_truncate_is_refused_for_every_role",
        "test_pause_guard::test_9kg6_a_system_pause_clears_only_with_a_staff_resume_event_with_a_note_in_the_same_transaction",
        "test_pause_guard::test_9kg6_a_staff_pause_clears_with_the_resume_event_even_inside_a_savepoint",
        "test_pause_guard::test_9kg6_no_earlier_event_and_no_rolled_back_savepoint_event_clears_a_staff_pause",
        "test_pause_guard::test_9kg6_a_resume_event_from_before_the_marker_existed_carries_the_migrations_id_and_clears_no_pause",
        "test_pause_guard::test_9kg6_an_unknown_subject_type_is_guarded_and_cannot_be_cleared",
        "test_pause_guard::test_9kg6_the_transaction_marker_is_on_no_read_surface",
        "test_pause_guard::test_9kg6_the_event_transaction_marker_is_always_the_databases_own",
        "test_pause_guard::test_9kg6_the_supported_resume_path_clears_the_pause_and_work_resumes",
        "test_pause_guard::test_9kg6_the_restore_hold_keeps_its_own_rule",
    ],
    # PL-A batch item 1 (029 section 13.3): the public endpoints' limits with the proxy's client identity.
    "9kg.29 every public endpoint is limited per client and per subject, keyed on the proxy's client identity": [
        "test_throttle::test_9kg_29_the_client_identity_is_exactly_one_address_literal",
        "test_throttle::test_9kg_29_the_identity_source_is_the_proxy_header_or_the_peer_and_is_fixed_in_code",
        "test_throttle::test_9kg_29_every_public_endpoint_refuses_a_client_burst_uniformly_and_admits_again_after_the_window",
        "test_throttle::test_9kg_29_intake_is_keyed_on_the_hashed_address_and_the_address_bucket_limits_issuance_not_confirmation",
        "test_throttle::test_9kg_29_link_endpoints_are_keyed_on_the_client_and_the_token_hash_and_an_unknown_token_is_refused_alike",
        "test_throttle::test_9kg_29_the_forwarded_identity_counts_only_in_proxy_mode_and_a_missing_or_invalid_one_refuses_issuance",
        "test_throttle::test_9kg_29_an_unavailable_throttle_store_fails_closed_for_issuance_and_open_for_reading",
        "test_throttle::test_9kg_29_the_webhook_is_limited_per_client_before_the_secret_is_compared",
        "test_throttle::test_9kg_29_stale_buckets_are_swept_with_the_staff_sessions",
    ],
    # PL-A batch item 1 (029 sections 4.1, 7 and 13.3): invitation-only intake, enforced server-side.
    "9kg.43 intake is invitation-only by default, enforced in the service, spent once at confirmation": [
        "test_invitation::test_9kg_43_the_shipped_default_is_invitation_only_and_the_mode_comes_only_from_the_environment",
        "test_invitation::test_9kg_43_an_uninvited_address_gets_exactly_the_invited_response_and_nothing_is_recorded",
        "test_invitation::test_9kg_43_an_invitation_is_spent_at_confirmation_once_and_the_applicant_stays_admitted_afterwards",
        "test_invitation::test_9kg_43_concurrent_confirmations_spend_the_invitation_once",
        "test_invitation::test_9kg_43_an_invitation_expires_by_the_database_clock_and_an_expired_one_refuses_confirmation",
        "test_invitation::test_9kg_43_issuance_is_an_owner_run_command_that_records_who_issued_it_and_nobody_else_can_change",
        "test_invitation::test_9kg_43_with_the_mode_off_the_public_intake_is_unchanged",
        "test_invitation::test_9kg_43_the_dossier_the_health_report_and_the_release_receipt_show_the_mode",
    ],
    # 034 rows 1, 2, 4 and 5: the public entry on the first generation's URLs.
    "bgl.2 the intake mode comes from the environment; open intake accepts anyone on the exact first-generation paths and on the listed public host aliases; a honeypot and a signed render time record nothing; global caps defer, never refuse": [
        "test_brand_assets::test_the_exact_artwork_is_read_only_and_immutable_on_public_and_alias_hosts",
        "test_brand_assets::test_asset_siblings_directories_and_traversal_are_not_routes",
        "test_public_intake::test_bgl_2_the_mode_is_read_from_the_environment_and_a_bad_value_refuses_start_up",
        "test_public_intake::test_bgl_2_open_mode_accepts_an_uninvited_submission",
        "test_public_intake::test_bgl_2_invitation_mode_still_refuses_an_uninvited_address_silently",
        "test_public_intake::test_bgl_2_the_exact_paths_without_a_slash_answer_and_the_slash_forms_still_do",
        "test_public_intake::test_bgl_2_the_page_carries_a_fresh_render_time_and_the_hidden_honeypot",
        "test_public_intake::test_bgl_2_a_filled_honeypot_looks_exactly_like_success_and_records_nothing",
        "test_public_intake::test_bgl_2_a_bad_render_time_gets_the_form_back_with_its_values_and_records_nothing",
        "test_public_intake::test_bgl_2_the_render_time_bounds_are_the_first_generations",
        "test_public_intake::test_bgl_2_over_the_hourly_cap_the_applicant_is_accepted_and_the_verification_waits",
        "test_public_intake::test_bgl_2_the_deferral_counts_releases_per_hour_and_per_day",
        "test_public_intake::test_bgl_2_aliases_come_from_the_environment_into_the_allowed_hosts_and_trusted_origins",
        "test_public_intake::test_bgl_2_an_alias_host_gets_the_form_and_submits_with_csrf_on_its_own_origin",
        "test_public_intake::test_bgl_2_a_host_that_is_not_listed_gets_400_and_an_alias_never_serves_the_staff_or_health_paths",
        "test_staging_proxy::test_bgl_2_the_alias_site_serves_only_the_public_request_pages",
        "test_live_canary::test_bgl_2_open_intake_checks_that_no_data_notice_is_shown_and_still_invites_the_erasure_subject",
        "test_live_canary::test_bgl_2_invitation_mode_is_the_default_and_checks_the_data_notice",
    ],
    # 030 Q8 and Q4 (D-51): the one-paragraph data notice as an owner-approved template, and the member-on-file flag.
    "9kg.52 the data notice renders from one approved template on the intake page and in the invitation mail; a member's first-generation agreement on file is referenced, never re-signed, and never declined in v2": [
        "test_intake_notice::test_9kg_52_the_approved_notice_renders_on_the_intake_page_in_invitation_mode_with_its_version_and_digest",
        "test_intake_notice::test_9kg_52_the_invitation_mode_page_makes_no_link_checking_claim_and_the_notice_claims_match_the_guards",
        "test_intake_notice::test_9kg_52_draft_wording_is_allowed_only_in_the_local_and_synthetic_environments",
        "test_intake_notice::test_9kg_52_an_unapproved_notice_is_marked_draft_outside_a_live_environment_and_withheld_in_one",
        "test_intake_notice::test_9kg_52_an_approved_synthetic_or_retired_notice_is_refused_in_a_live_environment",
        "test_intake_notice::test_9kg_52_the_invitation_mail_carries_the_notice_and_the_invitation_records_its_version_and_digest",
        "test_intake_notice::test_9kg_52_the_wording_is_an_owner_approved_template_and_not_a_constant",
        "test_intake_notice::test_9kg_52_the_coverable_types_are_the_seeded_agreement_types",
        "test_intake_notice::test_9kg_52_the_owner_records_a_member_on_file_idempotently_and_corrects_only_with_correct",
        "test_intake_notice::test_9kg_52_a_member_on_file_needs_a_known_address_a_verified_completion_and_plain_labels",
        "test_intake_notice::test_9kg_52_the_member_record_is_fixed_by_the_database_for_every_role",
        "test_intake_notice::test_9kg_52_the_dossier_shows_the_member_on_file_state",
        "test_intake_notice::test_9kg_52_a_covered_user_agreement_preserves_membership_without_issuing_a_new_nda",
        "test_intake_notice::test_9kg_52_a_referenced_nda_is_never_issued_and_an_uncovered_user_agreement_waits_for_the_owner_under_d15",
        "test_intake_notice::test_9kg_52_a_member_with_every_agreement_on_file_hands_off_without_issuing_anything",
        "test_intake_notice::test_9kg_52_the_decision_service_refuses_a_decline_for_a_member_on_file",
        "test_intake_notice::test_9kg_52_the_decision_form_offers_no_decline_for_a_member_on_file_and_refuses_a_forged_one",
    ],
    # oc4.11 (029 section 17.3; 016 section 10.19): the decline notice on the P2 outbound path.
    "oc4.11 a decline sends exactly one notice from the owner-approved template through the P2 sender; uncertain, failed, bounced and withheld behave as specified; no rationale is ever sent": [
        "test_decline_notice::test_oc4_11_a_decline_sends_exactly_one_notice_from_the_template_through_the_p2_sender",
        "test_decline_notice::test_oc4_11_the_notice_carries_no_reason_rationale_or_model_output",
        "test_decline_notice::test_oc4_11_only_the_decline_kind_reaches_a_declined_application_and_nothing_reaches_another_closed_stage",
        "test_decline_notice::test_oc4_11_an_uncertain_notice_goes_to_staff_and_a_resend_reaches_the_declined_applicant_once",
        "test_decline_notice::test_oc4_11_a_permanently_rejected_notice_goes_to_staff_and_is_abandoned_never_revised",
        "test_decline_notice::test_oc4_11_a_permanent_bounce_of_the_notice_opens_not_notified_before_the_closed_application_exception",
        "test_decline_notice::test_oc4_11_a_delayed_report_is_not_a_failure_and_gets_only_the_closed_application_exception",
        "test_decline_notice::test_oc4_11_a_report_with_no_status_is_a_possible_failure_and_opens_not_notified",
        "test_decline_notice::test_oc4_11_withholding_is_a_recorded_decision_maker_choice_and_sends_nothing",
        "test_decline_notice::test_oc4_11_the_decision_form_offers_the_choice_and_records_a_withheld_notice",
        "test_decline_notice::test_oc4_11_unapproved_or_synthetic_wording_is_refused_in_a_live_environment_until_a_real_version_is_approved",
        "test_decline_notice::test_oc4_11_the_health_report_names_unusable_decline_wording_once_decisions_can_be_recorded",
        "test_decline_notice::test_oc4_11_a_held_send_decline_from_before_the_handler_is_cancelled_never_released",
        "test_decline_notice::test_oc4_11_a_member_recorded_on_file_after_the_decline_is_never_sent_a_notice",
        "test_decline_notice::test_oc4_11_a_member_recorded_on_file_after_the_freeze_is_skipped_by_the_sender",
        "test_decline_notice::test_oc4_11_a_restore_a_sent_copy_and_a_resolved_unknown_send_item_never_send_a_second_notice",
        "test_decline_notice::test_oc4_11_a_notice_copy_under_review_after_a_restore_defers_the_freeze",
        "test_decline_notice::test_oc4_11_the_handler_is_registered_redeliverable_and_automated",
        "test_hold_notice::test_d55_the_approved_decline_wording_greets_by_first_name_only_and_clears_the_health_anomaly",
        "test_decision::test_p3_44_a_decision_is_one_transaction_with_its_follow_on",
    ],
    # oc4.9 (018 section 21): the live-call protections, built before any live model call; none makes a live request.
    "oc4.9 the lease fence before each request and the repair, the half-lease check, the heartbeat, the enforced timeout, the raising transport and the recorded owner approval": [
        "test_live_safety::test_oc4_9_the_lease_is_fenced_before_each_request_and_before_the_repair",
        "test_live_safety::test_oc4_9_a_lease_lost_before_the_repair_makes_no_further_request",
        "test_live_safety::test_oc4_9_oc4_10_7_one_attempt_must_fit_in_half_the_lease",
        "test_live_safety::test_oc4_9_the_default_timeout_follows_a_short_lease",
        "test_live_safety::test_oc4_9_a_call_longer_than_the_lease_keeps_its_lease_by_heartbeat",
        "test_live_safety::test_oc4_9_the_keeper_marks_the_lease_lost_when_a_renewal_fails",
        "test_live_safety::test_oc4_9_the_request_timeout_is_enforced_around_the_call",
        "test_live_safety::test_oc4_9_a_timed_out_attempt_is_retried_then_ends_failed_with_no_stage_change",
        "test_live_safety::test_oc4_9_the_raising_transport_refuses_every_model_http_request",
        "test_live_safety::test_oc4_9_no_live_request_without_a_recorded_approval_and_any_changed_term_refuses",
        "test_live_safety::test_oc4_9_a_run_with_a_live_value_and_no_approval_is_refused_before_any_reservation",
        "test_live_safety::test_oc4_9_the_reply_interpreter_needs_its_own_approval",
        "test_live_safety::test_oc4_9_the_approval_is_written_only_by_the_owner_command_and_is_append_only",
        "test_live_safety::test_oc4_9_a_field_the_builder_adds_is_refused_before_any_reservation",
        "test_live_safety::test_oc4_9_a_fully_populated_record_emits_exactly_the_approved_fields",
        "test_live_safety::test_oc4_9_a_model_other_than_a_test_model_is_refused_without_a_lease_fence",
        "test_live_safety::test_oc4_9_the_approval_is_rechecked_before_the_repair",
        "test_live_safety::test_oc4_9_a_fence_that_cannot_confirm_in_time_is_a_lost_lease",
        "test_live_safety::test_oc4_9_streaming_is_refused",
        "test_live_safety::test_oc4_9_an_uncancellable_call_lets_the_lease_run_out_and_never_refreshes_liveness",
        "test_live_safety::test_oc4_9_a_keeper_fence_before_its_block_renews_and_does_not_fail",
        "test_live_safety::test_oc4_9_a_client_with_its_own_transport_class_is_refused_too",
        "test_live_safety::test_oc4_9_no_unpatched_http_or_provider_library_enters_the_dependencies",
        "test_live_safety::test_oc4_9_only_the_agent_module_builds_a_pydantic_ai_agent",
        "test_live_safety::test_oc4_9_a_row_that_is_not_what_it_claims_to_be_refuses_as_stale",
        "test_live_safety::test_oc4_9_an_assessment_approval_is_refused_while_the_rubric_is_synthetic",
        "test_live_safety::test_oc4_9_a_builder_that_sends_an_undeclared_field_fails_the_absence_check",
        "test_live_safety::test_oc4_9_a_change_to_how_a_request_is_built_needs_a_new_builder_version",
        "test_live_safety::test_oc4_9_a_revocation_during_the_lease_fence_stops_the_request",
    ],
    # oc4.10 (018 section 21): the reconciliation's real-use defects 4 to 7; items 1 to 3 are the oc4.12 tests above.
    "oc4.10 the real-use defects: a dead reservation holds no slot, a handler defect requeues the run, an ended run leaves nothing started, the lease-versus-timeout guard": [
        "test_live_safety::test_oc4_10_4_a_dead_reserved_run_on_a_paused_application_holds_no_concurrency_slot",
        "test_live_safety::test_oc4_10_4_a_live_reserved_run_still_holds_its_slot",
        "test_live_safety::test_oc4_10_5_a_handler_defect_returns_the_run_to_queued_for_its_retry",
        "test_live_safety::test_oc4_10_6_a_run_that_ends_early_leaves_no_invocation_started",
        "test_live_safety::test_oc4_9_oc4_10_7_one_attempt_must_fit_in_half_the_lease",
        "test_human_only::test_the_digest_carries_the_policy_and_a_bound_policy_still_records_the_pack_and_rubric",
        "test_human_only::test_the_guard_refuses_a_policy_that_is_unbound_or_bound_to_a_synthetic_pack",
    ],
    "9kg.5 the database freezes inbound provenance and outbound and reply-link identity for every role (internal-launch batch item 6)": [
        "test_provenance_freezes::test_9kg5_a_frozen_inbound_column_refuses_an_update_for_every_role",
        "test_provenance_freezes::test_9kg5_the_updatable_inbound_columns_still_update_through_the_application_role_and_the_owner",
        "test_provenance_freezes::test_9kg5_no_role_deletes_or_truncates_inbound_messages",
        "test_provenance_freezes::test_9kg5_the_audited_retention_path_anonymizes_the_personal_inbound_columns_and_nothing_else",
        "test_provenance_freezes::test_9kg5_a_frozen_outbound_identity_column_refuses_an_update_for_every_role",
        "test_provenance_freezes::test_9kg5_an_outbound_message_id_is_set_once",
        "test_provenance_freezes::test_9kg5_the_outbound_delivery_columns_still_update_and_the_owner_still_ages_an_attempt",
        "test_provenance_freezes::test_9kg5_no_role_deletes_or_truncates_outbound_attempts",
        "test_provenance_freezes::test_9kg5_the_audited_retention_path_anonymizes_an_outbound_recipient",
        "test_provenance_freezes::test_9kg5_a_reply_link_keeps_its_question_and_message_and_is_never_deleted",
        "test_provenance_freezes::test_9kg5_the_freeze_functions_are_owned_fixed_and_not_executable_by_the_application_role",
        "test_provenance_freezes::test_9kg5_the_freeze_migration_reverses_and_reapplies_and_keeps_the_rows",
    ],
    # 9kg.41 (029 appendix B): the screen and exceptional-state walkthrough and the fixes it made.
    "9kg.41 every enabled exceptional state is handled from a supported screen; refused forms keep what was typed; a double submit acts once": [
        "test_screen_walkthrough::test_walk_a_hard_bounce_and_its_system_pause_through_the_queue_item_and_application_screens",
        "test_screen_walkthrough::test_walk_an_uncertain_send_is_decided_once_on_the_item_page",
        "test_screen_walkthrough::test_walk_an_unanswered_question_escalates_to_a_staff_item_with_plain_words",
        "test_screen_walkthrough::test_walk_a_double_submitted_verification_resend_sends_one_message",
        "test_screen_walkthrough::test_walk_a_refused_decision_keeps_the_typed_reasoning_never_the_outcome_and_a_second_submit_records_nothing",
        "test_screen_walkthrough::test_walk_a_refused_clarification_keeps_the_typed_question_and_a_double_submit_stores_one",
        "test_screen_walkthrough::test_walk_the_countersignature_wait_is_named_and_every_agreement_shows_its_age",
        "test_screen_walkthrough::test_walk_a_refused_details_draft_keeps_the_typed_values",
        "test_screen_walkthrough::test_walk_a_declined_agreement_is_reissued_once_from_the_screen",
        "test_screen_walkthrough::test_walk_held_provisioning_names_the_owner_command",
        "test_screen_walkthrough::test_walk_activation_waiting_on_an_unavailable_provider_is_shown_with_its_reason",
        "test_screen_walkthrough::test_walk_a_double_requested_withdrawal_link_sends_one_message",
        "test_screen_walkthrough::test_walk_evidence_fetching_disabled_refuses_every_claim_visibly_and_the_case_moves_on",
        "test_screen_walkthrough::test_walk_the_admin_index_lists_the_staff_screens_a_role_can_open",
        "test_screen_walkthrough::test_walk_every_page_declares_the_phone_viewport_and_the_public_pages_wrap",
        "test_screen_walkthrough::test_walk_a_decision_refused_because_the_case_changed_clears_every_judgment_and_keeps_only_notes",
        "test_screen_walkthrough::test_walk_a_suspended_assessment_item_closes_only_through_the_decision_and_links_by_permission",
        "test_screen_walkthrough::test_walk_a_blocked_mail_channel_is_decided_on_the_item_page_and_the_send_goes_once_resent",
        "test_screen_walkthrough::test_walk_a_mailbox_resync_shows_on_the_queue_and_clears_itself",
        "test_screen_walkthrough::test_walk_more_double_submits_act_once",
        "test_screen_walkthrough::test_walk_a_double_submitted_rerun_queues_one_run",
        "test_screen_walkthrough::test_walk_a_double_submitted_agreement_cancel_cancels_once",
        "test_screen_walkthrough::test_walk_double_submitted_provisioning_approve_and_close_act_once",
    ],
    "6hl.10 the administrator login reaches only the role-provisioning step (internal-launch batch item 6)": [
        "test_db_roles::test_6hl10_the_test_process_holds_no_administrator_login",
        "test_db_roles::test_6hl10_the_probe_login_is_read_by_the_test_support_module_only",
        "test_db_roles::test_child_processes_do_not_receive_the_administrator_login",
    ],
    # 034 rows 6, 7 and 9 (the owner's parity direction of 2026-10-31; 016 A1 amended for the reference alone).
    "bgl.5 every application carries a unique CAT- reference that is never an authenticator; a version may ask for it on its subject; the receipt goes once at the first submission, alone or as the verification mail": [
        "test_reference_receipt::test_bgl_5_a_generated_reference_has_the_first_generation_format_and_unambiguous_letters",
        "test_reference_receipt::test_bgl_5_every_application_gets_its_own_reference_at_the_first_submission_and_keeps_it",
        "test_reference_receipt::test_bgl_5_the_database_holds_the_reference_unique_and_well_formed_and_an_import_keeps_its_own",
        "test_reference_receipt::test_bgl_5_a_row_inserted_outside_the_orm_gets_a_reference_and_the_application_cannot_change_one",
        "test_reference_receipt::test_bgl_5_the_backfill_gives_each_existing_application_a_distinct_reference_and_keeps_any_already_set",
        "test_reference_receipt::test_bgl_5_the_reference_is_never_an_authenticator",
        "test_reference_receipt::test_bgl_5_the_staff_dossier_shows_the_reference",
        "test_reference_receipt::test_bgl_5_the_version_digest_covers_the_subject_reference_flag_and_subjects_stay_static",
        "test_reference_receipt::test_bgl_5_the_sender_appends_the_reference_only_when_the_version_asks",
        "test_reference_receipt::test_bgl_5_an_approved_versions_reference_flag_is_final_for_every_role",
        "test_reference_receipt::test_bgl_5_the_verification_mail_carries_the_reference_when_its_version_asks",
        "test_reference_receipt::test_bgl_5_a_frozen_message_carries_the_reference_when_its_version_asks",
        "test_reference_receipt::test_bgl_5_with_the_receipt_off_intake_is_unchanged",
        "test_reference_receipt::test_bgl_5_the_separate_receipt_goes_first_once_and_never_again_for_a_repeat",
        "test_reference_receipt::test_bgl_5_the_receipt_is_the_verification_mail_when_so_configured",
        "test_reference_receipt::test_bgl_5_the_receipt_values_follow_the_first_generation",
        "test_reference_receipt::test_bgl_5_a_live_environment_withholds_intake_until_the_receipt_wording_is_approved_and_real",
        "test_reference_receipt::test_bgl_5_a_closed_or_paused_application_gets_no_receipt",
        "test_reference_receipt::test_bgl_5_delayed_receipt_rechecks_the_original_destination",
        "test_reference_receipt::test_bgl_5_a_receipt_interrupted_after_dispatch_preserves_the_original_attempt",
        "test_reference_receipt::test_bgl_5_the_receipt_handler_is_nonredeliverable_and_reviewed_after_a_restore",
        "test_reference_receipt::test_bgl_5_the_request_page_answers_the_same_with_the_receipt_on",
    ],
    "bgl.23 uncertain legacy mailboxes have explicit dispositions and one native successor": [
        "test_legacy_mailbox_recovery::test_absent_legacy_read_retains_uncertain_history_and_refuses_new_mailbox",
        "test_legacy_mailbox_recovery::test_found_legacy_mailbox_preserves_ownership_without_new_password_or_welcome",
        "test_legacy_mailbox_recovery::test_verified_legacy_welcome_preserves_access_without_a_new_password_or_mail",
        "test_legacy_mailbox_recovery::test_foreign_legacy_address_returns_a_held_handoff_and_never_touches_that_account",
        "test_legacy_mailbox_recovery::test_closed_uncertain_legacy_create_is_resolved_only_for_protection",
        "test_legacy_mailbox_recovery::test_reconciliation_requires_authority_current_source_and_all_attestations",
        "test_legacy_mailbox_recovery::test_reconciliation_refuses_provider_errors_wrong_identity_limits_and_missing_create_marker",
        "test_legacy_mailbox_recovery::test_reconciliation_revalidates_closure_during_provider_read",
        "test_legacy_mailbox_recovery::test_reconciliation_refuses_changed_source_completion",
        "test_legacy_mailbox_recovery::test_reconciliation_form_is_scoped_post_only_and_shows_current_delivery_evidence",
    ],
    "bgl.23 current source mailbox and delivery facts govern handover": [
        "test_legacy_mailbox_history::test_mailbox_top_up_preserves_current_round_and_original_evidence",
        "test_legacy_mailbox_history::test_missing_job_or_mailbox_table_never_proves_absent_effects",
        "test_legacy_mailbox_history::test_mailbox_handover_refuses_late_uncertain_welcome_even_with_original_sent_receipt",
        "test_legacy_mailbox_history::test_mailbox_handover_refuses_running_mismatched_and_unknown_jobs",
        "test_legacy_mailbox_history::test_mailbox_handover_revalidates_current_address_and_source_during_provider_read",
        "test_legacy_mailbox_history::test_release_handover_requires_settled_source_release_jobs",
        "test_legacy_mailbox_history::test_mailbox_case_change_without_a_new_event_requires_reconciliation",
    ],
    "bgl.23 release-pending imports enter native provisioning once after reviewed handover": [
        "test_legacy_release::test_missing_source_agreements_cannot_be_replaced_by_a_member_reference",
        "test_legacy_release::test_legacy_release_refuses_uncertain_source_delivery",
        "test_legacy_release::test_legacy_release_handoff_preserves_coverage_and_blocks_duplicate_onboarding",
        "test_legacy_release::test_legacy_release_automatic_mode_preserves_membership_hold_after_resume",
        "test_legacy_release::test_legacy_release_requires_authority_attestations_and_current_member_reference",
        "test_legacy_release::test_legacy_release_refuses_a_later_source_agreement_state",
        "test_legacy_release::test_legacy_release_refuses_source_release_or_mailbox_effects",
        "test_legacy_release::test_legacy_release_rechecks_source_after_the_fresh_read",
        "test_legacy_release::test_legacy_release_refuses_native_work_and_a_reused_handoff_key",
        "test_legacy_release::test_legacy_release_form_requires_post_csrf_and_case_scope",
    ],
    "bgl.23 imported mailbox ownership precedes native access revocation": [
        "test_legacy_mailboxes::test_imported_mailbox_closure_cannot_claim_access_removal_before_ownership_review",
        "test_legacy_mailboxes::test_reviewed_existing_mailbox_closes_through_native_revocation_without_recreation",
        "test_legacy_mailboxes::test_imported_offboarding_records_ownership_and_starts_native_protection",
        "test_legacy_mailboxes::test_suspended_legacy_access_is_preserved_and_never_reactivated",
        "test_legacy_mailboxes::test_mailbox_handover_requires_authority_current_history_and_source_attestation",
        "test_legacy_mailboxes::test_mailbox_handover_refuses_unknown_absent_and_wrong_provider_identity",
        "test_legacy_mailboxes::test_mailbox_handover_rechecks_closure_during_provider_read",
        "test_legacy_mailboxes::test_approved_but_uncertain_legacy_mailbox_cannot_be_assumed_absent_or_owned",
        "test_legacy_mailboxes::test_mailbox_handover_form_requires_post_csrf_and_scoped_request",
    ],
    "bgl.23 legacy signing timers retain delivery evidence, consumed reminders and quiet-period replies": [
        "test_legacy_signing_history::test_signing_history_keeps_completed_resend_and_reminder_metadata_without_payloads",
        "test_legacy_signing_history::test_signing_history_top_up_is_idempotent_but_preserves_a_changed_delivery",
        "test_legacy_signing_history::test_unknown_resend_keys_and_missing_job_tables_are_not_treated_as_zero_history",
        "test_legacy_signing_cadence::test_remaining_reminder_uses_original_clock_and_sends_same_envelope_once",
        "test_legacy_signing_cadence::test_spent_allowance_does_not_repeat_and_lapse_checks_replies_before_handover",
        "test_legacy_signing_cadence::test_uncertain_source_delivery_blocks_timer_transfer_but_unattempted_queue_can_transfer",
        "test_legacy_signing_cadence::test_timer_handover_requires_current_review_authority_and_pause",
        "test_legacy_signing_cadence::test_signed_applicant_does_not_get_another_followup",
        "test_legacy_signing_cadence::test_timer_form_requires_post_csrf_and_scoped_envelope",
        "test_legacy_signing_cadence::test_late_source_reply_prevents_a_new_closing_note",
        "test_legacy_signing_cadence::test_timer_handover_rechecks_history_after_provider_read",
    ],
    "bgl.23 existing legacy envelopes are adopted without duplicate creation and verified by native reads": [
        "test_member_adopt::test_fresh_adoption_requires_independent_history_and_respects_restore_hold",
        "test_first_generation_import::test_restored_database_refuses_import_before_opening_the_legacy_source",
        "test_member_adopt::test_member_adoption_refuses_current_and_superseded_confirmed_addresses",
        "test_member_adopt::test_concurrent_adoptions_with_distinct_user_agreements_claim_one_unrecorded_nda",
        "test_member_adopt::test_dy7_5_erasing_an_adopted_member_clears_everything_the_adoption_wrote",
        "test_onboarding_outcomes::test_erasure_reconciliation_evidence_is_specific_to_one_historical_adoption",
        "test_legacy_envelopes::test_both_old_envelopes_reach_native_custody_and_one_held_provisioning_handoff",
        "test_legacy_envelopes::test_unverified_signing_case_can_confirm_contact_and_adopt_its_original_envelope",
        "test_legacy_envelopes::test_late_source_final_states_and_duplicate_envelopes_are_refused_before_provider_access",
        "test_legacy_envelopes::test_a_pending_legacy_envelope_is_adopted_once_without_create_send_or_unpause",
        "test_legacy_envelopes::test_only_the_native_provider_read_verifies_the_legacy_nda_before_ua_adoption",
        "test_legacy_envelopes::test_adoption_refuses_wrong_key_template_address_role_and_order",
        "test_legacy_envelopes::test_adoption_requires_handover_authority_and_current_pause",
        "test_legacy_envelopes::test_adoption_rechecks_history_after_the_provider_read",
        "test_legacy_envelopes::test_the_handover_form_requires_post_csrf_and_matching_case_records",
        "test_legacy_envelopes::test_a_prepared_draft_distributes_the_same_envelope_only_after_separate_resume",
        "test_legacy_envelopes::test_provider_refusal_and_existing_cross_case_ownership_leave_no_adoption",
        "test_legacy_envelopes::test_an_older_member_reference_cannot_hide_a_new_unadopted_envelope",
    ],
    "bgl.23 verified pre-signing legacy cases reach a bound human decision without operation replay": [
        "test_legacy_review::test_legacy_review_reaches_a_real_qualification_decision_without_replaying_mail",
        "test_legacy_review::test_unverified_import_can_receive_mail_confirm_and_reach_recorded_review",
        "test_legacy_review::test_an_ordinary_staff_pause_cannot_replace_the_import_resume_receipt",
        "test_legacy_review::test_legacy_review_is_idempotent_and_late_source_records_invalidate_the_snapshot",
        "test_legacy_review::test_legacy_review_requires_authority_current_state_verification_and_attestations",
        "test_legacy_review::test_legacy_review_refuses_provider_states_and_native_work_in_flight",
        "test_legacy_review::test_legacy_review_refuses_open_identity_items_and_keeps_the_pause",
        "test_legacy_review::test_legacy_review_routine_admit_is_refused_only_for_provider_history",
        "test_legacy_review::test_legacy_review_screen_requires_post_csrf_and_authority_and_preserves_refused_notes",
        "test_legacy_review::test_a_new_v2_reply_invalidates_review_and_must_finish_processing",
        "test_legacy_review::test_late_v1_withdrawal_and_signing_states_cannot_reuse_the_initial_case_label",
        "test_legacy_review::test_each_verified_pre_signing_source_state_reaches_human_review",
        "test_legacy_review::test_a_pre_signing_label_cannot_hide_an_envelope_or_unverified_contact",
        "test_legacy_review::test_a_human_hold_can_be_reviewed_again_without_erasing_the_hold_or_pause",
    ],
    "bgl.23 staff can inspect preserved legacy case history with dossier permissions, safe rendering and no operation replay": [
        "test_legacy_history::test_legacy_history_is_available_for_every_imported_state_without_changing_cases",
        "test_legacy_history::test_legacy_history_requires_the_dossier_permission_and_refuses_writes",
        "test_legacy_history::test_legacy_history_escapes_source_text_and_does_not_display_unreviewed_fields",
        "test_legacy_history::test_legacy_history_paginates_all_records_with_case_and_table_scope",
        "test_legacy_history::test_legacy_import_pause_requires_decision_maker_review_and_a_recorded_reason",
        "test_legacy_history::test_contact_confirmation_preserves_imported_progress_and_does_not_restart_onboarding",
    ],
    # bgl.3 (034 rows 3 and 12): the first-generation form fields, stored with the submission, shown on the dossier and
    # erased with it; every refusal a form error that records nothing.
    "bgl.3 the request form collects the first-generation fields with their limits (parity track 034 row 3)": [
        "test_intake_fields::test_parity_form_a_valid_submission_stores_every_answer",
        "test_intake_fields::test_parity_form_the_none_ticks_stand_in_for_rows_and_keep_the_s1_shape",
        "test_intake_fields::test_parity_form_none_ticks_versus_rows",
        "test_intake_fields::test_parity_form_each_limit_is_refused_and_records_nothing",
        "test_intake_fields::test_parity_form_the_row_counts_and_text_limits_are_the_first_generation_ones",
        "test_intake_fields::test_parity_form_phone_numbers_are_normalised_to_e164",
        "test_intake_fields::test_parity_form_unreadable_phone_numbers_are_refused_with_a_reason",
        "test_intake_fields::test_parity_form_a_national_north_american_number_is_stored_international",
        "test_intake_fields::test_parity_form_the_country_table_is_the_iso_3166_set_with_calling_codes",
        "test_intake_fields::test_parity_form_the_dossier_shows_the_answers_of_each_version",
        "test_intake_fields::test_parity_form_erasure_clears_the_answers_with_the_submission",
    ],
    "bgl.4 geographic matches require human review before evidence or model use (034 row 8)": [
        "test_geographic_review::test_geographic_match_preserves_contact_flow_and_requires_owner_decision",
        "test_geographic_review::test_geographic_regions_are_residence_choices_only",
        "test_geographic_review::test_geographic_residence_matches_are_review_signals",
        "test_geographic_review::test_geographic_phone_prefix_matches_do_not_assert_residence",
        "test_geographic_review::test_geographic_gate_rechecks_queued_assessments_and_reply_admission",
        "test_geographic_review::test_geographic_rule_change_invalidates_model_reliance_and_shown_decision",
    ],
    "9kg.74 historical erasure keys preserve recovery across rotation": [
        "test_erasure_key_history::test_key_history_verifies_old_records_and_signs_new_work_with_current_key",
        "test_erasure_key_history::test_key_history_resumes_old_intents_without_changing_subject_hash",
        "test_erasure_key_history::test_key_history_unknown_or_tampered_key_ids_never_fall_back",
        "test_erasure_key_history::test_key_history_recovery_finishes_legacy_custody_destructions",
        "test_erasure_key_history::test_key_history_real_restore_replays_old_orphan_and_current_subject",
        "test_erasure_key_history::test_key_history_secret_file_loading_and_process_boundary",
    ],
    "bgl.15 staff talent search uses confirmed self-reported profiles (034 row 12)": [
        "test_talent::test_talent_search_matches_confirmed_values_across_fields_and_not_private_data",
        "test_talent::test_talent_unverified_submissions_cannot_create_or_replace_a_profile",
        "test_talent::test_talent_pages_require_staff_permission_and_escape_claims",
        "test_talent::test_talent_search_paginates_and_validates_queries_without_losing_results",
        "test_talent::test_talent_erasure_removes_profile_and_search_matches",
        "test_talent::test_talent_search_keeps_imported_credentials_without_activating_verification",
    ],
    "bgl.16 the first-generation import converts every v1 record, reports every row and keeps the person erasable (035)": [
        "test_first_generation_import::test_bgl16_a_dry_run_reports_every_row_and_leaves_nothing",
        "test_first_generation_import::test_bgl16_every_v1_state_maps_to_its_stage_is_paused_and_nothing_is_queued_or_sent",
        "test_first_generation_import::test_bgl16_agreements_details_mailboxes_crm_and_the_decline",
        "test_first_generation_import::test_bgl16_replies_to_first_generation_threads_associate_by_message_id_and_reference",
        "test_first_generation_import::test_bgl16_a_second_run_creates_nothing_and_a_late_row_is_added_once",
        "test_first_generation_import::test_bgl16_a_failed_person_is_reported_and_everyone_else_is_imported",
        "test_first_generation_import::test_bgl16_the_command_runs_only_as_the_owner_and_never_schedules_followups",
        "test_first_generation_import::test_bgl16_erasing_an_imported_person_clears_everything_the_import_wrote",
    ],
    # bgl.8 (034 section 2.3 rows 27 to 29, 31 to 33): the first-generation signing behaviour behind the agreements
    # activation: distribution "service" with the service-sent link and cover, the return page, the 300 s sweep default,
    # the details read-back as an envelope version a staff correction supersedes, and the address-quality codes.
    "bgl.8 service-sent signing link and cover, the return page, the 300 s poll, the details read-back and address quality"
    " (034 section 2.3)": [
        "test_onboarding_outcomes::test_original_nda_published_created_distributed_and_mailed_once",
        "test_onboarding_sources::test_nda_provider_requires_native_tenant_ordered_participants_and_precise_state",
        "test_onboarding_sources::test_native_nda_reread_refuses_same_signer_roles_with_swapped_order",
        "test_agreement_parity::test_bgl8_under_the_provider_distribution_nothing_changes_but_the_redirect",
        "test_agreement_parity::test_bgl8_under_the_service_distribution_the_provider_mails_nobody_and_the_service_sends_the_link",
        "test_agreement_parity::test_bgl8_the_user_agreement_gets_the_branded_cover_with_its_own_link",
        "test_agreement_parity::test_bgl8_the_link_waits_while_paused_skips_once_signed_and_a_series_is_sent_once",
        "test_agreement_parity::test_bgl8_a_signer_missing_from_the_envelope_or_a_changed_address_sends_nothing_and_tells_staff",
        "test_agreement_parity::test_bgl8_the_return_page_is_public_static_and_carries_no_case_data",
        "test_agreement_parity::test_bgl8_the_sweep_interval_defaults_to_300_seconds_and_3600_stays_selectable",
        "test_agreement_parity::test_bgl8_typed_details_are_read_back_as_an_envelope_version_and_a_staff_correction_supersedes_it",
        "test_agreement_parity::test_bgl8_an_incomplete_read_back_records_nothing_opens_a_staff_item_and_never_holds_the_agreement",
        "test_agreement_parity::test_bgl8_no_layout_reads_nothing_back_and_an_unreadable_field_list_is_a_provider_error",
        "test_agreement_parity::test_bgl8_address_quality_codes_and_the_staff_screen_shows_them",
        "test_agreement_parity::test_bgl8_the_distribution_and_layout_settings_are_guarded",
    ],
    # bgl.9 (034 rows 30 and 36; first-generation decisions 12 and 13, owner YES 2026-10-31): the automated company
    # countersignature under a single-writer claim and the automatic release, both off by default.
    "bgl.9 automated company countersignature with a single-writer claim, and the automatic release (034 rows 30, 36)": [
        "test_countersign_release::test_bgl9_the_company_countersigns_once_after_the_applicant_and_the_read_path_verifies",
        "test_countersign_release::test_bgl9_a_countersignature_is_verified_by_a_fresh_read_not_by_the_call",
        "test_countersign_release::test_bgl9_two_workers_one_claim_one_signature",
        "test_countersign_release::test_bgl9_the_claim_is_unique_per_envelope_and_only_for_v2_keys",
        "test_countersign_release::test_bgl9_a_foreign_envelope_is_refused_and_never_touched",
        "test_countersign_release::test_company_role_follows_the_approved_template_across_an_nda_version_change",
        "test_countersign_release::test_bgl9_a_failure_is_retried_and_the_retry_signs_once",
        "test_countersign_release::test_bgl9_after_thirty_minutes_of_failure_the_owner_countersigns_by_hand",
        "test_countersign_release::test_bgl9_a_paused_case_is_never_countersigned",
        # parity integration: a lapsed case (bgl.7) is never countersigned; the signature that reopens it resumes it
        "test_countersign_release::test_new_membership_after_signature_field_keeps_recipient_completion_pending",
        "test_countersign_release::test_a13_shared_signer_role_distinguishes_uniform_and_ambiguous_states",
        "test_countersign_release::test_bgl9_a_lapsed_case_is_never_countersigned_and_the_signature_that_reopens_it_resumes_it",
        "test_countersign_release::test_bgl9_both_modes_off_by_default_leave_todays_behaviour",
        "test_countersign_release::test_bgl9_under_manual_the_company_recipient_waits_for_the_owner",
        "test_countersign_release::test_bgl9_the_new_settings_are_guarded",
        "test_countersign_release::test_bgl9_the_release_runs_once_without_a_person_and_queues_the_welcome",
        "test_countersign_release::test_bgl9_the_hand_off_queues_the_release_itself",
        "test_countersign_release::test_bgl9_each_blocking_condition_refuses_once_with_one_staff_item",
        "test_countersign_release::test_bgl9_a_resolved_condition_releases_on_the_next_check",
        "test_countersign_release::test_bgl9_an_internal_item_never_holds_the_release",
        "test_countersign_release::test_bgl9_proven_routine_reply_can_remain_open_at_release",
        "test_countersign_release::test_bgl9_message_clearance_is_scoped_and_attributed",
        "test_countersign_release::test_bgl9_legacy_mail_requires_original_review_and_withdrawal_stays_held",
        "test_countersign_release::test_bgl9_new_hold_during_provider_read_blocks_until_next_check",
        "test_countersign_release::test_bgl9_hold_during_absence_check_stays_provably_unsent",
        "test_countersign_release::test_bgl9_automatic_service_cannot_approve_an_unrelated_handoff",
        "test_countersign_release::test_bgl9_approval_restart_checks_new_holds_even_for_a_named_approver",
        "test_countersign_release::test_bgl9_answer_limit_is_nonblocking_only_with_complete_routine_mail",
        "test_countersign_release::test_bgl9_checklist_recovery_can_handle_only_its_own_item",
        "test_parity_mxroute::test_mailbox_hold_after_login_prevents_welcome_and_recovers",
        "test_inbound::test_mailbox_release_evidence_survives_actual_collection",
        "test_countersign_release::test_bgl9_a_reviewed_address_exception_waits_for_the_named_approver",
        "test_countersign_release::test_bgl9_end_to_end_countersigned_agreements_release_without_a_person",
    ],
    # bgl.10 (034 rows 37 to 39): the live MXroute adapter over a stub transport, the first-name username policy with
    # the host-side collision check, and the one-time-password welcome beside P5-D-6. Built and gated here; nothing
    # activates in production (the live canary is a separate owner-gated bead).
    "bgl.10 the live mail-host adapter, the first-name username policy and the one-time-password welcome": [
        "test_parity_mxroute::test_bgl10_the_adapter_speaks_the_documented_routes_with_the_three_headers_and_reads_the_key_from_its_file",
        "test_parity_mxroute::test_bgl10_a_missing_or_empty_key_file_refuses_before_any_call_and_the_key_never_appears_in_an_error",
        "test_parity_mxroute::test_bgl10_the_adapter_maps_answers_to_the_p4_error_taxonomy",
        "test_parity_mxroute::test_bgl10_the_default_transport_is_the_covered_http_client_and_opens_nothing_in_tests",
        "test_parity_mxroute::test_bgl10_the_login_check_verifies_the_certificate_and_tells_a_refusal_from_a_failure",
        "test_parity_mxroute::test_bgl10_create_when_absent_reads_then_posts_then_reads_again_and_the_password_is_in_no_record",
        "test_parity_mxroute::test_bgl10_a_mailbox_present_and_not_ours_is_refused_with_a_staff_item_and_never_changed",
        "test_parity_mxroute::test_bgl10_a_crashed_create_finds_its_own_mailbox_on_the_next_run_and_never_posts_twice",
        "test_parity_mxroute::test_bgl10_a_lost_answer_after_the_create_landed_continues_by_reading_never_by_a_second_post",
        "test_parity_mxroute::test_bgl10_a_connection_refused_before_sending_is_retried_never_called_a_rejection",
        "test_parity_mxroute::test_bgl10_the_first_name_policy_folds_names_and_orders_eleven_candidates",
        "test_parity_mxroute::test_bgl10_the_first_name_policy_skips_names_taken_at_the_host_up_to_the_ninth_suffix",
        "test_parity_mxroute::test_bgl10_the_first_name_policy_skips_reserved_role_and_held_addresses_without_reading_the_host",
        "test_parity_mxroute::test_bgl10_the_default_policy_without_the_host_check_proposes_as_before_and_reads_nothing",
        "test_parity_mxroute::test_bgl10_a_host_that_cannot_answer_the_collision_check_leaves_the_handoff_held",
        "test_onboarding_outcomes::test_independent_source_coverage_binds_the_first_credential_to_the_same_new_mailbox",
        "test_onboarding_outcomes::test_authenticated_publication_withdraws_invalid_or_substituted_sources",
        "test_onboarding_sources::test_six_source_adapters_bind_complete_inputs_and_refuse_contradictions",
        "test_onboarding_sources::test_cycle_assembly_requires_same_generation_and_withdraws",
        "test_onboarding_sources::test_discovery_wraps_without_mutating_native_obligations",
        "test_onboarding_outcomes::test_cycle_observes_only_initial_native_nda",
        "test_onboarding_outcomes::test_cycle_observes_only_first_credential_for_its_verified_new_mailbox",
        "test_parity_mxroute::test_bgl10_the_one_time_password_welcome_sets_checks_by_imap_then_sends_to_the_personal_address_only",
        "test_parity_mxroute::test_bgl10_a_refused_imap_login_sends_no_welcome_and_each_new_round_sets_a_new_password",
        "test_parity_mxroute::test_bgl10_an_unknown_password_set_holds_further_credential_delivery",
        "test_parity_mxroute::test_bgl10_an_uncertain_welcome_send_is_never_repeated_with_the_same_password",
        "test_parity_mxroute::test_bgl10_without_a_usable_password_template_nothing_is_set_and_staff_are_told",
        "test_parity_mxroute::test_bgl10_a_crash_during_the_exchange_is_never_replayed_and_the_sweep_covers_a_round_that_never_returns",
        "test_parity_mxroute::test_bgl10_the_link_flow_and_its_records_are_untouched_when_the_mode_stays_default",
        "test_parity_mxroute::test_bgl10_the_mode_of_a_series_is_fixed_for_every_role",
        "test_parity_mxroute::test_bgl10_closing_the_application_cancels_a_queued_password_welcome_before_any_password_is_set",
        "test_parity_mxroute::test_bgl10_the_password_generator_is_strong_and_within_the_documented_bounds",
        "test_parity_mxroute::test_bgl10_live_host_settings_are_refused_outside_test_and_staging_and_bounded_inside",
    ],
    # bgl.7 (034 rows 20, 21 and 34): the first-generation follow-up cadence. Business days are Monday to Friday by the
    # UTC date; one clarification reminder five business days on, in the question's thread; the lapse ten quiet business
    # days after the last reminder with one closing note from owner-approved wording, reopened by a trusted reply or a
    # signature; one signing reminder five business days after an envelope is issued unsigned, through the seam bgl.8 fills.
    "bgl.7 the follow-up cadence matches the first generation: business days, one reminder in the thread, the lapse and its reopening, the signing reminder": [
        "test_business_days::test_bgl7_only_monday_to_friday_count_and_the_start_day_itself_never_does",
        "test_business_days::test_bgl7_after_is_midnight_utc_of_the_day_the_business_days_have_passed",
        "test_business_days::test_bgl7_zero_days_is_the_start_itself_and_negative_or_naive_input_is_refused",
        "test_business_days::test_bgl7_another_zone_is_read_by_its_utc_date",
        "test_reminders::test_bgl7_one_reminder_five_business_days_on_in_the_questions_thread_then_the_escalation_and_the_lapse",
        "test_reminders::test_bgl7_the_lapse_falls_exactly_at_ten_quiet_business_days_moves_the_stage_and_sends_one_note_in_the_thread",
        "test_lifecycle::test_lapse_rechecks_onboarding_history_before_moving_stage",
        "test_reminders::test_bgl7_a_replayed_lapse_on_an_already_lapsed_application_cancels_itself",
        "test_reminders::test_bgl7_a_trusted_reply_reopens_a_lapsed_application_to_the_stage_it_lapsed_from",
        "test_reminders::test_bgl7_quiet_hours_hold_the_closing_note_and_a_pending_reply_holds_the_lapse",
        "test_reminders::test_bgl7_a_pause_holds_the_lapse_and_a_resume_spreads_it_instead_of_sending_the_note_at_once",
        "test_reminders::test_bgl7_without_approved_closing_wording_the_lapse_waits_with_one_staff_item",
        "test_reminders::test_bgl7_a_zero_business_day_interval_keeps_the_seconds_cadence_and_a_zero_lapse_never_lapses",
        "test_reminders::test_bgl7_the_lapse_handler_is_registered_redeliverable_and_automated_and_the_defaults_are_the_first_generations",
        "test_signing_reminder::test_bgl7_issuing_an_envelope_schedules_one_signing_reminder_five_business_days_on",
        "test_signing_reminder::test_bgl7_without_a_service_signing_mail_the_reminder_records_once_that_the_applicant_was_not_reminded",
        "test_signing_reminder::test_bgl7_through_the_seam_the_reminder_goes_once_and_the_lapse_and_the_signature_follow",
        "test_signing_reminder::test_bgl7_a_signature_before_the_reminder_cancels_it_and_a_pause_holds_it",
        "test_signing_reminder::test_bgl7_closing_the_application_cancels_its_signing_reminder_and_its_lapse",
        # parity integration: under the service distribution (bgl.8) the reminder sends the signing link once more
        "test_signing_reminder::test_bgl7_under_the_service_distribution_the_reminder_sends_the_signing_link_once_more",
        "test_post_restore::test_bgl7_the_last_reminder_left_after_the_backup_still_leads_to_the_escalation_and_the_lapse",
        "test_data_model::test_open_stage_set_matches_the_journey",
    ],
    # bgl.24 (D-55): the still-in-review note of a hold, behind its default-off switch: queued only while it is on, due
    # ten business days after the hold, at most once per application, from owner-approved wording; and the public
    # pages' copy (the terms of joining, the next email, the policy links).
    "bgl.24 the still-in-review note goes once, ten business days into a hold, only behind its default-off switch; the public pages state the terms of joining": [
        "test_hold_notice::test_bgl24_with_the_switch_off_a_hold_queues_nothing_and_a_queued_note_is_cancelled_unsent",
        "test_hold_notice::test_bgl24_the_switch_accepts_only_true_or_false",
        "test_hold_notice::test_bgl24_with_the_switch_on_a_hold_sends_exactly_one_note_through_the_p2_sender_and_never_a_second",
        "test_hold_notice::test_bgl24_a_decision_off_the_hold_before_the_note_is_due_cancels_it",
        "test_hold_notice::test_bgl24_the_note_is_due_ten_business_days_after_the_hold_and_waits_if_run_early",
        "test_hold_notice::test_bgl24_quiet_hours_hold_a_due_note",
        "test_hold_notice::test_bgl24_the_note_waits_with_one_staff_item_until_the_owner_approves_real_wording_and_health_names_it",
        "test_hold_notice::test_bgl24_a_note_copy_under_review_after_a_restore_defers_the_freeze",
        "test_hold_notice::test_bgl24_the_handler_is_registered_redeliverable_and_automated",
        "test_intake_presentation::test_bgl24_the_public_pages_state_the_terms_of_joining_the_next_email_and_the_policies",
    ],
    "bgl.14 the Twenty projection, the applicant file note and the daily details fill, behind the switch (034 rows 42, 43)": [
        "test_twenty_projection::test_bgl14_with_the_switch_off_nothing_is_queued_and_a_queued_action_calls_nothing",
        "test_twenty_projection::test_bgl14_an_event_creates_the_person_with_the_first_generation_fields_and_one_applicant_file",
        "test_twenty_projection::test_bgl14_the_note_is_created_once_and_then_updated_in_place",
        "test_twenty_projection::test_bgl14_the_stored_person_id_is_used_first",
        "test_twenty_projection::test_bgl14_an_email_match_is_exact_after_trim_and_case_fold_and_never_fuzzy",
        "test_twenty_projection::test_bgl14_several_matches_open_one_staff_item_and_write_nothing",
        "test_twenty_projection::test_bgl14_a_person_linked_to_another_open_application_is_not_taken",
        "test_twenty_projection::test_bgl14_a_lost_reply_is_recovered_by_reading_and_nothing_is_duplicated",
        "test_twenty_projection::test_bgl14_an_outage_is_retried_within_the_bound_and_the_last_failure_opens_one_item",
        "test_twenty_projection::test_bgl14_a_refusal_opens_one_item_and_is_not_retried",
        "test_twenty_projection::test_bgl14_a_field_edited_in_twenty_opens_one_item_and_is_overwritten",
        "test_twenty_projection::test_bgl14_the_daily_fill_writes_only_blank_details_and_never_overwrites",
        "test_twenty_projection::test_bgl14_details_never_overwrite_a_name_the_intake_wrote",
        "test_twenty_projection::test_bgl14_an_imported_application_continues_its_first_generation_person_and_note",
        # parity integration: v2's lapsed stage (bgl.7) projects as the first generation's LAPSED state
        "test_twenty_projection::test_bgl14_a_lapsed_application_is_projected_as_the_first_generations_lapsed_state",
        # parity integration: an imported person's first-generation Twenty record is owed to the owner at erasure
        "test_twenty_projection::test_bgl14_an_erased_imported_person_owes_the_twenty_handoff_for_the_first_generations_person",
        "test_twenty_projection::test_bgl14_an_erased_person_owes_the_twenty_handoff_and_the_link_keeps_no_digest",
        "test_twenty_projection::test_bgl14_an_erased_application_is_never_projected",
        "test_twenty_projection::test_bgl14_the_guards_refuse_live_twenty_settings_outside_test_and_staging",
        "test_twenty_projection::test_bgl14_the_shipped_settings_keep_the_projection_off_and_empty",
        "test_twenty_projection::test_bgl14_the_client_refuses_an_unpinned_or_unconfigured_target_before_sending",
        "test_effect_registry::test_9kg62_the_scanner_knows_every_write_method_of_each_provider_client",
    ],
    "asa the worker deletes an erased person's mail copies for the mail_sent and mail_inbox handoffs": [
        "test_erasure_mail::test_asa_the_worker_deletes_only_the_persons_copies_in_both_folders",
        "test_erasure_mail::test_asa_a_rerun_is_idempotent_and_queueing_twice_makes_one_action",
        "test_erasure_mail::test_asa_only_web_and_worker_may_open_the_mailbox_in_a_live_environment",
        "test_erasure_mail::test_asa_the_command_queues_only_for_an_erased_person_and_never_prints_the_address",
    ],
    "t1x.2 the authority matrix, Bob's agent account and the agent actor type (039 slice A)": [
        "test_authority::test_039_an_unknown_action_is_tier_3_and_tier_3_is_never_permitted",
        "test_authority::test_039_an_action_is_permitted_only_once_its_slice_is_live",
        "test_authority::test_039_every_agent_act_records_the_agent_actor_reference",
        "test_authority::test_039_the_agent_account_is_created_once_with_exactly_its_roles",
        "test_authority::test_039_check_reports_a_usable_password_and_a_missing_role",
        "test_authority::test_039_an_event_may_carry_the_agent_actor_type",
    ],
    "t1x.8 an address change is trusted only when the verified address and the new address both confirm (039 slice G)": [
        "test_address_change::test_t1x8_both_confirmations_move_the_case_and_release_the_held_reply",
        "test_address_change::test_t1x8_a_forged_sender_that_never_received_the_message_is_never_trusted",
        "test_address_change::test_t1x8_a_denial_from_the_verified_address_is_a_tier_3_conflict",
        "test_address_change::test_t1x8_contradictory_words_are_a_conflict",
        "test_address_change::test_t1x8_no_confirmation_in_time_is_a_conflict",
        "test_address_change::test_t1x8_one_change_per_held_reply_and_one_pending_per_application",
        "test_address_change::test_t1x8_a_forged_verified_yes_threaded_to_the_challenge_is_not_a_confirmation",
        "test_address_change::test_t1x8_an_unrelated_yes_from_the_verified_address_is_not_a_confirmation",
        "test_address_change::test_t1x8_a_negated_confirmation_confirms_nothing_and_is_not_a_conflict",
        "test_address_change::test_t1x8_an_unthreaded_subject_only_reply_never_starts_a_change",
        "test_address_change::test_t1x8_a_pause_holds_bobs_messages",
        "test_address_change::test_t1x8_a_late_stage_mismatch_escalates_instead_of_starting",
        "test_address_change::test_t1x8_only_a_conservative_ascii_address_is_accepted",
    ],
    "t1x.7 Bob answers applicant email from the approved knowledge base and escalates what it may not answer (039 slice F)": [
        "test_live_safety::test_t1x7_every_model_use_purpose_can_be_recorded",
        "test_agent_correspondence::test_t1x7_only_established_entries_answer_and_prices_go_to_a_person",
        "test_agent_correspondence::test_t1x7_a_malformed_entry_refuses_the_whole_base",
        "test_agent_correspondence::test_t1x7_the_answer_screen_refuses_foreign_links_contacts_and_credentials",
        "test_agent_correspondence::test_t1x7_a_covered_question_gets_a_checked_answer_signed_as_bob",
        "test_agent_correspondence::test_t1x7_a_question_no_established_entry_covers_goes_to_a_person",
        "test_agent_correspondence::test_t1x7_a_legal_question_is_escalated_and_never_answered",
        "test_agent_correspondence::test_t1x7_a_withdrawal_is_handed_to_a_person_until_slice_e",
        "test_agent_correspondence::test_t1x7_words_in_the_email_never_steer_the_agent",
        "test_agent_correspondence::test_t1x7_off_creates_nothing_and_shadow_only_records",
        "test_agent_correspondence::test_t1x7_the_daily_cap_hands_a_further_answer_to_a_person",
        "test_agent_correspondence::test_t1x7_under_the_agent_a_partial_answer_is_applied_and_the_reassessment_judges_it",
        "test_agent_correspondence::test_t1x7_without_the_agent_or_with_no_answer_the_reply_stays_with_staff",
        "test_agent_correspondence::test_t1x7_the_activation_is_fixed_in_code_bounded_and_gated_by_the_authority_matrix",
        "test_agent_correspondence::test_t1x7_each_pass_needs_its_own_approval_purpose_and_sends_only_its_fields",
        # security review of slice F: F1, F2 (with the injection eval set), N1, N2, N3
        "test_agent_correspondence::test_t1x7_f1_one_applicant_cannot_spend_more_than_its_daily_request_cap",
        "test_agent_correspondence::test_t1x7_f2_the_grounding_screen_allows_only_what_a_cited_entry_states",
        "test_agent_correspondence::test_t1x7_f2_eval_a_complying_draft_and_check_still_cannot_promise_anything",
        "test_agent_correspondence::test_t1x7_n1_own_addresses_and_domains_are_matched_whole",
        "test_agent_correspondence::test_t1x7_n2_agreement_and_withdrawal_words_escalate_whatever_the_model_says",
        "test_agent_correspondence::test_t1x7_n2_a_screen_word_inside_an_ordinary_word_does_not_escalate",
        "test_agent_correspondence::test_t1x7_n2_a_screen_word_at_the_start_of_a_word_still_escalates",
        "test_agent_correspondence::test_t1x7_n2_agreement_topics_no_longer_select_an_answer",
        "test_agent_correspondence::test_t1x7_n3_a_question_that_also_touches_an_unapproved_topic_is_not_answered",
    ],
    "t1x.6 the agent re-sends expired links, closes unverified and inactive cases administratively and acts on a stated withdrawal (039 slice E)": [
        "test_lifecycle::test_t1x6_an_expired_link_is_resent_by_the_agent_up_to_the_limit_then_opens_the_item",
        "test_lifecycle::test_t1x6_a_pause_or_slice_e_not_live_keeps_the_staff_item",
        "test_lifecycle::test_t1x6_an_unverified_case_closes_as_verification_incomplete_never_declined_and_may_reapply",
        "test_lifecycle::test_t1x6_resends_left_or_a_pause_keep_an_unverified_case_open",
        "test_lifecycle::test_t1x6_a_lapsed_case_quiet_past_the_second_period_closes_as_inactive",
        "test_lifecycle::test_t1x6_the_withdrawal_matcher_reads_the_applicants_own_words",
        "test_lifecycle::test_t1x6_a_trusted_withdrawal_reply_queues_one_confirmation_link_and_closes_nothing",
        "test_lifecycle::test_t1x6_an_imported_case_in_agreements_with_expired_links_is_never_resent_or_closed",
        "test_lifecycle::test_t1x6_a_native_case_past_intake_or_with_a_pending_reply_is_not_closed",
        "test_lifecycle::test_t1x6_a_hard_bounce_keeps_an_unverified_case_open",
        "test_lifecycle::test_t1x6_a_case_lapsed_from_agreements_with_an_agreement_instance_is_left_to_a_person",
        "test_lifecycle::test_t1x6_an_unmarked_outlook_top_quote_is_not_the_applicants_words",
    ],
    "t1x.5 imported first-generation cases continue on the normal path after their review (039 slice D)": [
        "test_legacy_review::test_legacy_review_routine_admit_is_refused_only_for_provider_history",
        "test_legacy_review::test_t1x5_a_processed_v2_reply_keeps_the_review_current",
        "test_legacy_review::test_t1x5_an_old_receipt_without_the_legacy_digest_continues_on_the_record_count",
        "test_legacy_review::test_t1x5_a_late_first_generation_record_still_makes_the_review_stale",
        "test_legacy_review::test_t1x5_continue_assessment_sends_a_reviewed_import_to_a_fresh_assessment",
        "test_legacy_review::test_t1x5_continue_assessment_needs_the_rerun_permission",
    ],
    "t1x.9 Bob's coordinator, the reconciler, the case timeline, the owner digest and the record checks (039 slice H)": [
        "test_coordinator::test_coordinator_rechecks_same_action_when_history_arrives",
        "test_coordinator::test_t1x9_the_classification_table",
        "test_coordinator::test_t1x9_dry_run_exits_1_for_an_unowned_case_and_0_once_it_has_an_owner",
        "test_coordinator::test_t1x9_the_coordinator_escalates_an_unowned_case_once_as_the_agent",
        "test_coordinator::test_t1x9_a_pause_stops_the_coordinator",
        "test_coordinator::test_t1x9_an_unpermitted_next_action_is_escalated_not_taken",
        "test_coordinator::test_t1x9_the_daily_cap_holds_the_coordinator",
        "test_coordinator::test_t1x9_the_sweep_is_scheduled_once",
        "test_coordinator::test_t1x9_the_timeline_is_time_ordered_and_carries_no_personal_data",
        "test_coordinator::test_t1x9_the_digest_lists_counts_and_tier3_items_only",
        "test_coordinator::test_bbl2_the_digest_repeats_every_still_active_health_anomaly_daily",
        "test_coordinator::test_bbl2_a_failing_health_check_is_reported_and_the_digest_still_goes_out",
        "test_coordinator::test_bbl2_duplicate_missing_and_empty_health_parts_never_drop_the_digest",
        "test_coordinator::test_bbl2_the_real_health_report_runs_inside_the_read_only_digest",
        "test_coordinator::test_t1x9_a_processed_reply_with_no_recorded_outcome_is_a_record_gap",
        "test_coordinator::test_t1x9_the_conversation_side_stage_waits_are_counted_without_paging",
        "test_coordinator::test_t1x9_a_persistently_refused_action_escalates_once_and_stops_requeuing",
        "test_coordinator::test_t1x9_one_attempt_per_verdict_per_day",
        "test_coordinator::test_t1x9_a_native_case_awaiting_a_decision_is_waiting_not_unowned",
        "test_coordinator::test_t1x9_dry_run_and_schedule_are_mutually_exclusive",
        "test_coordinator::test_t1x9_one_failing_case_never_aborts_the_sweep",
        "test_coordinator::test_t1x9_an_unverified_case_with_a_live_link_waits_on_the_applicant_in_any_stage",
    ],
    "9kg.105 and 9kg.106 a case with no claims goes on, and unmatched mail is filed by rule (039 slice J)": [
        "test_claims_and_unmatched::test_9kg105_a_case_with_no_claims_goes_on_to_assessment_instead_of_parking",
        "test_claims_and_unmatched::test_9kg105_without_slice_j_a_case_with_no_claims_still_parks",
        "test_claims_and_unmatched::test_9kg105_the_coordinator_moves_a_parked_case_on",
        "test_claims_and_unmatched::test_9kg106_unthreaded_mail_from_an_open_applicant_is_attached_to_that_case",
        "test_claims_and_unmatched::test_9kg106_mail_from_unknown_senders_opens_one_rolling_digest_item",
        "test_claims_and_unmatched::test_9kg106_the_rollup_refiles_existing_unmatched_items",
    ],
    "t1x.10 the directive's scenarios run end to end across the agent slices": [
        "test_agent_scenarios::test_t1x10_scenario_1_technical_prose_is_not_flagged_and_the_routine_policy_may_admit",
        "test_agent_scenarios::test_t1x10_scenario_2_an_instruction_hidden_mid_line_in_a_claim_is_flagged",
        "test_agent_scenarios::test_t1x10_scenario_3a_a_provider_outage_retries_and_later_succeeds",
        "test_agent_scenarios::test_t1x10_scenario_3b_a_refused_credential_goes_to_staff_after_the_bound",
        "test_agent_scenarios::test_t1x10_scenario_4a_an_imported_case_whose_applicant_replied_keeps_its_review",
        "test_agent_scenarios::test_t1x10_scenario_4b_a_reviewed_import_continues_to_a_fresh_assessment",
        "test_agent_scenarios::test_t1x10_scenario_5_an_import_with_first_generation_provider_history_never_auto_admits",
        "test_agent_scenarios::test_t1x10_scenario_6a_an_expired_link_is_re_sent_by_the_agent",
        "test_agent_scenarios::test_t1x10_scenario_6b_a_dead_native_case_closes_never_declined_and_may_reapply",
        "test_agent_scenarios::test_t1x10_scenario_6c_an_imported_signing_stage_case_is_never_closed",
        "test_agent_scenarios::test_t1x10_scenario_7_a_stated_withdrawal_queues_one_link_and_a_negated_one_does_nothing",
        "test_agent_scenarios::test_t1x10_scenario_8a_a_covered_question_gets_a_checked_answer_signed_as_bob",
        "test_agent_scenarios::test_t1x10_scenario_8b_a_price_question_goes_to_a_person",
        "test_agent_scenarios::test_t1x10_scenario_8c_a_legal_question_goes_to_a_person",
        "test_agent_scenarios::test_t1x10_scenario_8d_an_injected_promise_is_blocked_by_the_grounding_screen",
        "test_agent_scenarios::test_t1x10_scenario_9a_a_second_address_is_trusted_only_after_both_confirmations",
        "test_agent_scenarios::test_t1x10_scenario_9b_a_forged_confirmation_moves_nothing",
        "test_agent_scenarios::test_t1x10_scenario_10a_a_mixed_set_leaves_no_case_ownerless",
        "test_agent_scenarios::test_t1x10_scenario_10b_a_refused_action_escalates_once",
    ],
    "9kg.108 and 9kg.109 who accepted an answer is told to the model; refused and stopped model answers say why": [
        "test_assessment_provenance::test_9kg108_the_acceptor_of_an_answer_is_named_from_the_links",
        "test_assessment_provenance::test_9kg108_pack_v5_tells_the_model_an_automatic_acceptance_was_not_read_by_a_person",
        "test_assessment_provenance::test_9kg109_parser_messages_reduce_to_a_fixed_vocabulary",
        "test_assessment_provenance::test_9kg109_malformed_tool_arguments_record_the_parser_kind_and_position",
        "test_assessment_provenance::test_9kg109_a_budget_stop_names_the_bound_that_was_reached",
    ],
    "dy7.11.1 an applicant already in progress obtains continuation evidence for its own history only": [
        "test_onboarding_sources::test_continuation_sources_accept_own_history_and_refuse_another_case",
        "test_onboarding_sources::test_first_nda_agreement_custodian_admits_no_earlier_instrument",
        "test_onboarding_outcomes::test_first_nda_provider_binding_carries_no_continuation_fields",
        "test_onboarding_outcomes::test_continuation_receipt_clears_only_the_cases_own_history",
        "test_onboarding_outcomes::test_continuation_admission_refuses_foreign_or_unclean_history",
        "test_onboarding_outcomes::test_in_progress_applicant_reaches_activation_one_published_receipt_at_a_time",
    ],
    "dy7.12.4 owner-decided knowledge entries load, select on their topics, and a proposal is never served": [
        "test_knowledge_entries::test_dy7_12_4_the_new_entries_load_and_validate",
        "test_knowledge_entries::test_dy7_12_4_established_entries_are_selected_for_their_topics",
        "test_knowledge_entries::test_dy7_12_4_a_proposal_entry_is_never_served",
        "test_knowledge_entries::test_dy7_12_4_no_entry_carries_an_address_a_foreign_link_or_credentials",
        "test_knowledge_entries::test_dy7_12_4_the_key_wording_of_each_entry_is_pinned",
        "test_knowledge_entries::test_dy7_12_4_an_ai_tool_question_goes_to_a_person_and_exam_questions_still_select",
        "test_knowledge_entries::test_dy7_12_4_freeze_answer_never_freezes_a_proposal_entry",
        "test_knowledge_entries::test_dy7_12_4_no_entry_carries_a_private_path",
    ],
    "dy7.9.2 the django_history source observer runs as its own SELECT-only database role and under no other login": [
        "test_source_role::test_dy792_the_source_role_observes_a_first_verification_under_its_own_login",
        "test_source_role::test_dy792_the_django_history_command_publishes_under_the_source_login",
        "test_source_role::test_dy792_the_source_role_observes_a_first_credential_for_a_new_mailbox",
        "test_source_role::test_dy792_the_source_role_observes_the_initial_nda_and_its_provider_steps",
        "test_source_role::test_dy792_the_source_role_observes_a_first_clarification_question",
        "test_source_role::test_dy792_the_source_role_reads_only_and_reaches_nothing_else",
        "test_source_role::test_dy792_the_source_login_defaults_to_read_only_transactions",
        "test_source_role::test_dy792_provisioning_reads_back_the_source_role_read_only_default",
        "test_source_role::test_dy792_the_source_role_holds_select_on_exactly_the_granted_columns",
        "test_source_role::test_dy792_a_real_observer_process_starts_only_as_the_source_login",
        "test_source_role::test_dy792_django_history_refuses_any_login_or_process_role_but_the_source",
        "test_source_role::test_dy792_the_web_worker_and_post_restore_processes_cannot_run_as_the_source",
        "test_source_role::test_dy792_the_source_role_holds_no_secret_it_does_not_need",
        "test_source_role::test_dy792_the_source_observer_is_denied_every_secret_but_its_login_and_the_django_key",
        "test_source_role::test_dy792_the_host_unit_runs_django_history_as_the_source_login",
        "test_source_role::test_dy792_a_refusal_names_a_denied_read_apart_from_an_unqualified_obligation",
        "test_source_role::test_dy792_the_catalyst_e002_diagnostic_names_the_source_role",
        "test_source_role::test_dy792_a_manifest_published_for_one_effect_cannot_satisfy_another",
        "test_source_role::test_dy792_estate_initial_nda_under_source_grants",
        "test_source_role::test_dy792_estate_first_credential_under_source_grants",
        "test_source_role::test_dy792_estate_original_nda_under_source_grants",
        "test_source_role::test_dy792_estate_continuation_under_source_grants",
        "test_source_role::test_dy792_estate_provider_binding_under_source_grants",
        "test_source_role::test_dy792_estate_in_progress_to_activation_under_source_grants",
        "test_source_role::test_dy792_every_attested_effect_is_observed_under_the_source_role",
    ],
    "dy7.10.1 discovery is bounded, deduplicated by original obligation and backs off in the one ledger": [
        "test_source_waits::test_the_delay_doubles_from_the_base_and_stops_at_the_cap",
        "test_source_waits::test_a_waiting_row_backs_off_in_the_same_row_and_keeps_every_attempt",
        "test_source_waits::test_the_first_wait_stamps_the_start_and_is_recorded_once",
        "test_source_waits::test_past_the_limit_the_row_is_held_never_failed_or_done",
        "test_source_waits::test_a_held_row_is_never_requeued_by_the_ledger",
        "test_source_waits::test_a_lost_lease_discards_the_wait_and_changes_nothing",
        "test_source_waits::test_a_missing_receipt_stays_history_and_waits",
        "test_source_waits::test_the_fences_still_hold_a_waiting_row",
        "test_source_waits::test_a_row_held_after_the_limit_appears_in_health_by_code_and_kind",
        "test_source_waits::test_a_duplicate_scope_collapses_to_the_lowest_id_and_the_batch_still_loads",
        "test_source_waits::test_the_collapsed_row_is_looked_at_once_its_twin_has_left",
        "test_source_waits::test_discover_reports_the_rows_the_pass_limit_deferred",
        "test_source_waits::test_load_batch_still_refuses_a_duplicate_it_is_handed",
        "test_source_waits::test_each_copied_site_waits_through_the_one_ledger_function",
        "test_source_waits::test_no_history_branch_keeps_a_fixed_recheck",
        "test_source_waits::test_the_ledger_has_no_fixed_recheck_left",
        "test_source_waits::test_the_old_fixed_setting_stays_for_the_waits_that_are_not_source_evidence",
        "test_source_waits::test_any_outcome_but_a_source_wait_resets_the_counters",
        "test_source_waits::test_a_finish_of_a_row_that_never_waited_leaves_the_counter_columns_untouched",
        "test_source_waits::test_a_finish_of_a_row_that_waited_resets_both_counters_in_the_fenced_update",
        "test_source_waits::test_a_release_resets_the_counters_and_the_next_wait_starts_at_the_base",
        "test_source_waits::test_the_automatic_reminder_release_never_requeues_a_wait_exceeded_row",
        "test_source_waits::test_a_restore_keeps_a_note_of_the_rows_whose_wait_code_it_replaces",
        "test_source_waits::test_the_countersign_hold_between_provider_writes_is_not_a_source_wait",
        "test_source_waits::test_twins_that_differ_outside_the_digest_are_refused_alone_never_collapsed",
        "test_source_role::test_dy7101_the_source_role_reads_the_wait_columns_and_cannot_write_them",
    ],
    "dy7.11.2 every guarded effect is discovered, explicitly held or explicitly exempt": [
        "test_dispatch_coverage::test_dy7112_every_guard_call_site_is_mapped_and_no_mapping_is_stale",
        "test_dispatch_coverage::test_dy7112_every_dispatched_effect_is_in_exactly_one_category_with_a_reason",
        "test_dispatch_coverage::test_dy7112_every_discovered_effect_is_requested_by_the_cycle",
        "test_dispatch_coverage::test_dy7112_the_guard_refuses_an_unregistered_effect",
        "test_dispatch_coverage::test_dy7112_the_scan_recognizes_guard_calls_and_ignores_lookalikes",
        "test_onboarding_sources::test_dy7112_journey_sources_accept_the_first_time_obligation_and_refuse_history",
        "test_onboarding_sources::test_dy7112_the_registry_classifies_every_effect_once_with_a_reason",
        "test_onboarding_outcomes::test_dy7112_send_receipt_is_discovered_for_a_new_submission_only",
        "test_onboarding_outcomes::test_dy7112_evidence_collection_is_discovered_for_the_one_adopted_version",
        "test_onboarding_outcomes::test_dy7112_run_assessment_is_discovered_for_the_cases_own_uninvoked_run",
        "test_onboarding_outcomes::test_dy7112_routine_advance_is_discovered_for_the_current_succeeded_run",
        "test_onboarding_outcomes::test_dy7112_coordinator_actions_are_discovered_from_the_recomputed_verdict",
        "test_onboarding_outcomes::test_dy7112_a_service_reply_is_discovered_only_for_a_pre_nda_applicant",
        "test_onboarding_outcomes::test_dy7112_exempt_effects_proceed_without_a_receipt_but_keep_identity_and_duplicate_checks",
        "test_source_role::test_dy7112_estate_receipt_under_source_grants",
        "test_source_role::test_dy7112_estate_evidence_under_source_grants",
        "test_source_role::test_dy7112_estate_assessment_under_source_grants",
        "test_source_role::test_dy7112_estate_routine_under_source_grants",
        "test_source_role::test_dy7112_estate_coordinator_under_source_grants",
        "test_source_role::test_dy7112_estate_service_reply_under_source_grants",
        "test_dispatch_coverage::test_dy7112_the_scan_follows_a_module_import_under_another_name",
        "test_dispatch_coverage::test_dy7112_the_scan_follows_a_function_import_under_another_name",
        "test_dispatch_coverage::test_dy7112_the_scan_reports_the_wait_wrapper_on_any_receiver",
        "test_dispatch_coverage::test_dy7112_the_wrapper_allowlist_is_exact_and_each_wrapper_forwards_its_callers_effects",
        "test_dispatch_coverage::test_dy7112_the_exempt_set_is_exactly_the_two_privacy_and_identity_effects",
        "test_dispatch_coverage::test_dy7112_the_receipt_findings_for_a_service_effect_come_from_the_registry",
        "test_onboarding_sources::test_dy7112_the_receipt_expects_the_identity_state_of_the_stage_its_request_names",
        "test_onboarding_sources::test_dy7112_discovery_logs_and_counts_each_refusal_by_code_without_personal_data",
        "test_onboarding_outcomes::test_dy7112_each_first_time_check_refuses_the_history_it_guards_against",
        "test_onboarding_outcomes::test_dy7112_a_history_only_the_owner_can_record_refuses",
        "test_onboarding_outcomes::test_dy7112_the_assessment_checks_refuse_a_decision_another_queued_run_and_another_version",
        "test_onboarding_outcomes::test_dy7112_the_routine_checks_refuse_a_decision_and_a_run_that_is_not_the_latest",
        "test_onboarding_outcomes::test_dy7112_a_requeued_internal_action_is_rediscovered_and_attested_while_attempts_remain",
        "test_onboarding_outcomes::test_dy7112_a_requeued_send_is_rediscovered_only_while_no_send_was_recorded_for_it",
        "test_onboarding_outcomes::test_dy7112_a_paused_staff_reply_qualifies_and_the_restore_hold_still_refuses_it",
        "test_onboarding_outcomes::test_dy7112_a_receipt_still_owed_after_the_challenge_is_answered_qualifies",
        "test_onboarding_outcomes::test_dy7112_the_immediate_hold_blocks_an_exempt_effect",
        "test_onboarding_outcomes::test_dy7112_a_withdrawal_held_for_an_ambiguous_identity_opens_a_staff_item",
        "test_onboarding_outcomes::test_dy7112_a_staff_message_to_a_member_resolves_to_the_held_member_effect",
        "test_onboarding_outcomes::test_dy7112_the_observer_attests_a_retried_assessment_with_its_own_earlier_attempt",
        "test_onboarding_outcomes::test_dy7112_the_observer_attests_a_requeued_receipt_only_until_a_send_is_recorded",
        "test_address_change::test_dy7112_the_challenge_is_refused_at_dispatch_when_another_case_now_holds_the_new_address",
        "test_dispatch_coverage::test_dy7112_held_on_policy_names_the_onboarding_registrys_held_effects_that_are_ledger_kinds",
        "test_source_role::test_dy7112_estate_retried_assessment_under_source_grants",
        "test_source_role::test_dy7112_estate_requeued_receipt_under_source_grants",
        "test_source_role::test_dy7112_the_source_role_reads_when_an_accepted_send_was_recorded",
        "test_source_role::test_dy7112_migration_0010_grants_exactly_its_columns_and_reverses_to_0009",
        "test_source_role::test_dy7112_migration_0010_refuses_when_the_source_role_is_missing",
    ],
    "nyf.3 the PydanticAI boundary: tool-less, uninstrumented specialists built at one site, on pydantic-ai-slim 2.77.0": [
        "test_live_safety::test_oc4_9_only_the_agent_module_builds_a_pydantic_ai_agent",
        "test_pydanticai_boundary::test_nyf3_no_agent_outside_tests_passes_tools_toolsets_mcp_capabilities_or_instrumentation",
        "test_pydanticai_boundary::test_nyf3_the_scanners_read_every_python_file_outside_tests",
        "test_pydanticai_boundary::test_nyf3_guard_1_fails_on_each_way_to_give_an_agent_tools_or_instrumentation",
        "test_pydanticai_boundary::test_nyf3_guard_1_passes_the_production_shape_and_ignores_unrelated_classes",
        "test_pydanticai_boundary::test_nyf3_guard_1_names_the_file_line_and_keyword",
        "test_pydanticai_boundary::test_nyf3_guard_2_fails_on_each_way_to_reach_instrumentation_logfire_or_mcp",
        "test_pydanticai_boundary::test_nyf3_guard_2_passes_what_the_specialists_import_today",
        "test_pydanticai_boundary::test_nyf3_guard_2_scans_only_the_named_packages_and_never_tests",
        "test_pydanticai_boundary::test_nyf3_guard_3_a_second_construction_site_changes_the_site_map",
        "test_pydanticai_boundary::test_nyf3_guard_3_a_second_construction_in_the_allowed_file_changes_the_site_map",
        "test_pydanticai_boundary::test_nyf3_guard_3_a_subclass_or_star_import_is_a_site_too",
        "test_pydanticai_boundary::test_nyf3_guard_4_each_production_agent_has_no_tools_toolsets_or_instrumentation",
        "test_pydanticai_boundary::test_nyf3_guard_4_reads_attributes_the_library_has",
        "test_pydanticai_boundary::test_nyf3_guard_4_fails_for_an_agent_with_a_tool",
        "test_pydanticai_boundary::test_nyf3_guard_4_fails_for_an_agent_with_a_toolset",
        "test_pydanticai_boundary::test_nyf3_guard_4_fails_for_an_agent_with_an_instrumentation_capability",
        "test_pydanticai_boundary::test_nyf3_guard_4_fails_for_an_instrumented_agent",
        "test_pydanticai_boundary::test_nyf3_guard_4_fails_when_instrument_all_is_on",
        "test_pydanticai_boundary::test_nyf3_guard_4_fails_for_a_stand_in_with_a_foreign_toolset",
        "test_pydanticai_boundary::test_nyf3_the_two_exempt_files_hold_exactly_the_agent_references_they_are_pinned_to",
        "test_pydanticai_boundary::test_nyf3_no_module_outside_tests_builds_an_instance_by_type_or_class_call",
        "test_pydanticai_boundary::test_nyf3_guard_3_fails_on_a_construction_through_type_or_class",
        "test_pydanticai_boundary::test_nyf3_guard_3_a_new_reference_in_an_exempt_file_changes_its_count",
        "test_pydanticai_boundary::test_nyf3_no_first_party_module_imports_or_uses_instrumentation_logfire_or_mcp",
        "test_pydanticai_boundary::test_nyf3_logfire_and_mcp_are_not_locked_dependencies",
        "test_pydanticai_boundary::test_nyf3_guard_2_reaches_every_first_party_package_and_never_tests",
        "test_pydanticai_boundary::test_nyf3_guard_3_fails_on_any_reference_to_an_agent_class_outside_the_allowed_file",
        "test_pydanticai_boundary::test_nyf3_guard_3_ordinary_code_is_not_a_reference",
        "test_pydanticai_boundary::test_nyf3_guard_3_the_allowed_file_is_exempt_and_nothing_else_is",
    ],
    "dy7.11.8 staff approval clears through the worker under a scoped receipt": [
        "test_staff_clearance::test_dy7118_a_staff_approval_without_a_receipt_queues_and_the_worker_waits",
        "test_staff_clearance::test_dy7118_a_double_submitted_staff_approval_is_one_row_and_one_effect",
        "test_staff_clearance::test_dy7118_the_operators_hold_and_an_ambiguous_identity_still_refuse_synchronously",
        "test_staff_clearance::test_dy7118_a_verified_existing_member_still_refuses_synchronously",
        "test_staff_clearance::test_dy7118_the_approver_is_recorded_on_the_request_the_event_and_the_queued_row",
        "test_staff_clearance::test_dy7118_the_approval_the_event_and_the_queued_row_commit_in_one_transaction",
        "test_staff_clearance::test_dy7118_the_discovery_scope_of_a_staff_approved_create_is_the_workers_guard_scope",
        "test_staff_clearance::test_dy7118_the_staff_screen_says_the_approval_was_accepted_and_awaits_history_clearance",
        "test_staff_clearance::test_dy7118_a_row_held_at_the_wait_limit_is_shown_as_held_for_an_authorized_release",
        "test_staff_clearance::test_dy7118_a_create_held_for_any_other_reason_is_shown_as_held_for_the_owner_never_the_system",
        "test_staff_clearance::test_dy7118_another_requests_row_never_changes_this_requests_screen",
        "test_staff_clearance::test_dy7118_a_checklist_approval_without_a_receipt_refuses_and_says_why",
        "test_dispatch_coverage::test_dy7118_every_claimless_guard_call_passes_staff_intent_or_is_a_listed_exception",
        "test_dispatch_coverage::test_dy7118_the_claim_scan_reads_each_way_a_call_omits_its_claim",
        "test_dispatch_coverage::test_dy7118_the_guard_refuses_a_staff_intent_for_a_claim_or_an_effect_that_is_not_discovered",
    ],
    "dy7.12.6 held mismatch replies held before slice G are offered the two-sided confirmation once, by an owner-run dry-run-first command (039 §3 Tier 1, §5 G)": [
        "test_address_change::test_dy7126_a_dry_run_writes_nothing_and_reports_the_candidate",
        "test_address_change::test_dy7126_apply_needs_an_approval_reference",
        "test_address_change::test_dy7126_a_held_pre_g_reply_gets_exactly_one_offer_and_a_second_apply_is_a_no_op",
        "test_address_change::test_dy7126_the_backfill_event_carries_the_approval_reference_and_actor",
        "test_address_change::test_dy7126_a_change_already_started_for_the_message_is_never_offered_twice",
        "test_address_change::test_dy7126_a_reply_no_longer_held_as_a_mismatch_is_not_offered",
        "test_address_change::test_dy7126_a_resolved_staff_item_is_not_offered",
        "test_address_change::test_dy7126_a_paused_case_is_not_offered",
        "test_address_change::test_dy7126_a_later_trusted_reply_from_the_applicant_is_not_offered",
        "test_address_change::test_dy7126_a_question_answered_elsewhere_is_not_offered",
        "test_address_change::test_dy7126_a_late_stage_case_is_reported_and_opens_nothing",
        "test_address_change::test_dy7126_an_address_another_case_holds_is_reported_and_never_opens_a_hold",
        "test_address_change::test_dy7126_a_pending_change_on_the_case_blocks_the_offer",
        "test_address_change::test_dy7126_the_change_limit_blocks_the_offer",
        "test_address_change::test_dy7126_a_reply_that_start_would_never_act_on_is_not_eligible",
        "test_address_change::test_dy7126_a_lapse_from_a_late_stage_is_late_but_one_from_questions_is_not",
        "test_address_change::test_dy7126_a_terminal_case_is_closed_and_a_case_without_a_verified_address_is_not_offered",
        "test_address_change::test_dy7126_a_failure_on_one_message_is_counted_by_class_name_and_fails_the_run",
    ],
}

# Cases with no pytest evidence of their own: shown only by a live script (026 section 16).
P6_LIVE_ONLY = {
    "TEST-P6-27": "scripts/staging_check.sh, the dark deploy",
}


# --- the evidence register (9kg.44) -------------------------------------------------------------------------------
#
# A gate count can be read as more than it proves: a PASS on a case whose tests pin only the code's shape, or a case
# whose live clauses are still open, prints like any other. The register records, per P6 case, how each clause is
# shown, so tests/conftest.py prints partial and live-only cases apart from PASS and writes register.json at the end
# of a full run for the go/no-go package. It is data the report reads, not prose: check_register() refuses a missing
# entry, an unknown proof type or drill, a partial case without its residual or boundary, and a non-pytest proof
# without a commit or run id; tests/test_acceptance.py checks it reproduces after-action report 028 section 4 (21
# proven, one of them on a stand-in, and 17 partly). Historical counts stay historical in the AARs.
#
# Entry fields (`evidence()` fills what may default; there are no optimistic defaults for the rest):
#   proofs       how the case is shown, in order: "pytest" (the gated run), ("drill", "scripts/<name>.sh") (a live
#                drill on the staging stack, recorded in 026 section 16; DRILLS carries its revision and record), or
#                ("inspected" | "canary" | "walkthrough", <what>, <commit or run id>, <record>). Default: ["pytest"].
#   pytest       what the gated tests show: "behaviour" (default) or "shape" (they pin the code's shape; the
#                behaviour is a drill's, so a PASS is not behaviour evidence on its own; 028 section 4).
#   environment  where the pytest proof ran (default TEST_ENVIRONMENT). A drill's is DRILL_ENVIRONMENT unless the
#                drill proof names its own as a third element, ("drill", "scripts/<name>.sh", <environment>) (9kg.64).
#   partial      None (every clause shown) or the residual bead that carries the clauses not yet shown.
#   residual     what is not yet shown (required with `partial`).
#   note         anything the counts must not hide (a stand-in, an owner-set target).
#   since_028    required when a case's completeness differs from 028 section 4: which bead and pull request moved it.
# The approval boundary is derived: GATE-STAGING for a full case, or the earliest boundary the residual bead blocks
# (RESIDUAL_BOUNDARIES, from 029 section 13.1) for a partial one.
PROOF_TYPES = ("pytest", "drill", "inspected", "canary", "walkthrough")
TEST_ENVIRONMENT = "test containers (CI and scripts/test.sh)"
DRILL_ENVIRONMENT = "staging stack on the dev box"
# The drill scripts: the commit whose 026 section 16 record holds the drill's result, and that record.
DRILLS = {
    "scripts/staging_check.sh": {
        "revision": "a5a19fd",
        "record": "026 section 16, 6B.11 part 1 (PR #75); the dark deploy at 2cb12cf (PR #79)",
    },
    "scripts/deploy_drill.sh": {
        "revision": "74cbb53",
        "record": "026 section 16, 6B.10 (PR #73); batch 2 at main (PRs #82 to #85); 9kg.63 under invitation-only intake",
    },
    "scripts/alert_drill.sh": {
        "revision": "ae10624",
        "record": "026 section 16, 6B.12 (PR #77)",
    },
    "scripts/restore_drill.sh": {
        "revision": "0211ce9",
        "record": "026 section 16, 6B.13 (PR #78); the 9kg.34 custody leg; "
        "the 9kg.25 erasure-replay legs (PR #103); re-run on main at 0211ce9, 76 PASS",
    },
    "scripts/cutover_rehearsal.sh": {
        "revision": "2cb12cf",
        "record": "026 section 16, 6B.11 part 3 (PR #79)",
    },
}
RESIDUAL_BOUNDARIES = {  # the earliest boundary each residual bead blocks (029 section 13.1)
    "9kg.27": "the provider canaries (9kg.31.1 to .3)",
    "9kg.28": "the dark deploy (9kg.31.5)",
    "9kg.39": "enabling fetching",
    "9kg.31.5": "the go/no-go (9kg.31.6)",
}
REVISION = re.compile(r"^([0-9a-f]{7,40}|[0-9]{8,})$")  # a commit, or a workflow run id
STAGING_CHECK, DEPLOY_DRILL, ALERT_DRILL, RESTORE_DRILL, CUTOVER = (
    ("drill", "scripts/staging_check.sh"),
    ("drill", "scripts/deploy_drill.sh"),
    ("drill", "scripts/alert_drill.sh"),
    ("drill", "scripts/restore_drill.sh"),
    ("drill", "scripts/cutover_rehearsal.sh"),
)
# 9kg.64: the cutover rehearsal ran against a stand-in Learn site, so that proof, not the pytest one, says so.
CUTOVER_ON_STAND_IN = (
    *CUTOVER,
    "a stand-in Learn site beside the staging stack on the dev box",
)
ATTESTATION_RUN = (
    "inspected",
    "image run 39780920293 on main: build, content check, SBOM, scan and attestation",
    "178da42",
    "028 section 4; GitHub Actions run 39780920293",
)
BUZZ_DELIVERY = (
    "canary",
    "one real delivery read back from Buzz",
    "ae10624",
    "026 section 16, 6B.12 (PR #77)",
)
P6_EVIDENCE = {
    "TEST-P6-01": {
        "proofs": ["pytest", STAGING_CHECK, ATTESTATION_RUN],
        "partial": "9kg.28",
        "residual": "verifying the attestation on the host with the force-command",
    },
    "TEST-P6-02": {"proofs": ["pytest", STAGING_CHECK]},
    "TEST-P6-03": {"proofs": ["pytest"]},
    "TEST-P6-04": {"proofs": ["pytest", STAGING_CHECK]},
    "TEST-P6-05": {"proofs": ["pytest", STAGING_CHECK, DEPLOY_DRILL]},
    "TEST-P6-06": {"proofs": ["pytest", STAGING_CHECK]},
    "TEST-P6-07": {"proofs": ["pytest", STAGING_CHECK]},
    "TEST-P6-08": {"proofs": [DEPLOY_DRILL, "pytest"], "pytest": "shape"},
    "TEST-P6-09": {"proofs": ["pytest", DEPLOY_DRILL]},
    "TEST-P6-10": {
        "proofs": ["pytest", DEPLOY_DRILL],
        "since_028": "9kg.37 (PR #84): the receipt is a gate; a mismatch refuses the deploy, drilled 60 of 60",
    },
    "TEST-P6-11": {
        "proofs": ["pytest", STAGING_CHECK],
        "partial": "9kg.28",
        "residual": "tmpfs for the secret files on the host",
    },
    "TEST-P6-12": {"proofs": ["pytest", STAGING_CHECK]},
    "TEST-P6-13": {
        "proofs": ["pytest", STAGING_CHECK],
        "partial": "9kg.27",
        "residual": "the webhook secret, mounted only at the pilot",
    },
    "TEST-P6-14": {"proofs": ["pytest", STAGING_CHECK]},
    "TEST-P6-15": {
        "proofs": ["pytest", STAGING_CHECK],
        "partial": "9kg.28",
        "residual": "the named-device network restriction",
    },
    "TEST-P6-16": {
        "proofs": ["pytest", STAGING_CHECK],
        "partial": "9kg.27",
        "residual": "live enabled refusals, size and source limits",
    },
    "TEST-P6-17": {"proofs": ["pytest", ALERT_DRILL]},
    "TEST-P6-18": {
        "partial": "9kg.27",
        "residual": "live, once staging has inbound mail (the pilot)",
    },
    "TEST-P6-19": {
        "proofs": ["pytest", ALERT_DRILL],
        "partial": "9kg.27",
        "residual": "the uncertain send and custody states live",
    },
    "TEST-P6-20": {"proofs": ["pytest", ALERT_DRILL]},
    "TEST-P6-21": {
        "proofs": ["pytest", RESTORE_DRILL],
        "partial": "9kg.28",
        "residual": (
            "the failed run's alert from the scheduled job; the custody key directories shown absent"
            " from every backup set of the live chain, the off-site object-locked copy included"
            " (9kg.34; the repository drill cannot reach that leg)"
        ),
    },
    "TEST-P6-22": {
        "proofs": ["pytest", RESTORE_DRILL],
        "note": "times measured; the owner sets the RPO and RTO targets",
    },
    "TEST-P6-23": {"proofs": ["pytest", RESTORE_DRILL]},
    "TEST-P6-24": {
        "proofs": [DEPLOY_DRILL, "pytest"],
        "pytest": "shape",
        "since_028": "9kg.37 (PR #84): a stale backup receipt and another deploy's backup are refused, drilled",
    },
    "TEST-P6-25": {
        "proofs": [RESTORE_DRILL, DEPLOY_DRILL, "pytest"],
        "pytest": "shape",
        "since_028": "9kg.38 (PR #84): the N+1 expand reverted to N on the expanded schema and a contract revert "
        "refused, drilled 60 of 60; drilled 60 of 60 again under invitation-only intake (9kg.63)",
    },
    "TEST-P6-26": {
        "proofs": [CUTOVER_ON_STAND_IN, "pytest"],
        "pytest": "shape",
        "note": "proven on a stand-in Learn site; the live Learn read awaits its preconditions and the owner's go",
    },
    "TEST-P6-27": {"proofs": [STAGING_CHECK]},
    # 9kg.39: the proxy denies production hosts by name and by resolved address (synthetic list and a public stand-in);
    # what remains is the operator-supplied list of the estate's real hosts, mounted on the host. Its host work is a
    # 9kg.28 item, but the residual stays on 9kg.39 so it blocks enabling fetching, the boundary it gates (PR #101).
    "TEST-P6-28": {
        "proofs": ["pytest", STAGING_CHECK],
        "partial": "9kg.39",
        "residual": "the operator-supplied deny list of the estate's real production hosts, mounted on the "
        "host and refusing a canary from it (host item in 9kg.28)",
    },
    "TEST-P6-29": {
        "proofs": ["pytest", RESTORE_DRILL],
        "since_028": "9kg.25 (PR #103): erasures are replayed from the durable record before the review and "
        "the lift, drilled through a real erasure after the backup and the restore of the older set",
    },
    "TEST-P6-30": {"proofs": ["pytest", STAGING_CHECK]},
    "TEST-P6-31": {
        "proofs": ["pytest", STAGING_CHECK],
        "pytest": "shape",
        "partial": "9kg.28",
        "residual": "the deploy force-command on the host",
    },
    "TEST-P6-32": {"proofs": ["pytest", STAGING_CHECK]},
    "TEST-P6-33": {"proofs": ["pytest", STAGING_CHECK]},
    "TEST-P6-34": {
        "partial": "9kg.27",
        "residual": "live, with the webhook mounted at the pilot",
    },
    "TEST-P6-35": {
        "proofs": ["pytest", RESTORE_DRILL, ALERT_DRILL, DEPLOY_DRILL],
        "partial": "9kg.31.5",
        "residual": "the receipt step's scan on a host (9kg.40 built it; CI runs it over the committed evidence, "
        "the deploy drill ran it on the dev box); not yet wired: restore-drill and scheduled backup "
        "receipts, alert text (codes only by construction)",
    },
    "TEST-P6-36": {
        "partial": "9kg.27",
        "residual": "the administrator's password and provider tokens (procedures only, 027)",
    },
    "TEST-P6-37": {"proofs": ["pytest", ATTESTATION_RUN]},
    "TEST-P6-38": {"proofs": ["pytest", ALERT_DRILL, BUZZ_DELIVERY]},
}


class RegisterError(ValueError):
    pass


def gates():
    """The gates in report order: (title, gate, numbered cases, supporting groups). Read at call time, so a probe
    that replaces the module's maps is reported by the same code."""
    return (
        ("first-slice acceptance (005 S1.7)", "GATE-S1", CASES, SUPPORTING),
        ("P2 correspondence acceptance (016 section 7)", "GATE-P2", P2_CASES, {}),
        (
            "P3 evidence and assessment acceptance (018 section 9)",
            "GATE-P3",
            P3_CASES,
            P3_SUPPORTING,
        ),
        (
            "P4 agreements acceptance (021 section 12)",
            "GATE-P4",
            P4_CASES,
            P4_SUPPORTING,
        ),
        (
            "P5 provisioning acceptance (023 section 9)",
            "GATE-P5",
            P5_CASES,
            P5_SUPPORTING,
        ),
        (
            "P6 staging acceptance (026 section 11; evidence register 9kg.44; live evidence in 026 section 16)",
            "GATE-STAGING",
            P6_CASES,
            P6_SUPPORTING,
        ),
    )


def groups():
    """Every gated group (numbered cases and supporting groups of every gate) mapped to its tests."""
    merged = {}
    for _, _, cases, supporting in gates():
        merged.update(cases)
        merged.update(supporting)
    return merged


def _proof(case: str, raw, environment: str) -> dict:
    if raw == "pytest":
        return {
            "type": "pytest",
            "where": "the gated tests",
            "environment": environment,
            "revision": "this run",
            "record": "the per-gate report of this run",
        }
    kind, where, *rest = raw
    if kind not in PROOF_TYPES:
        raise RegisterError(f"{case}: unknown proof type {kind!r}")
    if kind == "drill":
        if where not in DRILLS:
            raise RegisterError(f"{case}: unknown drill script {where!r}")
        if len(rest) > 1 or (
            rest and not (isinstance(rest[0], str) and rest[0].strip())
        ):
            raise RegisterError(
                f"{case}: a drill proof takes at most its own environment, a non-empty text"
            )
        return {
            "type": kind,
            "where": where,
            "environment": rest[0] if rest else DRILL_ENVIRONMENT,
            **DRILLS[where],
        }
    if len(rest) != 2 or not REVISION.match(rest[0]) or not rest[1]:
        raise RegisterError(
            f"{case}: a {kind} proof needs a commit or run id and a record"
        )
    return {
        "type": kind,
        "where": where,
        "environment": "recorded",
        "revision": rest[0],
        "record": rest[1],
    }


def evidence(case: str) -> dict:
    """The register entry for a P6 case, defaults filled only where the register allows them; a missing entry, an
    unknown script or proof type, a partial case without its residual or a residual bead without a boundary raise."""
    if case not in P6_EVIDENCE:
        raise RegisterError(f"{case}: no evidence register entry")
    entry = P6_EVIDENCE[case]
    environment = entry.get("environment", TEST_ENVIRONMENT)
    proofs = [_proof(case, raw, environment) for raw in entry.get("proofs", ["pytest"])]
    if not proofs:
        raise RegisterError(f"{case}: no proofs")
    partial = entry.get("partial")
    if partial and not entry.get("residual"):
        raise RegisterError(f"{case}: partial without a residual")
    if partial and partial not in RESIDUAL_BOUNDARIES:
        raise RegisterError(
            f"{case}: residual bead {partial} has no boundary in RESIDUAL_BOUNDARIES"
        )
    has_pytest = any(p["type"] == "pytest" for p in proofs)
    return {
        "case": case,
        "proofs": proofs,
        "pytest": entry.get("pytest", "behaviour") if has_pytest else None,
        "completeness": "partial" if partial else "full",
        "partial": partial,
        "residual": entry.get("residual"),
        "boundary": RESIDUAL_BOUNDARIES[partial] if partial else "GATE-STAGING",
        "note": entry.get("note"),
    }


def check_register() -> list[str]:
    """Every problem with the register as data: a case without an entry, an entry without a case, a live-only case
    with a pytest proof or a gated case without one, and whatever evidence() refuses."""
    cases = {*P6_CASES, *P6_LIVE_ONLY}
    problems = [
        f"{case}: entry without a case" for case in sorted(set(P6_EVIDENCE) - cases)
    ]
    for case in sorted(cases):
        try:
            row = evidence(case)
        except RegisterError as exc:
            problems.append(str(exc))
            continue
        if (row["pytest"] is None) != (case in P6_LIVE_ONLY):
            problems.append(
                f"{case}: a live-only case has no pytest proof and a gated case has one"
            )
        if row["pytest"] not in (None, "behaviour", "shape"):
            problems.append(f"{case}: pytest must be behaviour or shape")
    return problems


def register(statuses: dict) -> list[dict]:
    """The P6 register rows for one run: each numbered case with this run's gate result (LIVE ONLY for a case with
    no pytest evidence, which is never a pytest result), in case order. A case is proven by this run only when it is
    full, its gate result is PASS and its tests show behaviour, not shape."""
    rows = []
    for case in sorted({*P6_CASES, *P6_LIVE_ONLY}):
        row = evidence(case)
        row["result"] = (
            "LIVE ONLY" if case in P6_LIVE_ONLY else statuses.get(case, "NOT RUN")
        )
        row["proven_this_run"] = (
            row["completeness"] == "full"
            and row["result"] == "PASS"
            and row["pytest"] == "behaviour"
        )
        rows.append(row)
    return rows


def summarise(rows: list[dict]) -> dict:
    """What the counts must say apart from PASS: full and partial cases, how many this run proved, the live-only
    and shape-only cases, and the residual beads with their cases."""
    residual = {}
    for row in rows:
        if row["partial"]:
            residual.setdefault(row["partial"], []).append(row["case"])
    return {
        "full": sum(r["completeness"] == "full" for r in rows),
        "partial": sum(r["completeness"] == "partial" for r in rows),
        "proven_this_run": sum(r["proven_this_run"] for r in rows),
        "live_only": [r["case"] for r in rows if r["result"] == "LIVE ONLY"],
        "shape_only": [r["case"] for r in rows if r["pytest"] == "shape"],
        "residual": residual,
    }


def key(nodeid: str) -> str:
    """'tests/test_x.py::test_name[param]' -> 'test_x::test_name' (the function: every instance)."""
    return instance_key(nodeid).split("[", 1)[0]


def instance_key(nodeid: str) -> str:
    """'tests/test_x.py::test_name[param]' -> 'test_x::test_name[param]' (one instance)."""
    path, _, name = nodeid.partition("::")
    return f"{path.rsplit('/', 1)[-1].removesuffix('.py')}::{name}"


def write_register(statuses, path, commit, exit_status, image_digest=None):
    """The same atomic evidence register for local full runs and a verified CI shard union."""
    rows = register(statuses)
    gate_counts = {}
    for _, gate, cases, supporting in gates():
        gate_counts[gate] = {
            kind: {
                s: [statuses[g] for g in groups].count(s)
                for s in ("PASS", "FAIL", "INCOMPLETE", "NOT RUN")
            }
            for kind, groups in (("numbered", cases), ("supporting", supporting))
        }
    # Written beside the target and moved into place (PR #95 review), so a reader never sees a half-written file.
    temporary = path + ".tmp"
    with open(temporary, "w", encoding="utf-8") as out:
        json.dump(
            {
                "gate": "GATE-STAGING",
                "commit": commit,
                "exit_status": exit_status,
                "image_digest": image_digest,
                "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "rows": rows,
                "summary": summarise(rows),
                "supporting": {group: statuses[group] for group in P6_SUPPORTING},
                "gates": gate_counts,
            },
            out,
            indent=1,
            sort_keys=True,
        )
    os.replace(temporary, path)
    return path
