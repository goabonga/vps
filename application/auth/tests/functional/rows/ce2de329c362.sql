-- One row in each table, for the migrations that come next. Nothing here opens anything.
INSERT INTO application (id, declaration, version, created_at, changed_at)
  VALUES ('page', '{"name": "Page"}', 1, now(), now());
INSERT INTO application_secret (id, application_id, digest, created_at)
  VALUES ('00000000-0000-4000-8000-000000000001', 'page', 'digest', now());
-- Each one names the other: PostgreSQL looks at the end of the transaction.
INSERT INTO account (id, email, password)
  VALUES ('00000000-0000-4000-8000-000000000002', 'ada@example.com', 'hash');
INSERT INTO address (id, account_id, email, added_at)
  VALUES (1, '00000000-0000-4000-8000-000000000002', 'ada@example.com', now());
INSERT INTO event (id, at, kind, account_id) VALUES (1, now(), 'sign_in', '00000000-0000-4000-8000-000000000002');
INSERT INTO "group" (id, name) VALUES ('00000000-0000-4000-8000-000000000003', 'readers');
INSERT INTO group_role (group_id, client_id, role)
  VALUES ('00000000-0000-4000-8000-000000000003', 'page', 'viewer');
INSERT INTO membership (account_id, group_id)
  VALUES ('00000000-0000-4000-8000-000000000002', '00000000-0000-4000-8000-000000000003');
INSERT INTO logout_notice (id, client_id, subject, session, next_at)
  VALUES ('00000000-0000-4000-8000-000000000004', 'page', '00000000-0000-4000-8000-000000000002',
    '00000000-0000-4000-8000-000000000005', now());
INSERT INTO signing_key (id, sealed, starts_at) VALUES ('key', 'sealed', now());
INSERT INTO throttle (key, count, ends_at) VALUES ('key', 1, now());
INSERT INTO attempt (digest, purpose, account_id, expires_at)
  VALUES ('digest', 'sign_in', '00000000-0000-4000-8000-000000000002', now());
INSERT INTO consent (account_id, client_id, scopes, audiences, given_at)
  VALUES ('00000000-0000-4000-8000-000000000002', 'page', '{openid}', '{}', now());
INSERT INTO link (digest, purpose, email, expires_at) VALUES ('digest', 'recovery', 'ada@example.com', now());
INSERT INTO passkey (id, account_id, credential, public_key, sign_count, name)
  VALUES ('00000000-0000-4000-8000-000000000006', '00000000-0000-4000-8000-000000000002', 'credential', 'key', 0, 'phone');
INSERT INTO personal_token (id, account_id, digest, name, audience, scopes, roles, created_at, expires_at)
  VALUES ('00000000-0000-4000-8000-000000000007', '00000000-0000-4000-8000-000000000002', 'digest', 'script', 'page',
    '{openid}', '{viewer}', now(), now());
INSERT INTO recovery_code (account_id, mac, made_at) VALUES ('00000000-0000-4000-8000-000000000002', 'mac', now());
INSERT INTO sign_in (id, account_id, digest, authenticated_at, methods, created_at, seen_at, address, browser)
  VALUES ('00000000-0000-4000-8000-000000000005', '00000000-0000-4000-8000-000000000002', 'digest', now(), '{pwd}',
    now(), now(), '192.0.2.1', 'Firefox');
INSERT INTO "grant" (id, sign_in_id, client_id, scopes, audiences, authenticated_at, methods, created_at)
  VALUES ('00000000-0000-4000-8000-000000000008', '00000000-0000-4000-8000-000000000005', 'page', '{openid}', '{}',
    now(), '{pwd}', now());
INSERT INTO signed_into (sign_in_id, client_id) VALUES ('00000000-0000-4000-8000-000000000005', 'page');
INSERT INTO console_session (digest, grant_id, created_at, seen_at)
  VALUES ('digest', '00000000-0000-4000-8000-000000000008', now(), now());
INSERT INTO code (digest, grant_id, redirect_uri, challenge, expires_at)
  VALUES ('digest', '00000000-0000-4000-8000-000000000008', 'https://page.example.com/', 'challenge', now());
INSERT INTO device_request (digest, code, client_id, scopes, state, address, created_at, expires_at, "interval")
  VALUES ('digest', 'code', 'page', '{openid}', 'waiting', '192.0.2.1', now(), now(), 5);
INSERT INTO refresh_token (digest, grant_id, created_at)
  VALUES ('digest', '00000000-0000-4000-8000-000000000008', now());
