-- ============================================================================
-- TimeFlow API — MySQL schema (runtime bootstrap)
--
-- This is the exact same schema as database/mysql/01_schema.sql +
-- 02_schema_extensions.sql in the project root, combined into one file so
-- scripts/init_db.py can apply it in a single executescript() call. If you
-- change one, change the other — see database/mysql/README.md for which
-- columns come from the ERD as designed vs. which are the extension
-- needed to back the frontend's review workflow.
-- ============================================================================

SET FOREIGN_KEY_CHECKS = 0;

DROP TABLE IF EXISTS connector_runs;
DROP TABLE IF EXISTS connectors;
DROP TABLE IF EXISTS invoice_items;
DROP TABLE IF EXISTS invoices;
DROP TABLE IF EXISTS billing_lines;
DROP TABLE IF EXISTS billing_runs;
DROP TABLE IF EXISTS project_billing_settings;
DROP TABLE IF EXISTS approval_delegations;
DROP TABLE IF EXISTS license_code_assignments;
DROP TABLE IF EXISTS license_activation_codes;
DROP TABLE IF EXISTS license_orders;
DROP TABLE IF EXISTS org_feature_overrides;
DROP TABLE IF EXISTS app_feature_plan_assignments;
DROP TABLE IF EXISTS app_features;
DROP TABLE IF EXISTS license_features;
DROP TABLE IF EXISTS license_prices;
DROP TABLE IF EXISTS license_plans;
DROP TABLE IF EXISTS notification_log;
DROP TABLE IF EXISTS notification_settings;
DROP TABLE IF EXISTS notifications;
DROP TABLE IF EXISTS timesheet_entries;
DROP TABLE IF EXISTS task_dependencies;
DROP TABLE IF EXISTS rag_documents;
DROP TABLE IF EXISTS holidays;
DROP TABLE IF EXISTS organization_settings;
DROP TABLE IF EXISTS app_settings;
DROP TABLE IF EXISTS leaves;
DROP TABLE IF EXISTS project_budgets;
DROP TABLE IF EXISTS project_tasks;
DROP TABLE IF EXISTS timesheets;
DROP TABLE IF EXISTS project_assignments;
DROP TABLE IF EXISTS project_bill_codes;
DROP TABLE IF EXISTS project_members;
DROP TABLE IF EXISTS projects;
DROP TABLE IF EXISTS organizations;
DROP TABLE IF EXISTS password_reset_tokens;
DROP TABLE IF EXISTS refresh_tokens;
DROP TABLE IF EXISTS oauth_accounts;
DROP TABLE IF EXISTS users;
DROP TABLE IF EXISTS roles;
DROP TABLE IF EXISTS bill_codes;

SET FOREIGN_KEY_CHECKS = 1;

-- Bill codes (master data) — see schema_sqlite.sql.
CREATE TABLE bill_codes (
    id                  CHAR(36)     NOT NULL,
    code                VARCHAR(50)  NOT NULL,
    description         VARCHAR(500) NULL,
    is_active           TINYINT(1)   NOT NULL DEFAULT 1,
    bill_type           ENUM('billable', 'non_billable') NOT NULL DEFAULT 'billable',
    organization_id     CHAR(36)     NULL,
    created_by          CHAR(36)     NULL,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_bill_codes_code (code),
    KEY idx_bill_codes_organization_id (organization_id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

-- Custom roles a superuser defines — see schema_sqlite.sql for the rationale.
CREATE TABLE roles (
    id                  CHAR(36)     NOT NULL,
    name                VARCHAR(100) NOT NULL,
    position_code       VARCHAR(40)  NULL,
    description         VARCHAR(500) NULL,
    base_role           ENUM('employee', 'manager', 'admin') NOT NULL DEFAULT 'employee',
    organization_id     CHAR(36)     NULL,
    created_by          CHAR(36)     NULL,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_roles_name (name),
    UNIQUE KEY uq_roles_position_code (position_code),
    KEY idx_roles_organization_id (organization_id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE users (
    id                  CHAR(36)     NOT NULL,
    email               VARCHAR(255) NOT NULL,
    hashed_password     VARCHAR(255) NULL,
    full_name           VARCHAR(255) NOT NULL,
    role                ENUM('employee', 'manager', 'admin') NOT NULL DEFAULT 'employee',
    manager_id          CHAR(36)     NULL,
    is_superuser        TINYINT(1)   NOT NULL DEFAULT 0,
    role_id             CHAR(36)     NULL,
    organization_id     CHAR(36)     NULL,
    is_active           TINYINT(1)   NOT NULL DEFAULT 1,
    removed_at          DATETIME(6)  NULL,
    removed_by          CHAR(36)     NULL,
    archived_at         DATETIME(6)  NULL,
    archived_by         CHAR(36)     NULL,
    purge_status        VARCHAR(20)  NULL,
    auth_provider       ENUM('local', 'google', 'microsoft', 'apple') NOT NULL DEFAULT 'local',
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_users_email (email),
    KEY idx_users_manager_id (manager_id),
    CONSTRAINT fk_users_manager
        FOREIGN KEY (manager_id) REFERENCES users (id)
        ON DELETE SET NULL ON UPDATE CASCADE,
    KEY idx_users_organization_id (organization_id),
    KEY idx_users_role_id (role_id),
    CONSTRAINT fk_users_role
        FOREIGN KEY (role_id) REFERENCES roles (id)
        ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE oauth_accounts (
    id                  CHAR(36)     NOT NULL,
    user_id             CHAR(36)     NOT NULL,
    provider            ENUM('google', 'microsoft', 'apple') NOT NULL,
    provider_user_id    VARCHAR(255) NOT NULL,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_oauth_provider_subject (provider, provider_user_id),
    KEY idx_oauth_user_id (user_id),
    CONSTRAINT fk_oauth_user
        FOREIGN KEY (user_id) REFERENCES users (id)
        ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE refresh_tokens (
    id                  CHAR(36)     NOT NULL,
    user_id             CHAR(36)     NOT NULL,
    token_hash          CHAR(64)     NOT NULL,
    expires_at          DATETIME(6)  NOT NULL,
    revoked             TINYINT(1)   NOT NULL DEFAULT 0,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    session_id          CHAR(36)     NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_refresh_token_hash (token_hash),
    KEY idx_refresh_tokens_user_id (user_id),
    KEY idx_refresh_tokens_session_id (session_id),
    CONSTRAINT fk_refresh_user
        FOREIGN KEY (user_id) REFERENCES users (id)
        ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

-- "Forgot password" links — see the matching comment in schema_sqlite.sql.
CREATE TABLE password_reset_tokens (
    id                  CHAR(36)     NOT NULL,
    user_id             CHAR(36)     NOT NULL,
    token_hash          CHAR(64)     NOT NULL,
    expires_at          DATETIME(6)  NOT NULL,
    used                TINYINT(1)   NOT NULL DEFAULT 0,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_password_reset_token_hash (token_hash),
    KEY idx_password_reset_tokens_user_id (user_id),
    CONSTRAINT fk_password_reset_user
        FOREIGN KEY (user_id) REFERENCES users (id)
        ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE organizations (
    id                  CHAR(36)     NOT NULL,
    name                VARCHAR(255) NOT NULL,
    code                VARCHAR(12)  NULL,
    description         VARCHAR(500) NULL,
    is_active           TINYINT(1)   NOT NULL DEFAULT 1,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_organizations_name (name)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

ALTER TABLE users ADD CONSTRAINT fk_users_organization
    FOREIGN KEY (organization_id) REFERENCES organizations (id)
    ON DELETE SET NULL ON UPDATE CASCADE;

ALTER TABLE bill_codes ADD CONSTRAINT fk_bill_codes_organization
    FOREIGN KEY (organization_id) REFERENCES organizations (id)
    ON DELETE SET NULL ON UPDATE CASCADE;
ALTER TABLE roles ADD CONSTRAINT fk_roles_organization
    FOREIGN KEY (organization_id) REFERENCES organizations (id)
    ON DELETE SET NULL ON UPDATE CASCADE;

CREATE TABLE projects (
    id                  CHAR(36)     NOT NULL,
    project_code        VARCHAR(40)  NULL,
    name                VARCHAR(255) NOT NULL,
    client_name         VARCHAR(255) NULL,
    organization_id     CHAR(36)     NULL,
    manager_id          CHAR(36)     NULL,
    status              ENUM('active', 'completed', 'archived') NOT NULL DEFAULT 'active',
    start_date          DATE         NULL,
    end_date            DATE         NULL,
    bill_hours          DECIMAL(5,2) NOT NULL DEFAULT 8.00,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_projects_project_code (project_code),
    KEY idx_projects_manager_id (manager_id),
    KEY idx_projects_status (status),
    KEY idx_projects_organization_id (organization_id),
    CONSTRAINT fk_projects_organization
        FOREIGN KEY (organization_id) REFERENCES organizations (id)
        ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT fk_projects_manager
        FOREIGN KEY (manager_id) REFERENCES users (id)
        ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT chk_project_dates
        CHECK (start_date IS NULL OR end_date IS NULL OR start_date <= end_date)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

-- Bill codes assigned to a project (with a project-specific rate). The
-- UNIQUE key on bill_code_id means a bill code can belong to one project only.
CREATE TABLE project_bill_codes (
    id                  CHAR(36)      NOT NULL,
    project_id          CHAR(36)      NOT NULL,
    bill_code_id        CHAR(36)      NOT NULL,
    bill_rate           DECIMAL(12,2) NOT NULL DEFAULT 0,
    role_id             CHAR(36)      NULL,
    overtime_enabled      TINYINT(1)  NOT NULL DEFAULT 0,
    overtime_percent      DECIMAL(7,2) NULL,
    created_at          DATETIME(6)   NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)   NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_project_bill_codes_bill_code (bill_code_id),
    UNIQUE KEY uq_project_bill_codes_project_role (project_id, role_id),
    KEY idx_project_bill_codes_project_id (project_id),
    CONSTRAINT fk_project_bill_codes_role
        FOREIGN KEY (role_id) REFERENCES roles (id)
        ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT fk_project_bill_codes_project
        FOREIGN KEY (project_id) REFERENCES projects (id)
        ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_project_bill_codes_bill_code
        FOREIGN KEY (bill_code_id) REFERENCES bill_codes (id)
        ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE project_members (
    id                  CHAR(36)     NOT NULL,
    project_id          CHAR(36)     NOT NULL,
    user_id             CHAR(36)     NOT NULL,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_project_member (project_id, user_id),
    KEY idx_project_members_user_id (user_id),
    CONSTRAINT fk_pm_project
        FOREIGN KEY (project_id) REFERENCES projects (id)
        ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_pm_user
        FOREIGN KEY (user_id) REFERENCES users (id)
        ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

-- TIMESHEETS: ERD columns + the review-workflow extension columns
-- (submitted_at, reviewed_at, manager_comment, employee_comment) folded
-- directly in here, since this is the app's own bootstrap schema, not
-- the standalone ERD deliverable (see database/mysql/README.md).
-- A user's assignment to a project for a date range, in a project role — see
-- schema_sqlite.sql for the rules.
CREATE TABLE project_assignments (
    id                  CHAR(36)      NOT NULL,
    assignment_code     VARCHAR(40)   NULL,
    project_id          CHAR(36)      NOT NULL,
    user_id             CHAR(36)      NOT NULL,
    role_id             CHAR(36)      NOT NULL,
    bill_code_id        CHAR(36)      NOT NULL,
    bill_rate           DECIMAL(12,2) NOT NULL DEFAULT 0,
    start_date          DATE          NOT NULL,
    end_date            DATE          NOT NULL,
    created_at          DATETIME(6)   NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)   NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_project_assignments_code (assignment_code),
    KEY idx_project_assignments_project_id (project_id),
    KEY idx_project_assignments_user_id (user_id),
    CONSTRAINT fk_project_assignments_project FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_project_assignments_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_project_assignments_role FOREIGN KEY (role_id) REFERENCES roles (id) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_project_assignments_bill_code FOREIGN KEY (bill_code_id) REFERENCES bill_codes (id) ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT chk_assignment_dates CHECK (start_date <= end_date)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE timesheets (
    id                  CHAR(36)     NOT NULL,
    user_id             CHAR(36)     NOT NULL,
    week_start_date     DATE         NOT NULL,
    week_end_date       DATE         NOT NULL,
    status              ENUM('draft', 'submitted', 'approved', 'rejected') NOT NULL DEFAULT 'draft',
    submitted_at        DATETIME(6)  NULL,
    reviewed_by         CHAR(36)     NULL,
    reviewed_at         DATETIME(6)  NULL,
    rejection_reason    TEXT         NULL,
    manager_comment     TEXT         NULL,
    employee_comment    TEXT         NULL,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_user_week (user_id, week_start_date),
    KEY idx_timesheets_status (status),
    KEY idx_timesheets_reviewed_by (reviewed_by),
    CONSTRAINT fk_timesheets_user
        FOREIGN KEY (user_id) REFERENCES users (id)
        ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_timesheets_reviewer
        FOREIGN KEY (reviewed_by) REFERENCES users (id)
        ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT chk_timesheet_week
        CHECK (week_start_date <= week_end_date)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE project_tasks (
    id                  CHAR(36)     NOT NULL,
    project_id          CHAR(36)     NOT NULL,
    external_id         VARCHAR(100) NULL,
    name                VARCHAR(255) NOT NULL,
    description         TEXT         NULL,
    is_milestone        TINYINT(1)   NOT NULL DEFAULT 0,
    status              VARCHAR(12)  NOT NULL DEFAULT 'todo',
    owner_id            CHAR(36)     NULL,
    start_date          DATE         NULL,
    due_date            DATE         NULL,
    estimated_hours     DECIMAL(8,2) NULL,
    completed_at        DATETIME(6)  NULL,
    created_by          CHAR(36)     NULL,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_project_tasks_external (project_id, external_id),
    KEY idx_project_tasks_project_id (project_id),
    KEY idx_project_tasks_owner_id (owner_id),
    CONSTRAINT fk_project_tasks_project FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_project_tasks_owner FOREIGN KEY (owner_id) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT fk_project_tasks_creator FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE task_dependencies (
    task_id             CHAR(36)     NOT NULL,
    depends_on_id       CHAR(36)     NOT NULL,
    PRIMARY KEY (task_id, depends_on_id),
    KEY idx_task_dependencies_dep (depends_on_id),
    CONSTRAINT fk_task_dependencies_task FOREIGN KEY (task_id) REFERENCES project_tasks (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_task_dependencies_dep FOREIGN KEY (depends_on_id) REFERENCES project_tasks (id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE project_budgets (
    project_id          CHAR(36)      NOT NULL,
    budget_hours        DECIMAL(10,2) NULL,
    budget_amount       DECIMAL(14,2) NULL,
    alert_pct           DECIMAL(5,2)  NOT NULL DEFAULT 80,
    updated_at          DATETIME(6)   NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (project_id),
    CONSTRAINT fk_project_budgets_project FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE timesheet_entries (
    id                  CHAR(36)     NOT NULL,
    timesheet_id        CHAR(36)     NOT NULL,
    project_id          CHAR(36)     NOT NULL,
    task_name           VARCHAR(255) NULL,
    task_id             CHAR(36)     NULL,
    entry_date          DATE         NOT NULL,
    hours               DECIMAL(4,2) NOT NULL,
    is_overtime         TINYINT(1)   NOT NULL DEFAULT 0,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    KEY idx_entries_timesheet_id (timesheet_id),
    KEY idx_entries_project_id (project_id),
    KEY idx_entries_entry_date (entry_date),
    KEY idx_entries_task_id (task_id),
    CONSTRAINT fk_entries_timesheet
        FOREIGN KEY (timesheet_id) REFERENCES timesheets (id)
        ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_entries_project
        FOREIGN KEY (project_id) REFERENCES projects (id)
        ON DELETE RESTRICT ON UPDATE CASCADE,
    CONSTRAINT fk_entries_task
        FOREIGN KEY (task_id) REFERENCES project_tasks (id)
        ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT chk_hours_range
        CHECK (hours >= 0 AND hours <= 24)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE notifications (
    id                  CHAR(36)     NOT NULL,
    user_id             CHAR(36)     NOT NULL,
    message             VARCHAR(500) NOT NULL,
    is_read             TINYINT(1)   NOT NULL DEFAULT 0,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    KEY idx_notifications_user_id (user_id),
    CONSTRAINT fk_notifications_user
        FOREIGN KEY (user_id) REFERENCES users (id)
        ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

-- Admin-controlled notification settings. scope = 'global' or an organization id.
CREATE TABLE notification_settings (
    id                  CHAR(36)     NOT NULL,
    scope               VARCHAR(36)  NOT NULL,
    type_key            VARCHAR(64)  NOT NULL,
    enabled             TINYINT(1)   NOT NULL,
    email_enabled       TINYINT(1)   NOT NULL DEFAULT 0,
    params              TEXT         NULL,
    updated_by          CHAR(36)     NULL,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_notification_settings (scope, type_key)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

-- Which overdue reminders were sent, so they repeat only every N days and stop after a maximum.
CREATE TABLE notification_log (
    id                  CHAR(36)     NOT NULL,
    type_key            VARCHAR(64)  NOT NULL,
    subject_key         VARCHAR(100) NOT NULL,
    user_id             CHAR(36)     NOT NULL,
    send_count          INT          NOT NULL DEFAULT 1,
    last_sent_at        DATETIME(6)  NOT NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_notification_log (type_key, subject_key, user_id),
    KEY idx_notification_log_sent (last_sent_at),
    CONSTRAINT fk_notification_log_user
        FOREIGN KEY (user_id) REFERENCES users (id)
        ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- Licensing module — see the matching comment in schema_sqlite.sql for the
-- design intent (self-contained, no FKs into any other Tsheet table, meant
-- to be copy-pasted into other apps' backends alongside its models/
-- repository/service/router files).
-- ----------------------------------------------------------------------------

CREATE TABLE license_plans (
    id                  CHAR(36)     NOT NULL,
    `key`               VARCHAR(50)  NOT NULL,
    name                VARCHAR(255) NOT NULL,
    sort_order          INT          NOT NULL DEFAULT 0,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_license_plans_key (`key`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE license_prices (
    id                  CHAR(36)     NOT NULL,
    plan_id             CHAR(36)     NOT NULL,
    billing_type        ENUM('individual_monthly', 'individual_yearly', 'enterprise_monthly', 'enterprise_yearly') NOT NULL,
    price               DECIMAL(12,2) NOT NULL,
    currency            VARCHAR(8)   NOT NULL DEFAULT 'INR',
    min_users           INT          NULL,
    payment_url         VARCHAR(1000) NULL,
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_license_price_plan_billing (plan_id, billing_type),
    KEY idx_license_prices_plan_id (plan_id),
    CONSTRAINT fk_license_prices_plan
        FOREIGN KEY (plan_id) REFERENCES license_plans (id)
        ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE license_features (
    id                  CHAR(36)     NOT NULL,
    plan_id             CHAR(36)     NOT NULL,
    text                VARCHAR(500) NOT NULL,
    sort_order          INT          NOT NULL DEFAULT 0,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    KEY idx_license_features_plan_id (plan_id),
    CONSTRAINT fk_license_features_plan
        FOREIGN KEY (plan_id) REFERENCES license_plans (id)
        ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

-- Plan-based feature management: a global catalog of application features,
-- each independently assignable to Standard and/or Premium — see the
-- matching comment in schema_sqlite.sql for the full rationale.
CREATE TABLE app_features (
    id                  CHAR(36)     NOT NULL,
    `key`               VARCHAR(100) NOT NULL,
    name                VARCHAR(255) NOT NULL,
    description         VARCHAR(1000) NULL,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_app_features_key (`key`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE app_feature_plan_assignments (
    id                  CHAR(36)     NOT NULL,
    feature_id          CHAR(36)     NOT NULL,
    plan_id             CHAR(36)     NOT NULL,
    enabled             TINYINT(1)   NOT NULL DEFAULT 1,
    is_default          TINYINT(1)   NOT NULL DEFAULT 1,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_app_feature_plan_assignments (feature_id, plan_id),
    KEY idx_app_feature_plan_assignments_feature_id (feature_id),
    KEY idx_app_feature_plan_assignments_plan_id (plan_id),
    CONSTRAINT fk_app_feature_plan_assignments_feature
        FOREIGN KEY (feature_id) REFERENCES app_features (id)
        ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_app_feature_plan_assignments_plan
        FOREIGN KEY (plan_id) REFERENCES license_plans (id)
        ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

-- Per-customer feature overrides: forces one feature on or off for one organization, taking
-- precedence over what the plan says. No row = follow the plan.
CREATE TABLE org_feature_overrides (
    id                  CHAR(36)     NOT NULL,
    organization_id     CHAR(36)     NOT NULL,
    feature_id          CHAR(36)     NOT NULL,
    enabled             TINYINT(1)   NOT NULL,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_org_feature_overrides (organization_id, feature_id),
    KEY idx_org_feature_overrides_org (organization_id),
    CONSTRAINT fk_org_feature_overrides_org
        FOREIGN KEY (organization_id) REFERENCES organizations (id)
        ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_org_feature_overrides_feature
        FOREIGN KEY (feature_id) REFERENCES app_features (id)
        ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

-- Razorpay checkout attempts, one row per order created. `status` starts
-- 'created' when the order is opened with Razorpay and moves to 'paid'
-- only after /licensing/checkout/verify confirms the payment signature —
-- never trust a client-reported success without that check.
CREATE TABLE license_orders (
    id                  CHAR(36)     NOT NULL,
    user_id             CHAR(36)     NOT NULL,
    plan_id             CHAR(36)     NOT NULL,
    billing_type        ENUM('individual_monthly', 'individual_yearly', 'enterprise_monthly', 'enterprise_yearly') NOT NULL,
    amount              DECIMAL(12,2) NOT NULL,
    currency            VARCHAR(8)   NOT NULL DEFAULT 'INR',
    razorpay_order_id   VARCHAR(64)  NOT NULL,
    razorpay_payment_id VARCHAR(64)  NULL,
    seats               INT          NOT NULL DEFAULT 1,
    organization_id     CHAR(36)     NULL,
    status              ENUM('created', 'paid', 'failed') NOT NULL DEFAULT 'created',
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_license_orders_razorpay_order_id (razorpay_order_id),
    KEY idx_license_orders_user_id (user_id),
    KEY idx_license_orders_org (organization_id),
    CONSTRAINT fk_license_orders_org
        FOREIGN KEY (organization_id) REFERENCES organizations (id)
        ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT fk_license_orders_user
        FOREIGN KEY (user_id) REFERENCES users (id)
        ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_license_orders_plan
        FOREIGN KEY (plan_id) REFERENCES license_plans (id)
        ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

-- Activation codes generated by the separate codegen/ app and registered
-- here so a superuser can map users onto them. `total_seats` and
-- `expires_at` are never typed in by the superuser — they're decoded from
-- the code's signed payload when it's registered (see
-- app/services/activation_code.py and app/services/licensing_service.py's
-- create_activation_code). `expires_at` is an ISO date ("YYYY-MM-DD").
-- the code grants access through the end of that day.
-- `code` is VARCHAR(400): a real signed code (prefix + base64 payload +
-- hex signature) runs well past 100 characters, unlike a short
-- hand-typed placeholder code.
CREATE TABLE license_activation_codes (
    id                  CHAR(36)     NOT NULL,
    code                VARCHAR(400) NOT NULL,
    plan_id             CHAR(36)     NOT NULL,
    total_seats         INT          NOT NULL,
    expires_at          DATE         NOT NULL,
    organization_id     CHAR(36)     NULL,
    starts_at           DATE         NULL,
    is_enabled          TINYINT(1)   NOT NULL DEFAULT 1,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_license_activation_codes_code (code),
    KEY idx_license_activation_codes_org (organization_id),
    KEY idx_license_activation_codes_plan_id (plan_id),
    CONSTRAINT fk_license_activation_codes_plan
        FOREIGN KEY (plan_id) REFERENCES license_plans (id)
        ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_license_activation_codes_org
        FOREIGN KEY (organization_id) REFERENCES organizations (id)
        ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT chk_license_activation_codes_seats CHECK (total_seats >= 1)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE license_code_assignments (
    id                  CHAR(36)     NOT NULL,
    code_id             CHAR(36)     NOT NULL,
    user_id             CHAR(36)     NOT NULL,
    assigned_at         DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_license_code_assignments_code_user (code_id, user_id),
    KEY idx_license_code_assignments_code_id (code_id),
    KEY idx_license_code_assignments_user_id (user_id),
    CONSTRAINT fk_license_code_assignments_code
        FOREIGN KEY (code_id) REFERENCES license_activation_codes (id)
        ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_license_code_assignments_user
        FOREIGN KEY (user_id) REFERENCES users (id)
        ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE approval_delegations (
    id                  CHAR(36)     NOT NULL,
    manager_id          CHAR(36)     NOT NULL,
    mode                VARCHAR(10)  NOT NULL,
    delegate_id         CHAR(36)     NULL,
    start_date          DATE         NOT NULL,
    end_date            DATE         NOT NULL,
    ai_rules            TEXT         NULL,
    revoked_at          DATETIME(6)  NULL,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    KEY idx_approval_delegations_manager_id (manager_id),
    KEY idx_approval_delegations_delegate_id (delegate_id),
    CONSTRAINT fk_approval_delegations_manager FOREIGN KEY (manager_id) REFERENCES users (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_approval_delegations_delegate FOREIGN KEY (delegate_id) REFERENCES users (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT chk_delegation_dates CHECK (start_date <= end_date)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE project_billing_settings (
    project_id          CHAR(36)     NOT NULL,
    billing_model       VARCHAR(20)  NOT NULL DEFAULT 'time_material',
    fixed_price         DECIMAL(14,2) NULL,
    budgeted_cost       DECIMAL(14,2) NULL,
    currency            VARCHAR(8)   NOT NULL DEFAULT 'INR',
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (project_id),
    CONSTRAINT fk_billing_settings_project FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE billing_runs (
    id                  CHAR(36)     NOT NULL,
    project_id          CHAR(36)     NOT NULL,
    period_start        DATE         NOT NULL,
    period_end          DATE         NOT NULL,
    billing_model       VARCHAR(20)  NOT NULL,
    currency            VARCHAR(8)   NOT NULL DEFAULT 'INR',
    status              VARCHAR(10)  NOT NULL DEFAULT 'draft',
    invoice_ref         VARCHAR(100) NULL,
    notes               TEXT         NULL,
    created_by          CHAR(36)     NULL,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    ready_at            DATETIME(6)  NULL,
    invoiced_at         DATETIME(6)  NULL,
    PRIMARY KEY (id),
    KEY idx_billing_runs_project_id (project_id),
    CONSTRAINT fk_billing_runs_project FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_billing_runs_creator FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE billing_lines (
    id                  CHAR(36)     NOT NULL,
    run_id              CHAR(36)     NOT NULL,
    kind                VARCHAR(12)  NOT NULL,
    description         VARCHAR(500) NOT NULL,
    line_date           DATE         NULL,
    user_id             CHAR(36)     NULL,
    user_name           VARCHAR(200) NULL,
    bill_code           VARCHAR(100) NULL,
    hours               DECIMAL(10,2) NULL,
    rate                DECIMAL(14,2) NULL,
    cost                DECIMAL(14,2) NULL,
    markup_pct          DECIMAL(7,2) NULL,
    amount              DECIMAL(14,2) NOT NULL DEFAULT 0,
    sort_order          INT          NOT NULL DEFAULT 0,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    KEY idx_billing_lines_run_id (run_id),
    CONSTRAINT fk_billing_lines_run FOREIGN KEY (run_id) REFERENCES billing_runs (id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE invoices (
    id                  CHAR(36)     NOT NULL,
    invoice_number      VARCHAR(40)  NOT NULL,
    run_id              CHAR(36)     NOT NULL,
    project_id          CHAR(36)     NOT NULL,
    project_name        VARCHAR(255) NOT NULL,
    issuer_name         VARCHAR(255) NULL,
    bill_to_name        VARCHAR(255) NOT NULL,
    bill_to_address     TEXT         NULL,
    issue_date          DATE         NOT NULL,
    due_date            DATE         NOT NULL,
    currency            VARCHAR(8)   NOT NULL DEFAULT 'INR',
    status              VARCHAR(10)  NOT NULL DEFAULT 'issued',
    tax_pct             DECIMAL(7,2) NOT NULL DEFAULT 0,
    subtotal            DECIMAL(14,2) NOT NULL DEFAULT 0,
    tax_amount          DECIMAL(14,2) NOT NULL DEFAULT 0,
    total               DECIMAL(14,2) NOT NULL DEFAULT 0,
    notes               TEXT         NULL,
    paid_at             DATE         NULL,
    created_by          CHAR(36)     NULL,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_invoices_number (invoice_number),
    KEY idx_invoices_project_id (project_id),
    KEY idx_invoices_run_id (run_id),
    CONSTRAINT fk_invoices_run FOREIGN KEY (run_id) REFERENCES billing_runs (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_invoices_project FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_invoices_creator FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE invoice_items (
    id                  CHAR(36)     NOT NULL,
    invoice_id          CHAR(36)     NOT NULL,
    kind                VARCHAR(12)  NOT NULL,
    description         VARCHAR(600) NOT NULL,
    quantity            DECIMAL(12,2) NOT NULL DEFAULT 1,
    unit                VARCHAR(20)  NULL,
    unit_price          DECIMAL(14,2) NOT NULL DEFAULT 0,
    amount              DECIMAL(14,2) NOT NULL DEFAULT 0,
    sort_order          INT          NOT NULL DEFAULT 0,
    PRIMARY KEY (id),
    KEY idx_invoice_items_invoice_id (invoice_id),
    CONSTRAINT fk_invoice_items_invoice FOREIGN KEY (invoice_id) REFERENCES invoices (id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE connectors (
    id                  CHAR(36)     NOT NULL,
    organization_id     CHAR(36)     NULL,
    name                VARCHAR(150) NOT NULL,
    source_type         VARCHAR(10)  NOT NULL,
    config              MEDIUMTEXT   NOT NULL,
    mapping             MEDIUMTEXT   NOT NULL,
    target              VARCHAR(10)  NOT NULL DEFAULT 'projects',
    schedule_frequency  VARCHAR(10)  NOT NULL DEFAULT 'none',
    schedule_time       VARCHAR(5)   NOT NULL DEFAULT '09:00',
    schedule_weekday    INT          NOT NULL DEFAULT 0,
    schedule_day        INT          NOT NULL DEFAULT 1,
    schedule_tz_offset  INT          NOT NULL DEFAULT 0,
    next_run_at         DATETIME     NULL,
    schedule_failures   INT          NOT NULL DEFAULT 0,
    schedule_note       VARCHAR(255) NULL,
    on_duplicate        VARCHAR(10)  NOT NULL DEFAULT 'skip',
    created_by          CHAR(36)     NULL,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    KEY idx_connectors_org (organization_id),
    CONSTRAINT fk_connectors_org FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT fk_connectors_creator FOREIGN KEY (created_by) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE connector_runs (
    id                  CHAR(36)     NOT NULL,
    connector_id        CHAR(36)     NOT NULL,
    status              VARCHAR(12)  NOT NULL,
    started_at          DATETIME(6)  NOT NULL,
    finished_at         DATETIME(6)  NULL,
    source_rows         INT          NOT NULL DEFAULT 0,
    created             INT          NOT NULL DEFAULT 0,
    skipped             INT          NOT NULL DEFAULT 0,
    failed              INT          NOT NULL DEFAULT 0,
    bill_codes_added    INT          NOT NULL DEFAULT 0,
    bill_codes_created  INT          NOT NULL DEFAULT 0,
    report              LONGTEXT     NULL,
    triggered_by        CHAR(36)     NULL,
    trigger_kind        VARCHAR(10)  NOT NULL DEFAULT 'manual',
    PRIMARY KEY (id),
    KEY idx_connector_runs_connector_id (connector_id),
    CONSTRAINT fk_connector_runs_connector FOREIGN KEY (connector_id) REFERENCES connectors (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_connector_runs_user FOREIGN KEY (triggered_by) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

-- Leave calendar: one row per leave an employee marks (or imports). days = working days (0.5 for a half day).
CREATE TABLE leaves (
    id                  CHAR(36)     NOT NULL,
    user_id             CHAR(36)     NOT NULL,
    organization_id     CHAR(36)     NULL,
    leave_type          ENUM('annual', 'sick', 'casual', 'comp', 'unpaid') NOT NULL,
    from_date           DATE         NOT NULL,
    to_date             DATE         NOT NULL,
    day_part            ENUM('full', 'first', 'second') NOT NULL DEFAULT 'full',
    days                DECIMAL(4,1) NOT NULL,
    reason              VARCHAR(120) NULL,
    source              VARCHAR(10)  NOT NULL DEFAULT 'manual',
    status              ENUM('pending', 'approved', 'rejected') NOT NULL DEFAULT 'pending',
    reviewed_by         CHAR(36)     NULL,
    reviewed_at         DATETIME(6)  NULL,
    review_note         VARCHAR(255) NULL,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    KEY idx_leaves_user_dates (user_id, from_date, to_date),
    KEY idx_leaves_org_dates (organization_id, from_date),
    CONSTRAINT fk_leaves_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_leaves_reviewer FOREIGN KEY (reviewed_by) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT fk_leaves_organization FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

-- Organization settings (country for holidays, default currency) and per-organization holidays.
CREATE TABLE organization_settings (
    organization_id     CHAR(36)     NOT NULL,
    country_code        VARCHAR(8)   NULL,
    currency            VARCHAR(8)   NULL,
    idle_timeout_minutes INT         NULL,
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (organization_id),
    CONSTRAINT fk_org_settings_org FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

CREATE TABLE holidays (
    id                  CHAR(36)     NOT NULL,
    organization_id     CHAR(36)     NOT NULL,
    holiday_date        DATE         NOT NULL,
    name                VARCHAR(150) NOT NULL,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_holidays_org_date (organization_id, holiday_date),
    CONSTRAINT fk_holidays_org FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

-- Document knowledge base (Documents menu). One row per uploaded file. The text chunks and their vectors live in Milvus.
CREATE TABLE rag_documents (
    id                  CHAR(36)     NOT NULL,
    organization_id     CHAR(36)     NOT NULL,
    filename            VARCHAR(255) NOT NULL,
    file_type           VARCHAR(8)   NOT NULL,
    size_bytes          BIGINT       NOT NULL,
    sha256              CHAR(64)     NOT NULL,
    storage_path        VARCHAR(500) NOT NULL,
    status              ENUM('queued','processing','ready','failed') NOT NULL DEFAULT 'queued',
    access_level        ENUM('managers','admins','superuser') NOT NULL DEFAULT 'managers',
    error               VARCHAR(600) NULL,
    chunk_count         INT          NOT NULL DEFAULT 0,
    page_count          INT          NOT NULL DEFAULT 0,
    embed_key           VARCHAR(200) NULL,
    uploaded_by         CHAR(36)     NULL,
    created_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at          DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (id),
    UNIQUE KEY uq_rag_documents_org_sha (organization_id, sha256),
    KEY idx_rag_documents_org (organization_id, created_at),
    KEY idx_rag_documents_status (status, updated_at),
    CONSTRAINT fk_rag_documents_org FOREIGN KEY (organization_id) REFERENCES organizations (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_rag_documents_user FOREIGN KEY (uploaded_by) REFERENCES users (id) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;
