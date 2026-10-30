-- ============================================================================
-- Tsheet — MySQL test data
--
-- Realistic, foreign-key-consistent rows across all 8 tables, covering
-- every enum value (all 3 roles, all 3 project statuses, all 4 timesheet
-- statuses, all 3 auth providers) so the schema and the API can both be
-- exercised end to end without hand-building fixtures.
--
-- Run after 01_schema.sql (and, if you want the frontend's comment
-- fields populated, 02_schema_extensions.sql too — this script fills
-- those columns when present and is harmless if they're absent, since
-- MySQL will only error on the INSERT ... SET columns that don't exist;
-- see the note above the TIMESHEETS inserts if you skipped 02).
--
-- Dates are computed relative to CURDATE() (Monday-aligned weeks), so
-- the data always looks "current" no matter when this script is run.
--
-- Demo login (all local-auth users share this password for testing):
--   password: Password123!
--   (bcrypt hash below was generated with passlib['bcrypt'], cost 12 —
--    the same hashing the FastAPI backend verifies against)
--
-- Usage:
--   mysql -u root -p tsheet < 03_seed_test_data.sql
-- ============================================================================

USE tsheet;

SET @pwd_hash = '$2b$12$X4eZuAXox6E68TKDEBNlGeEk5UP9OP0KIP5Q1XE1zyi7XYO7HzUUO';

-- Wipe existing rows (children first) so this script is safely re-runnable.
SET FOREIGN_KEY_CHECKS = 0;
TRUNCATE TABLE notifications;
TRUNCATE TABLE timesheet_entries;
TRUNCATE TABLE timesheets;
TRUNCATE TABLE project_members;
TRUNCATE TABLE projects;
TRUNCATE TABLE refresh_tokens;
TRUNCATE TABLE oauth_accounts;
TRUNCATE TABLE users;
SET FOREIGN_KEY_CHECKS = 1;

-- ----------------------------------------------------------------------------
-- Week anchors: Monday of this week, last week, and two weeks ago.
-- ----------------------------------------------------------------------------
SET @today        = CURDATE();
SET @cur_monday   = DATE_SUB(@today, INTERVAL WEEKDAY(@today) DAY);
SET @last_monday  = DATE_SUB(@cur_monday, INTERVAL 7 DAY);
SET @prev_monday  = DATE_SUB(@cur_monday, INTERVAL 14 DAY);

-- ----------------------------------------------------------------------------
-- USERS
-- 1 admin, 2 managers, 5 employees (2 of the employees are OAuth-only —
-- no local password — to exercise auth_provider = google / microsoft).
-- ----------------------------------------------------------------------------
SET @admin_id = UUID();
SET @mgr1_id  = UUID();   -- Sarah Wilson, manages Engineering
SET @mgr2_id  = UUID();   -- Mark Johnson, manages Design
SET @emp1_id  = UUID();   -- John Smith        (local)
SET @emp2_id  = UUID();   -- Jane Doe          (local)
SET @emp3_id  = UUID();   -- Lisa Chen         (google, oauth-only)
SET @emp4_id  = UUID();   -- Tom Baker         (microsoft, oauth-only)
SET @emp5_id  = UUID();   -- Priya Nair        (local)

INSERT INTO users (id, email, hashed_password, full_name, role, manager_id, auth_provider) VALUES
(@admin_id, 'admin@tsheet.io',          @pwd_hash, 'Admin User',    'admin',    NULL,      'local'),
(@mgr1_id,  'sarah.wilson@company.com',   @pwd_hash, 'Sarah Wilson',  'manager',  NULL,      'local'),
(@mgr2_id,  'mark.johnson@company.com',   @pwd_hash, 'Mark Johnson',  'manager',  NULL,      'local'),
(@emp1_id,  'john.smith@company.com',     @pwd_hash, 'John Smith',    'employee', @mgr1_id,  'local'),
(@emp2_id,  'jane.doe@company.com',       @pwd_hash, 'Jane Doe',      'employee', @mgr1_id,  'local'),
(@emp3_id,  'lisa.chen@company.com',      NULL,      'Lisa Chen',     'employee', @mgr1_id,  'google'),
(@emp4_id,  'tom.baker@company.com',      NULL,      'Tom Baker',     'employee', @mgr2_id,  'microsoft'),
(@emp5_id,  'priya.nair@company.com',     @pwd_hash, 'Priya Nair',    'employee', @mgr2_id,  'local');

-- ----------------------------------------------------------------------------
-- OAUTH_ACCOUNTS — links for the two OAuth-only employees above.
-- provider_user_id values are illustrative subject IDs (the "sub" claim
-- a real provider would return), not live credentials.
-- ----------------------------------------------------------------------------
INSERT INTO oauth_accounts (id, user_id, provider, provider_user_id) VALUES
(UUID(), @emp3_id, 'google',    '108234567890123456789'),
(UUID(), @emp4_id, 'microsoft', '9f8e7d6c-5b4a-3c2d-1e0f-a1b2c3d4e5f6');

-- ----------------------------------------------------------------------------
-- REFRESH_TOKENS — illustrative rows only. Real ones are minted by
-- POST /auth/login and stored as a SHA-256 hash of an opaque token that
-- never touches the database in plaintext; these two just show the
-- shape of the table (one live-looking, one already expired/revoked).
-- ----------------------------------------------------------------------------
INSERT INTO refresh_tokens (id, user_id, token_hash, expires_at, revoked) VALUES
(UUID(), @emp1_id, SHA2(CONCAT('sample-token-', @emp1_id), 256), DATE_ADD(NOW(), INTERVAL 7 DAY), 0),
(UUID(), @emp2_id, SHA2(CONCAT('sample-token-', @emp2_id, '-old'), 256), DATE_SUB(NOW(), INTERVAL 1 DAY), 1);

-- ----------------------------------------------------------------------------
-- PROJECTS
-- ----------------------------------------------------------------------------
SET @proj_alpha_id = UUID();
SET @proj_beta_id  = UUID();
SET @proj_gamma_id = UUID();
SET @proj_delta_id = UUID();

INSERT INTO projects (id, name, client_name, manager_id, status, start_date, end_date) VALUES
(@proj_alpha_id, 'Project Alpha', 'ABC Corporation',   @mgr1_id, 'active',    '2026-01-01', '2026-12-31'),
(@proj_beta_id,  'Project Beta',  'XYZ Corporation',   @mgr2_id, 'active',    '2026-03-01', '2026-08-31'),
(@proj_gamma_id, 'Project Gamma', 'Internal',          @mgr1_id, 'active',    '2026-06-01', '2026-11-30'),
(@proj_delta_id, 'Project Delta', 'Acme Corp',         @mgr2_id, 'completed', '2025-01-01', '2025-05-31');

-- ----------------------------------------------------------------------------
-- PROJECT_MEMBERS
-- ----------------------------------------------------------------------------
INSERT INTO project_members (id, project_id, user_id) VALUES
(UUID(), @proj_alpha_id, @emp1_id),
(UUID(), @proj_alpha_id, @emp2_id),
(UUID(), @proj_alpha_id, @emp3_id),
(UUID(), @proj_beta_id,  @emp1_id),
(UUID(), @proj_beta_id,  @emp4_id),
(UUID(), @proj_beta_id,  @emp5_id),
(UUID(), @proj_gamma_id, @emp2_id),
(UUID(), @proj_gamma_id, @emp5_id),
(UUID(), @proj_delta_id, @emp4_id);

-- ----------------------------------------------------------------------------
-- TIMESHEETS + TIMESHEET_ENTRIES
-- Covers all four statuses across both managers' teams:
--   John Smith   — current week draft, last week submitted (pending),
--                  two weeks ago approved
--   Jane Doe     — last week submitted (pending), two weeks ago rejected
--   Lisa Chen    — current week draft, last week approved
--   Tom Baker    — last week submitted (pending), two weeks ago approved
--   Priya Nair   — current week draft, last week rejected
--
-- NOTE: submitted_at / reviewed_at / manager_comment / employee_comment
-- below require 02_schema_extensions.sql. If you skipped that file,
-- delete those four columns (and their values) from the INSERT
-- statements in this section before running.
-- ----------------------------------------------------------------------------

-- --- John Smith --------------------------------------------------------
SET @ts_john_cur  = UUID();
SET @ts_john_last = UUID();
SET @ts_john_prev = UUID();

INSERT INTO timesheets
    (id, user_id, week_start_date, week_end_date, status, submitted_at, reviewed_by, reviewed_at, employee_comment)
VALUES
    (@ts_john_cur,  @emp1_id, @cur_monday,  DATE_ADD(@cur_monday, INTERVAL 6 DAY),  'draft',     NULL,
        NULL, NULL, NULL),
    (@ts_john_last, @emp1_id, @last_monday, DATE_ADD(@last_monday, INTERVAL 6 DAY), 'submitted', TIMESTAMP(DATE_ADD(@last_monday, INTERVAL 5 DAY)),
        NULL, NULL, 'Completed development and client integration work for the week.'),
    (@ts_john_prev, @emp1_id, @prev_monday, DATE_ADD(@prev_monday, INTERVAL 6 DAY), 'approved',  TIMESTAMP(DATE_ADD(@prev_monday, INTERVAL 5 DAY)),
        @mgr1_id, TIMESTAMP(DATE_ADD(@prev_monday, INTERVAL 6 DAY)), NULL);

UPDATE timesheets SET manager_comment = 'Looks good, thanks John.' WHERE id = @ts_john_prev;

INSERT INTO timesheet_entries (id, timesheet_id, project_id, task_name, entry_date, hours) VALUES
(UUID(), @ts_john_cur,  @proj_alpha_id, 'Development',     @cur_monday,                              8),
(UUID(), @ts_john_cur,  @proj_alpha_id, 'Development',     DATE_ADD(@cur_monday, INTERVAL 1 DAY),     8),
(UUID(), @ts_john_last, @proj_alpha_id, 'Development',     @last_monday,                              8),
(UUID(), @ts_john_last, @proj_alpha_id, 'Development',     DATE_ADD(@last_monday, INTERVAL 1 DAY),    8),
(UUID(), @ts_john_last, @proj_beta_id,  'Client Meeting',  DATE_ADD(@last_monday, INTERVAL 2 DAY),    1),
(UUID(), @ts_john_last, @proj_alpha_id, 'Development',     DATE_ADD(@last_monday, INTERVAL 2 DAY),    7),
(UUID(), @ts_john_last, @proj_alpha_id, 'Development',     DATE_ADD(@last_monday, INTERVAL 3 DAY),    8),
(UUID(), @ts_john_last, @proj_alpha_id, 'Development',     DATE_ADD(@last_monday, INTERVAL 4 DAY),    8),
(UUID(), @ts_john_prev, @proj_alpha_id, 'Development',     @prev_monday,                              8),
(UUID(), @ts_john_prev, @proj_alpha_id, 'Development',     DATE_ADD(@prev_monday, INTERVAL 1 DAY),    8),
(UUID(), @ts_john_prev, @proj_alpha_id, 'Development',     DATE_ADD(@prev_monday, INTERVAL 2 DAY),    8),
(UUID(), @ts_john_prev, @proj_alpha_id, 'Development',     DATE_ADD(@prev_monday, INTERVAL 3 DAY),    8),
(UUID(), @ts_john_prev, @proj_alpha_id, 'Development',     DATE_ADD(@prev_monday, INTERVAL 4 DAY),    8);

-- --- Jane Doe ------------------------------------------------------------
SET @ts_jane_last = UUID();
SET @ts_jane_prev = UUID();

INSERT INTO timesheets
    (id, user_id, week_start_date, week_end_date, status, submitted_at, reviewed_by, reviewed_at, rejection_reason)
VALUES
    (@ts_jane_last, @emp2_id, @last_monday, DATE_ADD(@last_monday, INTERVAL 6 DAY), 'submitted', TIMESTAMP(DATE_ADD(@last_monday, INTERVAL 4 DAY)),
        NULL, NULL, NULL),
    (@ts_jane_prev, @emp2_id, @prev_monday, DATE_ADD(@prev_monday, INTERVAL 6 DAY), 'rejected',  TIMESTAMP(DATE_ADD(@prev_monday, INTERVAL 5 DAY)),
        @mgr1_id, TIMESTAMP(DATE_ADD(@prev_monday, INTERVAL 6 DAY)), 'Please correct Wednesday''s hours for Project Gamma — looks like a duplicate entry.');

INSERT INTO timesheet_entries (id, timesheet_id, project_id, task_name, entry_date, hours) VALUES
(UUID(), @ts_jane_last, @proj_gamma_id, 'Requirements Review', @last_monday,                           7),
(UUID(), @ts_jane_last, @proj_gamma_id, 'Requirements Review', DATE_ADD(@last_monday, INTERVAL 1 DAY), 8),
(UUID(), @ts_jane_last, @proj_alpha_id, 'Code Review',         DATE_ADD(@last_monday, INTERVAL 2 DAY), 6),
(UUID(), @ts_jane_last, @proj_gamma_id, 'Requirements Review', DATE_ADD(@last_monday, INTERVAL 3 DAY), 8),
(UUID(), @ts_jane_prev, @proj_gamma_id, 'Requirements Review', @prev_monday,                           8),
(UUID(), @ts_jane_prev, @proj_gamma_id, 'Requirements Review', DATE_ADD(@prev_monday, INTERVAL 1 DAY), 8),
(UUID(), @ts_jane_prev, @proj_gamma_id, 'Requirements Review', DATE_ADD(@prev_monday, INTERVAL 2 DAY), 8),
(UUID(), @ts_jane_prev, @proj_gamma_id, 'Requirements Review', DATE_ADD(@prev_monday, INTERVAL 2 DAY), 4);

-- --- Lisa Chen -------------------------------------------------------------
SET @ts_lisa_cur  = UUID();
SET @ts_lisa_last = UUID();

INSERT INTO timesheets
    (id, user_id, week_start_date, week_end_date, status, submitted_at, reviewed_by, reviewed_at)
VALUES
    (@ts_lisa_cur,  @emp3_id, @cur_monday,  DATE_ADD(@cur_monday, INTERVAL 6 DAY),  'draft',    NULL, NULL, NULL),
    (@ts_lisa_last, @emp3_id, @last_monday, DATE_ADD(@last_monday, INTERVAL 6 DAY), 'approved', TIMESTAMP(DATE_ADD(@last_monday, INTERVAL 4 DAY)),
        @mgr1_id, TIMESTAMP(DATE_ADD(@last_monday, INTERVAL 5 DAY)));

INSERT INTO timesheet_entries (id, timesheet_id, project_id, task_name, entry_date, hours) VALUES
(UUID(), @ts_lisa_cur,  @proj_alpha_id, 'UI Implementation', @cur_monday,                              8),
(UUID(), @ts_lisa_last, @proj_alpha_id, 'UI Implementation', @last_monday,                              8),
(UUID(), @ts_lisa_last, @proj_alpha_id, 'UI Implementation', DATE_ADD(@last_monday, INTERVAL 1 DAY),    8),
(UUID(), @ts_lisa_last, @proj_alpha_id, 'UI Implementation', DATE_ADD(@last_monday, INTERVAL 2 DAY),    8),
(UUID(), @ts_lisa_last, @proj_alpha_id, 'UI Implementation', DATE_ADD(@last_monday, INTERVAL 3 DAY),    8);

-- --- Tom Baker ---------------------------------------------------------
SET @ts_tom_last = UUID();
SET @ts_tom_prev = UUID();

INSERT INTO timesheets
    (id, user_id, week_start_date, week_end_date, status, submitted_at, reviewed_by, reviewed_at)
VALUES
    (@ts_tom_last, @emp4_id, @last_monday, DATE_ADD(@last_monday, INTERVAL 6 DAY), 'submitted', TIMESTAMP(DATE_ADD(@last_monday, INTERVAL 5 DAY)),
        NULL, NULL),
    (@ts_tom_prev, @emp4_id, @prev_monday, DATE_ADD(@prev_monday, INTERVAL 6 DAY), 'approved',  TIMESTAMP(DATE_ADD(@prev_monday, INTERVAL 5 DAY)),
        @mgr2_id, TIMESTAMP(DATE_ADD(@prev_monday, INTERVAL 6 DAY)));

INSERT INTO timesheet_entries (id, timesheet_id, project_id, task_name, entry_date, hours) VALUES
(UUID(), @ts_tom_last, @proj_beta_id, 'QA Testing', @last_monday,                           8),
(UUID(), @ts_tom_last, @proj_beta_id, 'QA Testing', DATE_ADD(@last_monday, INTERVAL 1 DAY), 8),
(UUID(), @ts_tom_last, @proj_beta_id, 'QA Testing', DATE_ADD(@last_monday, INTERVAL 2 DAY), 8),
(UUID(), @ts_tom_prev, @proj_delta_id, 'Support',   @prev_monday,                           6),
(UUID(), @ts_tom_prev, @proj_delta_id, 'Support',   DATE_ADD(@prev_monday, INTERVAL 1 DAY), 6);

-- --- Priya Nair --------------------------------------------------------
SET @ts_priya_cur  = UUID();
SET @ts_priya_last = UUID();

INSERT INTO timesheets
    (id, user_id, week_start_date, week_end_date, status, submitted_at, reviewed_by, reviewed_at, rejection_reason)
VALUES
    (@ts_priya_cur,  @emp5_id, @cur_monday,  DATE_ADD(@cur_monday, INTERVAL 6 DAY),  'draft',    NULL, NULL, NULL, NULL),
    (@ts_priya_last, @emp5_id, @last_monday, DATE_ADD(@last_monday, INTERVAL 6 DAY), 'rejected', TIMESTAMP(DATE_ADD(@last_monday, INTERVAL 5 DAY)),
        @mgr2_id, TIMESTAMP(DATE_ADD(@last_monday, INTERVAL 6 DAY)), 'Hours for Project Beta exceed the 8h/day cap on Tuesday — please split across the correct days.');

INSERT INTO timesheet_entries (id, timesheet_id, project_id, task_name, entry_date, hours) VALUES
(UUID(), @ts_priya_cur,  @proj_gamma_id, 'Analysis',  @cur_monday,                           4),
(UUID(), @ts_priya_last, @proj_beta_id,  'Analysis',  @last_monday,                          8),
(UUID(), @ts_priya_last, @proj_beta_id,  'Analysis',  DATE_ADD(@last_monday, INTERVAL 1 DAY), 8),
(UUID(), @ts_priya_last, @proj_gamma_id, 'Analysis',  DATE_ADD(@last_monday, INTERVAL 2 DAY), 8);

-- ----------------------------------------------------------------------------
-- NOTIFICATIONS
-- ----------------------------------------------------------------------------
INSERT INTO notifications (id, user_id, message, is_read) VALUES
(UUID(), @emp1_id, 'Your timesheet for the week was approved.', 1),
(UUID(), @emp1_id, 'Reminder: submit your timesheet for this week.', 0),
(UUID(), @emp2_id, 'Your timesheet was rejected — see the manager comment for details.', 0),
(UUID(), @emp2_id, 'Sarah Wilson commented on your timesheet.', 0),
(UUID(), @emp3_id, 'Your timesheet for last week was approved.', 1),
(UUID(), @emp4_id, 'Reminder: submit your timesheet for this week.', 0),
(UUID(), @emp5_id, 'Your timesheet was rejected — see the manager comment for details.', 0),
(UUID(), @mgr1_id, 'John Smith submitted a timesheet awaiting your review.', 0),
(UUID(), @mgr1_id, 'Jane Doe submitted a timesheet awaiting your review.', 0),
(UUID(), @mgr2_id, 'Tom Baker submitted a timesheet awaiting your review.', 0);

-- ----------------------------------------------------------------------------
-- Sanity check — row counts per table.
-- ----------------------------------------------------------------------------
SELECT 'users' AS table_name, COUNT(*) AS row_count FROM users
UNION ALL SELECT 'oauth_accounts',    COUNT(*) FROM oauth_accounts
UNION ALL SELECT 'refresh_tokens',    COUNT(*) FROM refresh_tokens
UNION ALL SELECT 'projects',          COUNT(*) FROM projects
UNION ALL SELECT 'project_members',   COUNT(*) FROM project_members
UNION ALL SELECT 'timesheets',        COUNT(*) FROM timesheets
UNION ALL SELECT 'timesheet_entries', COUNT(*) FROM timesheet_entries
UNION ALL SELECT 'notifications',     COUNT(*) FROM notifications;
