-- ============================================================================
-- Tsheet — MySQL schema extensions (OPTIONAL, beyond the ERD)
--
-- The ERD's TIMESHEETS entity has: id, user_id, week_start_date,
-- week_end_date, status, reviewed_by, rejection_reason. That's enough to
-- run the approval workflow, but the polished frontend's Review Timesheet
-- screen also displays a submitted date, a reviewed date, the manager's
-- review comment, and the employee's own comment on the week — none of
-- which are in the ERD as designed.
--
-- This file adds exactly those four columns, isolated from 01_schema.sql
-- so the base schema stays a faithful, standalone match for the ERD.
-- Skip this file if you don't need the frontend's comment fields.
--
-- Run after 01_schema.sql:
--   mysql -u root -p tsheet < 02_schema_extensions.sql
-- ============================================================================

USE tsheet;

ALTER TABLE timesheets
    ADD COLUMN submitted_at     DATETIME(6) NULL AFTER status,
    ADD COLUMN reviewed_at      DATETIME(6) NULL AFTER reviewed_by,
    ADD COLUMN manager_comment  TEXT        NULL AFTER rejection_reason,
    ADD COLUMN employee_comment TEXT        NULL AFTER manager_comment;
