# Requirements → tests

| ID | Requirement | Tests |
|----|-------------|-------|
| REQ-1 | A session belongs to one tenant. A request naming another tenant gets **403** and no data. | `test_naming_another_tenant_is_forbidden` (3 roles × 2 endpoints), `test_unknown_tenant_is_also_forbidden`, `test_cross_tenant_request_is_refused_on_the_wire` |
| REQ-2 | Without a tenant in the request, the report uses the session's tenant. | `test_default_scope_is_the_session_tenant`, `test_a_report_never_contains_another_tenants_rows` (property) |
| REQ-3 | Admins see only their own tenant's users and cannot create or delete users elsewhere. Deleting another tenant's user returns **404**, so no id is leaked. | `test_user_list_shows_own_tenant_only`, `test_admin_cannot_create_user_in_another_tenant`, `test_deleting_another_tenants_user_looks_like_not_found` |
| REQ-4 | There is no public sign-up. Only a tenant admin creates accounts. | `test_there_is_no_public_sign_up`, `test_non_admin_cannot_create_users`, `test_openapi_lists_no_register_route` |
| REQ-5 | A new account needs a valid email (normalised and unique), a password of at least 12 characters and at least one known role. | `test_bad_user_data_is_rejected`, `test_password_of_exactly_twelve_characters_is_accepted`, `test_email_is_normalised`, `test_duplicate_email_conflicts_even_across_case` |
| REQ-6 | Analysts never see cost, margin or customer email. Admins and managers see every field. | `test_analyst_default_view_hides_sensitive_fields`, `test_analyst_asking_for_a_sensitive_field_is_refused`, `test_sensitive_fields_need_a_privileged_role` (property) |
| REQ-7 | The date range is inclusive, the end must not come before the start, and the range covers at most 366 days. | `test_span_boundaries`, `test_reversed_range_is_rejected`, `test_dates_on_both_ends_are_included`, `test_full_year_in_a_leap_year_is_allowed` |
| REQ-8 | The preview shows at most 50 rows but counts and totals every row. Export holds every row and matches the preview. | `test_preview_is_capped_but_counts_everything`, `test_export_csv_matches_preview`, `test_end_to_end_admin_flow` |
| REQ-9 | Exported text cells cannot run spreadsheet formulas. | `test_formula_cells_are_neutralised`, `test_export_neutralises_formula_in_product_names`, `test_no_exported_text_cell_can_start_a_formula` (property) |
| REQ-10 | Login does not reveal whether an email exists. Five failures in 15 minutes lock the account. | `test_wrong_password_and_unknown_email_look_the_same`, `test_fifth_failure_locks_even_the_right_password`, `test_lock_lifts_after_fifteen_minutes` |
| REQ-11 | Sessions expire after 8 hours. Logout ends only the current session. | `test_session_expires_after_eight_hours`, `test_logout_ends_only_that_session` |
| REQ-12 | Password reset gives the same reply for any email. The reset code works once, expires after 30 minutes and cancels older codes. A successful reset signs out every session of that user. | `test_forgot_password_gives_the_same_reply_either_way`, `test_reset_code_works_only_once`, `test_reset_code_expires_after_thirty_minutes`, `test_new_request_cancels_the_older_code`, `test_full_reset_flow` |
| REQ-13 | A failed reset changes nothing. | `test_weak_new_password_leaves_everything_unchanged` |
| REQ-14 | Passwords are stored only as salted hashes. Session and reset tokens are stored only as digests. | `test_password_is_stored_hashed`, `test_plaintext_never_appears_in_hash`, `test_tokens_are_unique_and_only_digest_is_kept` |
