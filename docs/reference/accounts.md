# Accounts

The rules that [the provider](../architecture/accounts.md) follows, and the tests that prove each of them.
They are in `application/auth/tests/`.

They are ours, beside the ones with Authlib and joserfc, two client libraries that share no code with the
provider but `cryptography`.

On 25 December 2026, the conformance suite of the OpenID Foundation (5.3.6) was also run, on a workstation,
against this code: the plans "config", "basic", "RP-initiated logout" and "back-channel logout". No check
failed. This is a run of ours: nobody else looked at it. What it does not say:

- its "basic" plan sends no PKCE, that the provider requires: a proxy of the test added it;
- it warns that there is no claim `name`, and that a token in a body is not accepted at `/userinfo`. Neither is
  required (OpenID Connect Core 5.3.2, RFC 6750 2.2): the provider knows no name, and the header is enough;
- it skips five modules, for what the provider does not offer: the scopes `profile`, `address` and `phone`, all
  of them at once, and the request in a JWT;
- some of its modules only take a picture of a page, for somebody to look at;
- it has nothing for the devices, the personal tokens, the roles, the introspection nor the console. Only our tests do.

## The code to read first

What decides who enters, in `application/auth/src/vps_auth/`:

| Files | What they decide |
| --- | --- |
| `protocol/` | which requests, addresses, clients and tokens are right, without HTTP nor database |
| `grants.py`, `sign_ins.py`, `devices.py`, `personal_tokens.py` | who gets a token, once, and when it stops being worth something |
| `groups.py`, `factors.py` | the roles of a person, and when a second factor is required |
| `console/access.py` | who enters the console, and what each change needs |
| `applications.py`, `changes.py` | which applications exist, and what a change does to them |
| `accounts.py`, `addresses.py`, `passkeys.py`, `passwords.py`, `totp.py` | how a person proves who they are |
| `keyring.py`, `vault.py` | the keys |
| `service.py`, `watch.py`, `outbox.py`, `sending.py`, `web/context.py`, `web/connections.py`, `web/lines.py` | the limits, the cookies, the forms, the address of who calls, who is answered first, what is an attack, which emails wait and leave |
| `web/protocol.py`, `web/pages.py` | what each address does with all of it |

The rest (the pages, the emails, the settings, the migrations) shows or carries.

## The protocol

| Rule | From | Test |
| --- | --- | --- |
| An error never sends the browser to an address that is not declared | RFC 6749 4.1.2.1 | `test_the_browser_never_goes_to_an_unknown_address`, `test_an_error_never_goes_to_an_unknown_address` |
| The addresses are compared character by character | RFC 9700 4.1.3 | `test_only_the_declared_address_is_accepted`, `test_one_more_character_makes_another_address` |
| No implicit, password or client credentials grant | RFC 9700 2.1.2, 2.4 | `test_the_other_errors_go_back_to_the_client`, `test_a_code_needs_everything_it_was_given_with` |
| PKCE is required, with S256 | RFC 7636 4, RFC 9700 2.1.1 | `test_pkce_is_required`, `test_the_example_of_rfc_7636`, `test_another_verifier_is_refused` |
| A parameter given twice is an error | RFC 6749 3.1 | `test_a_repeated_parameter_is_an_error` |
| The answer names the issuer | RFC 9207 2 | `test_a_sign_in_goes_from_the_application_and_back`, `test_an_error_goes_back_with_the_state_and_the_issuer` |
| `prompt`, `max_age` and `id_token_hint` are followed | OpenID Connect Core 3.1.2.1 | `test_when_the_user_signs_in`, `test_a_new_sign_in_is_asked_once`, `test_an_application_can_ask_without_a_page`, `test_a_hint_for_somebody_else_asks_again`, `test_somebody_else_than_the_one_who_was_asked`, `test_no_page_goes_around_a_new_sign_in` |
| The user accepts what an application learns | OpenID Connect Core 3.1.2.4 | `test_the_user_accepts_another_application_once`, `test_when_the_user_consents` |
| The page names where the person goes and the services that the application can call, and one more is asked again | OpenID Connect Core 3.1.2.4 | `test_the_consent_shows_where_people_really_go`, `test_the_consent_names_what_the_application_can_call`, `test_a_consent_is_for_what_its_page_said`, `test_a_page_that_is_too_old_accepts_nothing`, `test_a_device_gets_what_its_page_said`, `test_the_page_names_what_the_device_can_call` |
| A code works once, for one application, with its address and its verifier | RFC 6749 4.1.3 | `test_a_code_needs_everything_it_was_given_with`, `test_a_code_is_for_one_application`, `test_a_code_ends` |
| A code used again ends what it gave | RFC 6749 4.1.2 | `test_a_code_used_again_ends_what_it_gave`, `test_only_one_of_many_requests_at_the_same_time_wins` |
| A refresh token works once; its reuse ends both | RFC 9700 4.14.2 | `test_a_refresh_token_used_again_ends_the_grant`, `test_only_one_of_many_requests_at_the_same_time_wins` |
| A refresh token never gives more than before | RFC 6749 6 | `test_a_refresh_token_never_gives_more` |
| A client proves who it is, in one way | RFC 6749 2.3 | `test_a_client_must_prove_who_it_is`, `test_a_client_proves_who_it_is_in_one_way`, `test_a_secret_cannot_be_guessed` |
| The ID token has its claims, and its `nonce` | OpenID Connect Core 2, 3.1.3.7 | `test_an_id_token_says_what_openid_connect_asks`, `test_an_independent_client_signs_somebody_in` |
| The access token has its claims and its type | RFC 9068 2 | `test_an_access_token_says_what_rfc_9068_asks`, `test_a_kind_is_never_taken_for_another` |
| The algorithm and the key are never the ones that a token chooses | RFC 9068 4, RFC 8725 3.1 | `test_a_forged_token_is_refused`, `test_any_change_of_the_signature_is_refused` |
| The keys change and overlap | OpenID Connect Core 10.1.1 | `test_the_keys_change_and_overlap`, `test_two_processes_make_one_key` |
| A token is only read in its header: 2.1 is required, 2.2 and 2.3 are not | RFC 6750 2, OpenID Connect Core 5.3.1 | `test_a_token_goes_in_its_header_only`, `test_only_the_header_brings_a_token` |
| A claim that does not exist is left out, and is not promised | OpenID Connect Core 5.3.2 | `test_the_provider_does_not_promise_a_name` |
| Either token can be revoked by its application | RFC 7009 2.1 | `test_either_token_can_be_revoked` |
| A caller only learns about the tokens that are for it | RFC 7662 2.2, 4 | `test_who_receives_a_token_learns_what_it_is`, `test_a_caller_only_learns_about_its_own_tokens`, `test_only_access_tokens_are_active` |
| An application signs its user out, and another site cannot | RP-Initiated Logout 2, 3 | `test_an_application_signs_out_its_user`, `test_the_user_goes_back_after_a_sign_out`, `test_another_site_cannot_sign_somebody_out`, `test_who_says_yes_goes_back_to_the_application`, `test_the_answer_leads_to_a_declared_address_only` |
| The applications are told that a session ended | Back-Channel Logout 2.3, 2.4, 2.5 | `test_the_applications_are_told_that_a_session_ended`, `test_an_application_that_gave_its_tokens_back_is_told_too`, `test_an_application_that_never_answers_is_given_up` |
| `acr_values` is followed, and `acr` and `amr` say how the person signed in | OpenID Connect Core 2, 3.1.2.1 | `test_an_application_can_ask_for_a_factor`, `test_a_token_says_how_its_own_sign_in_was` |
| A device gets its tokens once somebody accepted it, and once only | RFC 8628 3.4, 3.5 | `test_a_device_gets_its_tokens_once_it_is_accepted`, `test_only_one_of_many_polls_gets_the_tokens`, `test_only_one_answer_counts` |
| A device waits, is slowed down, refused, or too late | RFC 8628 3.5 | `test_a_device_that_asks_too_often_is_slowed_down`, `test_a_device_that_was_refused_is_told`, `test_a_code_ends` |
| Its code cannot be guessed | RFC 8628 5.1, 6.1 | `test_a_code_cannot_be_guessed`, `test_the_requests_of_an_address_are_counted` |
| A link accepts nothing, and the page says who asks | RFC 8628 3.3.1, 5.4 | `test_opening_the_link_accepts_nothing`, `test_a_program_without_a_browser` |
| A client without a secret has this grant only | RFC 6749 2.1, RFC 8628 3.1 | `test_a_client_without_a_secret_has_one_grant_only` |
| Its refresh token works once; its reuse ends both | RFC 9700 4.14.2 | `test_a_refresh_token_of_a_device_works_once` |
| Only a client of the settings that has the right may send a password | OAuth 2.0 for First-Party Applications (draft 04) 5, 9.1, 9.4 | `test_only_an_application_that_is_declared_for_it`, `test_only_with_its_secret`, `test_the_sign_up_is_for_the_same_applications` |
| The second step is bound to the first | the same, 9.6 | `test_an_unfinished_sign_in_is_for_one_request` |
| The discovery only names what exists | OpenID Connect Discovery 3, RFC 8628 4 | `test_the_discovery_only_names_what_exists`, `test_the_discovery_names_it_only_when_a_client_has_it` |

## The accounts

| Rule | Test |
| --- | --- |
| A token is refused at the next request after a sign-out, a closed session, a new password, a disabled or deleted account | `test_a_token_is_refused_at_the_next_request`, `test_a_sign_out_counts_at_once_everywhere` |
| The api refuses when nobody answers | `test_without_the_provider_the_api_refuses` |
| Nothing is accepted without the database | `test_nothing_is_accepted_without_the_database` |
| Nothing tells whether an address has an account | `test_nothing_tells_whether_an_address_has_an_account`, `test_an_unknown_account_takes_as_much_work`, `test_a_false_cookie_does_not_tell_who_has_an_account` |
| The tries are counted, also when they come together | `test_a_password_cannot_be_guessed`, `test_one_address_cannot_try_many_accounts`, `test_a_large_network_does_not_guess_without_end`, `test_the_tries_at_the_same_time_are_all_counted`, `test_a_second_factor_cannot_be_guessed` |
| Who calls cannot choose its address | `test_the_caller_cannot_choose_its_address` |
| What reaches the database is slower for a stranger, and the settings say how much | `test_a_stranger_waits_sooner_for_what_reaches_the_database`, `test_a_large_network_has_a_few_times_what_one_address_has`, `test_the_owner_of_the_service_chooses_the_limits`, `test_tokens_that_are_worth_nothing_are_counted` |
| Requests that wait are always a small number, bodies too | `test_what_is_left_without_an_answer_is_always_a_small_number`, `test_bodies_that_do_not_come_leave_for_the_next_ones` |
| Without the address of who calls, nothing is answered | `test_a_request_without_the_address_of_who_calls_is_refused` |
| The form of another site is refused, and the one of who was signed in before | `test_a_form_of_another_site_is_refused`, `test_a_page_does_nothing_to_who_signed_in_since` |
| The pages lead nowhere else | `test_the_carried_request_leads_nowhere_else` |
| The cookies and the pages are protected | `test_the_cookies_and_the_pages_are_protected`, `test_what_is_typed_is_never_html` |
| A session is new at each sign-in, and ends | `test_a_session_is_new_at_each_sign_in`, `test_a_session_ends` |
| A code of an authenticator works once (RFC 6238 5.2) | `test_a_second_factor_is_asked_after_the_password`, `test_a_code_works_once_even_at_the_same_time`, `test_the_codes_of_rfc_6238` |
| A second factor needs the password first, and a new password keeps it | `test_the_second_factor_needs_the_password_first`, `test_a_new_password_does_not_remove_the_second_factor` |
| A passkey answers to one name, one browser, once | `test_a_passkey_that_is_not_right_is_refused`, `test_an_answer_works_once`, `test_an_answer_is_for_one_browser` |
| A service can read at `/userinfo` what the application knows, and the page says it | `test_a_service_can_read_what_the_application_knows` |
| A link works once, and ends | `test_a_link_works_once_even_at_the_same_time`, `test_a_link_ends`, `test_only_the_last_link_works` |
| A stranger does not delay a recovery with the emails that they ask for | `test_a_stranger_does_not_delay_a_recovery`, `test_a_known_browser_has_its_own_emails`, `test_a_mailbox_cannot_be_filled` |
| What is sensitive needs a recent sign-in | `test_what_is_sensitive_needs_a_recent_sign_in` |
| The database has no code, token or private key in clear | `test_the_database_only_has_hashes`, `test_the_private_keys_are_encrypted`, `test_the_secret_of_the_authenticator_is_encrypted`, `test_the_emails_that_wait_open_nothing` |
| What is encrypted and cannot be read is refused, and told | `test_a_factor_that_cannot_be_read_is_never_passed_over`, `test_a_new_factor_that_cannot_be_read_is_made_again`, `test_without_a_key_that_can_be_read_no_token_is_worth_anything` |
| After a leak, one command ends everything, or nothing | `test_after_a_leak_one_command_ends_everything`, `test_nothing_that_was_begun_survives_the_command` |
| An email only leaves in TLS, to the right server | `test_an_email_only_goes_in_tls` |
| An email has the same facts in its two versions, no remote content, and no value that becomes HTML | `test_both_versions_say_the_same`, `test_the_html_only_links_to_our_address`, `test_a_value_stays_text`, `test_a_header_has_one_line` |
| An application learns its own roles, as they are now | `test_an_application_only_learns_its_own_roles`, `test_a_role_that_was_taken_away_is_gone_at_once`, `test_the_administrator_has_no_role_in_the_applications` |
| A required factor is asked, counts at once, and cannot be removed | `test_an_administrator_always_needs_a_factor`, `test_a_rule_that_changes_counts_at_once`, `test_the_last_factor_stays_while_an_application_needs_it`, `test_a_factor_that_is_required` |
| A personal token is for one service, and never has more than its owner | `test_a_token_is_for_one_service`, `test_a_token_never_has_more_than_its_owner`, `test_a_token_never_has_more_than_what_was_chosen` |
| It opens nothing of the provider, and needs a recent sign-in to be made | `test_a_token_opens_nothing_of_the_provider`, `test_a_token_needs_a_recent_sign_in_and_the_factor` |
| It ends with a new password, not with the sessions | `test_a_new_password_removes_the_tokens`, `test_the_end_of_the_sessions_keeps_the_tokens`, `test_a_command_stops_the_tokens` |
| What changes an account is told, without a link that does something | `test_what_changes_an_account_is_told`, `test_a_new_browser_is_told_once` |
| For 3 days, a recovery gives back an account that somebody took | `test_a_recovery_removes_who_added_a_second_factor`, `test_every_address_that_was_just_left_recovers`, `test_a_thief_cannot_close_the_recovery`, `test_a_recovery_keeps_an_old_second_factor`, `test_a_recovery_removes_the_codes_that_were_just_made` |
| The owner ends this at once for an address that they lost, and who stole the password cannot | `test_the_owner_ends_the_right_of_a_lost_address`, `test_who_stole_the_password_does_not_end_it`, `test_a_former_address_does_not_go_around_a_second_factor`, `test_a_command_ends_the_right_of_a_lost_address` |
| Or when they remove it, under the same conditions, checked again when it is done | `test_an_address_can_end_when_it_is_removed`, `test_who_stole_the_password_cannot_end_an_address`, `test_a_factor_that_went_away_does_not_end_an_address` |
| An address has one account, also when two ask at the same time, and the default one is always one of the account | `test_an_address_has_one_account`, `test_only_one_of_two_accounts_gets_an_address`, `test_the_default_address_is_one_of_the_account`, `test_changes_at_the_same_time_leave_a_default_address` |
| The applications receive the default address, and the subject never changes | `test_somebody_changes_their_default_address`, `test_the_default_address_stays` |
| An address that is not confirmed is worth nothing, and nothing says that one is taken | `test_an_address_that_is_not_confirmed_is_worth_nothing`, `test_nothing_says_that_an_address_is_taken`, `test_a_stranger_does_not_stop_who_adds_their_address` |
| An account has 5 addresses at most, and they fill no mailbox | `test_an_account_has_some_addresses_only`, `test_a_mailbox_is_not_filled_by_many_accounts` |
| Each address signs in, with the limits of one account | `test_every_address_signs_in`, `test_more_addresses_give_no_more_guesses`, `test_more_addresses_do_not_open_a_closed_account`, `test_guesses_that_are_spread_over_the_addresses_are_an_attack`, `test_a_try_costs_the_same_without_an_account` |
| Each address recovers the account, a new one after 3 days | `test_every_address_recovers_the_account`, `test_a_new_address_does_not_go_around_a_new_password`, `test_a_link_of_before_does_not_go_around_it`, `test_a_new_address_waits_for_the_one_that_it_replaces` |
| A thief who adds an address and removes the others does not keep the account | `test_a_recovery_does_not_end_the_links_of_an_older_address`, `test_a_thief_who_changes_the_address_does_not_keep_the_account`, `test_who_reads_one_mailbox_does_not_push_the_owner_out`, `test_who_reads_one_mailbox_does_not_pass_a_second_factor` |
| Every address is told, exported and deleted with the account | `test_every_address_is_told_what_changes`, `test_an_account_goes_away_with_its_addresses`, `test_the_commands_take_every_address` |
| A new factor ends the sessions of a password alone | `test_a_new_factor_ends_the_sessions_of_a_password_alone`, `test_a_session_opened_by_a_password_alone_is_not_enough` |
| Who guesses does not close the account to its owner | `test_guessing_does_not_close_the_account_to_its_owner`, `test_a_known_browser_cannot_guess_for_ever`, `test_wrong_codes_do_not_close_the_account_to_its_owner`, `test_a_recovery_opens_the_codes_again_once_a_day` |
| A browser that is known with a password is new again after another one | `test_a_new_password_makes_every_other_browser_new` |
| A request never holds two connections to PostgreSQL | every functional test: `refuse_two_connections` of `conftest.py` |
| What does not come, or is not read, is not waited for | `test_a_body_that_does_not_come_is_not_waited_for`, `test_a_request_that_never_ends_is_closed`, `test_a_kept_connection_is_closed`, `test_an_answer_that_nobody_reads_is_closed` |
| Slow connections keep nobody out, nor one person the others | `test_slow_connections_keep_nobody_out`, `test_what_is_being_answered_is_not_closed`, `test_one_address_does_not_take_every_connection`, `test_one_person_behind_the_proxy_leaves_room_for_the_others` |
| A caller that is too fast leaves time for the others | `test_a_caller_that_is_too_fast_leaves_time_for_the_others`, `test_the_addresses_that_are_gone_are_forgotten`, `test_the_ones_that_wait_for_their_turn_do_not_fill_the_port` |
| The style and the script of the pages come whole behind the gateway | `test_the_files_of_the_pages_come_whole`, `test_a_passkey_and_an_authenticator` |
| When many ask, the ones who are known here, the applications and the keys are still answered | `test_a_flood_of_strangers_leaves_who_is_known_here`, `test_a_flood_of_programs_leaves_the_applications`, `test_who_is_known_does_not_wait_for_the_database_of_the_others` |
| Nobody else has such a place, and one account has a few for all its browsers | `test_only_a_sign_in_gives_a_place`, `test_a_place_cannot_be_made_nor_kept_for_ever`, `test_a_known_account_has_a_few_places_for_all_its_browsers` |
| Who had the fewest places goes first, and nobody waits without end nor for nothing | `test_the_places_go_round_the_callers`, `test_who_comes_now_passes_the_ones_that_never_stop`, `test_the_next_ones_do_not_wait_for_the_end_of_the_first_ones`, `test_nobody_waits_for_a_place_that_comes_too_late`, `test_a_place_is_never_lost` |
| A slow server of emails delays no page, and the emails that strangers ask for do not take the place of the others | `test_a_slow_server_of_emails_keeps_no_page`, `test_the_warnings_leave_first`, `test_strangers_do_not_fill_the_table`, `test_one_account_does_not_fill_the_table`, `test_no_connection_is_held_while_an_email_leaves` |
| No email is lost at a restart, nor when the server of emails is down | `test_a_restart_loses_no_email`, `test_one_that_was_being_sent_leaves_again`, `test_a_server_that_comes_back_gets_everything`, `test_a_stop_keeps_what_did_not_leave`, `test_a_link_leaves_until_it_ends`, `test_a_warning_is_tried_for_days` |
| Two processes send each email once, and one that leaves twice has one name | `test_two_processes_send_each_one_once`, `test_one_that_is_late_does_not_finish_for_another`, `test_one_that_left_twice_has_one_name` |
| A try never ends a link that arrived | `test_a_try_ends_no_link_that_arrived` |
| A change and its email are made together, or not at all | `test_a_change_that_fails_tells_nothing`, `test_a_change_that_cannot_be_told_is_not_made` |
| An email that waits does not say who has an account, and goes away with its own | `test_an_unknown_address_makes_the_same_work`, `test_the_address_of_somebody_else_makes_the_same_work`, `test_the_emails_of_an_account_go_with_it` |
| One address, or one large network, has a few requests at the same time, and who sends slowly keeps no place | `test_one_address_has_a_few_requests_at_the_same_time`, `test_a_large_network_is_one_caller`, `test_who_sends_slowly_keeps_no_place` |
| Who was refused costs no more of the database, and a count does not wait for the disk | `test_who_was_refused_is_refused_again_without_the_database`, `test_a_count_does_not_wait_for_the_disk`, `test_who_tried_too_many_times_is_told_when_to_come_back` |
| Nothing waits for ever in PostgreSQL, and the cleaning holds nothing for long | `test_nothing_waits_for_ever_in_the_database`, `test_a_line_that_is_held_does_not_keep_everybody_waiting`, `test_the_cleaning_holds_no_count_while_it_makes_a_key`, `test_many_counts_at_the_same_time_are_all_taken` |
| A try that cannot be counted is not made, and what is done does not fail for a count | `test_a_try_that_cannot_be_counted_is_not_made`, `test_what_is_done_does_not_fail_for_a_count` |
| A migration and a change of key are whole, or are made again | `test_a_migration_takes_the_time_that_it_needs`, `test_a_change_of_key_that_stops_in_the_middle_changes_nothing` |
| A request has one length (RFC 9112 6.1), and a bounded head | `test_a_request_with_two_lengths_ends_the_connection`, `test_an_old_request_has_no_chunks`, `test_a_long_head_is_refused` |
| The chart renders nothing that is open, unless it is asked for | `make chart-lint` |
| Its sidecars run, are ready with the service only, and answer who they name | `test_the_pod_is_ready_and_answers_who_it_names`, `test_the_pod_is_not_ready_without_its_database`, `test_slow_connections_do_not_close_the_sidecar` |
| Many sign-ins do not delay the applications | `test_many_sign_ins_do_not_delay_the_applications`, `test_only_some_passwords_are_checked_at_the_same_time` |

## The limits

What one address may do. An IPv6 is counted by its /64, and its /48 beside it. The ones with a name are settings,
in `limits`; the others are in the code. Past a limit, the answer is a status 429 with `Retry-After`, and nothing
costly was done.

| What | For one address | Setting |
| --- | --- | --- |
| Requests at the same time | 40, and 160 for a /48 | |
| Requests in a second, after 200 together | 50, and 200 for a /48 | `requests_a_second` |
| The same for the ones that reach the database without the proof of a sign-in or a secret | 10, and 40 for a /48 | `pages_a_second` |
| Sign-ins with a password | 50 in 15 minutes, 10 of them on one account, and 20 for a /48 | `sign_ins_of_one_address` |
| Emails asked for | 20 in an hour, 3 of them for one address and one reason. From everywhere, 10 to a mailbox that accounts want to add | `emails_of_one_address` |
| Links opened | 60 in an hour | |
| Passkeys | 100 in 15 minutes | |
| Errors of an application, on its secret | 100 in 15 minutes | `client_errors_of_one_address` |
| Tokens that are worth nothing, at `/userinfo` | 300 in 15 minutes | |
| Devices that begin | 20 in 15 minutes | `device_starts_of_one_address` |
| Codes of a device that are typed | 30 in 15 minutes, 10 for one account | |

From everywhere, an account, whichever of its addresses is typed, has 100 tries in an hour of its password in browsers that are not known, 20 in one that
is known, and 10 codes in 15 minutes, 50 in a day.

## The signs of an attack

Counted in the memory of the process, for 2000 accounts and 2000 networks at most. A browser that is known by the
account is not counted, and keeps its limits during an attack.

| Sign | It begins with | While it lasts, for one address that is not known | Setting |
| --- | --- | --- | --- |
| `account-guessed` | 20 wrong passwords on one account in an hour, from 5 networks, or 60 from any number | 3 tries on this account in 15 minutes, 6 for a /48 | |
| `list-tried` | wrong passwords of one network on 10 accounts in 15 minutes | 10 tries in 15 minutes, for the addresses of this network | |
| `wrong-sign-ins` | 200 wrong passwords in 15 minutes, from everywhere | 10 tries in 15 minutes | `wrong_sign_ins` |
| `password-known` | 5 wrong codes in an hour after the right password | 3 codes on this account in 15 minutes | |
| `many-emails` | 100 emails asked for in an hour | 5 in an hour | `emails` |
| `many-device-codes` | 100 devices that begin, or wrong codes, in an hour | 5 devices in 15 minutes | `device_codes` |
| `client-errors` | 200 errors of applications in 15 minutes | 20 errors in 15 minutes | `client_errors` |
| `tokens-reused` | 5 tokens or codes used twice in an hour | nothing more: what they gave is ended | |
| `crowd` | 100 requests that find no place in a minute | nothing more: the lines share the places | |
| `slow-database` | 10 counts that take more than a second, in a minute | nothing more | |

It ends when there are less than half as many. The answers do not say it. An address that has no account is counted
in the same way: the limits do not say which ones have one.

| Rule | Test |
| --- | --- |
| An attack is written once when it begins, once when it ends, and it ends by itself | `test_an_attack_begins_once_and_ends_by_itself`, `test_many_places_that_guess_one_account`, `test_one_large_network_that_guesses_one_account`, `test_what_cannot_be_written_waits`, `test_the_lines_of_an_attack_go_after_90_days` |
| Each sign is seen | `test_one_network_that_tries_a_list`, `test_wrong_passwords_from_everywhere`, `test_wrong_codes_after_the_right_password`, `test_many_emails`, `test_many_devices`, `test_wrong_codes_of_devices`, `test_errors_of_applications`, `test_tokens_that_are_used_twice`, `test_requests_without_a_place_are_an_attack`, `test_a_database_that_does_not_follow` |
| Waiting for the next period does not hide one | `test_there_is_no_edge_between_two_periods` |
| An ordinary day raises nothing | `test_an_ordinary_day_raises_nothing`, `test_one_address_that_guesses_is_only_stopped`, `test_what_goes_on_slowly_is_not_an_attack` |
| Who is attacked goes on | `test_who_is_attacked_still_signs_in`, `test_a_known_browser_goes_on_when_its_address_is_refused` |
| It says nothing to who attacks | `test_an_attack_does_not_say_who_has_an_account` |
| Nobody uses it against somebody else with one network, nor without the password | `test_one_network_does_not_look_like_many`, `test_a_whole_network_is_one_place`, `test_who_has_no_password_cannot_say_that_it_is_known` |
| Nor to fill a mailbox | `test_the_owner_is_told_once_a_day`, `test_the_owner_is_told_that_the_password_is_known`, `test_nobody_is_told_for_an_address_without_an_account`, `test_the_emails_leave_a_few_at_a_time` |
| Nor to fill the memory | `test_the_memory_is_bounded`, `test_what_waits_to_be_written_is_bounded` |
| The metrics name nobody | `test_what_is_measured_names_nobody` |

## The console

| Rule | Test |
| --- | --- |
| An administrator only, with a factor that they still have, on every route: also the next one | `test_every_route_asks_for_an_administrator`, `test_every_route_refuses_who_administers_no_more`, `test_a_session_without_the_factor_opens_nothing`, `test_nothing_else_than_routes_and_the_style_is_served` |
| It answers to its own name, on its own port, with limits of its own | `test_the_console_has_limits_of_its_own`, `test_the_console_answers_to_its_own_name_only`, `test_every_route_only_answers_to_its_name`, `test_the_other_ports_have_no_route_of_the_console`, `test_there_is_no_console_unless_it_has_an_address`, `test_the_address_of_the_console_is_its_own` |
| A change needs a form of ours and a recent sign-in, and is counted | `test_every_change_asks_for_a_form_of_ours`, `test_every_change_asks_for_a_recent_sign_in`, `test_an_export_asks_for_a_recent_sign_in`, `test_what_is_changed_is_counted`, `test_a_session_that_was_found_does_not_stop_the_administrator` |
| The sign-in is the one of the provider, for the browser that started it | `test_a_new_sign_in_is_asked_with_the_factor`, `test_a_code_is_only_for_the_browser_that_started`, `test_the_codes_of_the_console_are_for_nobody_else`, `test_no_other_session_opens_the_console`, `test_the_console_comes_back_to_its_own_pages` |
| Its session ends with what opened it, and by itself | `test_a_session_ends_with_what_opened_it`, `test_a_sign_out_of_the_accounts_ends_the_console`, `test_a_session_ends_by_itself`, `test_a_new_sign_in_replaces_the_session`, `test_who_leaves_is_out` |
| An application that was added signs people in, in every process | `test_an_added_application_signs_people_in`, `test_an_application_is_added_and_signs_people_in`, `test_another_process_sees_a_change_within_seconds`, `test_an_administrator_adds_an_application` |
| The rules are the ones of the settings, and an address of ours is on our hosts | `test_what_is_not_accepted`, `test_the_hosts_of_the_settings_are_ours`, `test_our_hosts_are_whole_names` |
| The settings win, and are only read | `test_the_settings_win`, `test_the_applications_of_the_settings_are_only_read`, `test_no_application_takes_the_name_of_the_console` |
| An identifier exists once | `test_an_identifier_is_taken_once`, `test_two_administrators_add_the_same_one` |
| What was read too long ago, or is wrong, is not trusted, and nobody waits for it | `test_what_was_read_too_long_ago_is_not_trusted`, `test_one_that_is_wrong_does_not_stop_the_others`, `test_who_reads_never_waits`, `test_a_database_that_fails_does_not_stop_the_reader` |
| A secret is replaced with or without an overlap | `test_the_secret_is_replaced`, `test_two_secrets_work_until_the_first_one_ends`, `test_an_application_without_a_secret_is_never_proved` |
| What a change breaks is said, then done, and only this | `test_a_change_says_what_it_breaks_then_does_it`, `test_what_was_not_shown_is_not_accepted`, `test_an_older_page_changes_nothing`, `test_what_is_lost_is_said_before`, `test_a_new_address_asks_people_again` |
| An application that is disabled or removed has nothing left | `test_a_disabled_application_has_nothing`, `test_an_application_is_removed_with_all_that_it_had`, `test_a_service_that_is_not_called_any_more`, `test_a_service_is_not_removed_while_another_one_starts_to_call_it`, `test_a_removed_service_takes_its_scopes_with_it` |
| A scope of a service is read before it is accepted, and never more is given (RFC 6749 3.3) | `test_who_accepts_reads_what_it_allows`, `test_only_what_is_asked_and_accepted_is_given`, `test_an_unknown_scope_is_not_given`, `test_a_page_that_changed_accepts_nothing`, `test_a_device_gets_what_the_page_showed` |
| A service learns its own scopes only, as they are now (RFC 7662 2.2) | `test_a_service_only_sees_its_own_scopes`, `test_what_is_not_declared_any_more_stops`, `test_a_scope_goes_with_its_service`, `test_a_service_that_is_gone_allows_nothing` |
| A group gives roles that exist | `test_a_group_gives_a_role_to_its_members`, `test_a_role_that_was_removed_is_not_given` |
| The page of a person has no secret | `test_the_page_of_a_person_has_no_secret` |
| What waits in the console does not delay the applications | `test_the_console_does_not_delay_the_applications` |
| A slow server of emails keeps no page of the console waiting | `test_a_slow_server_of_emails_keeps_no_page_waiting` |
| Somebody is found, and told, at each of their addresses | `test_somebody_with_several_addresses`, `test_the_former_addresses_are_forgotten` |
| An administrator is always left, and some actions are for a command only | `test_an_administrator_is_always_left`, `test_what_only_a_command_does`, `test_who_cannot_be_invited` |
| What administrators did is told to all of them, is in the log for a year, and no page changes it | `test_no_change_of_the_console_is_silent`, `test_every_administrator_is_told`, `test_who_did_it_is_in_the_log`, `test_who_enters_and_who_is_refused_is_in_the_log`, `test_a_command_is_told_from_what_people_do`, `test_what_administrators_did_is_kept_for_a_year`, `test_nothing_in_the_console_changes_a_line` |
| The log is searched and exported, within bounds, and no cell is a formula | `test_no_cell_is_a_formula`, `test_the_log_is_searched`, `test_the_log_is_exported`, `test_an_export_is_bounded` |
| A person who exports their data does not learn the address of an administrator | `test_nobody_learns_the_address_of_an_administrator` |
| What is typed is never HTML | `test_what_is_written_is_escaped` |
| The example of Grafana gives the roles of the groups, and none to the others | `test_the_addresses_are_the_ones_of_the_provider`, `test_grafana_gives_the_role_of_the_groups` |

## The audit log

Each line has a date, a kind, and if there is one the account, the application and the address. What the console
or a command did also has who did it, and what changed. A line never has a secret, nor an email address but the
masked one of who was invited. The same line goes to the output of the service, without the address.
After 90 days, it is removed. The ones of the console and of the commands stay for a year, without the address
after 90 days. The kinds do not change:

`account-opened`, `account-removed`, `account-exported`, `account-disabled`, `account-enabled`, `invited`,
`sign-in`, `sign-in-refused`, `second-factor-refused`, `passkey-refused`, `sign-out`, `sessions-ended`,
`password-changed`, `email-added`, `email-changed` (another default one), `email-removed`,
`former-addresses-removed`, `recovery-asked`, `authenticator-added`, `authenticator-removed`,
`passkey-added`, `passkey-removed`, `second-factors-removed`, `recovery-codes-made`, `recovery-code-used`,
`consent-given`, `consent-removed`, `personal-token-made`, `personal-token-removed`, `device-accepted`,
`device-refused`, `group-made`, `group-removed`, `role-given`, `role-taken`, `member-added`,
`member-removed`, `group-renamed`, `application-added`, `application-changed`, `application-disabled`,
`application-enabled`, `application-removed`, `secret-replaced`, `secret-ended`, `console-entered`,
`console-refused`, `log-exported`, `token-reused`, `token-revoked`, `keys-replaced`,
`everything-ended`, `attack-began`, `attack-ended`.

The metric `vps_auth_events` counts them by kind, with `throttled`, `mail-failed` (an email was
given up), `mail-late` (its third try failed, others follow), `unreadable`
(something encrypted), `no-address` (a request without the address of who calls), `crowded` (no place was
free) and `too-many-at-once` (one address had too many). `vps_auth_attacks` has the attacks that last, by sign,
`vps_auth_free_places` and `vps_auth_waiting` the places of each line, and `vps_auth_count_seconds` the time
that PostgreSQL takes to count. None has an address, an email nor an account.
