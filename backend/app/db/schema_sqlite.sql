-- ============================================================================
-- TimeFlow API — SQLite schema (runtime bootstrap, dev/local use)
-- Mirrors app/db/schema_mysql.sql column-for-column so the app behaves
-- identically on either engine. See database/mysql/README.md for how
-- this maps to the ERD.
-- ============================================================================

PRAGMA foreign_keys = ON;

-- Bill codes (master data) — maintained by the Superuser. Deactivate rather
-- than delete so historical references stay meaningful.
CREATE TABLE IF NOT EXISTS bill_codes (
    id                  TEXT PRIMARY KEY,
    code                TEXT NOT NULL UNIQUE,
    description         TEXT,
    is_active           INTEGER NOT NULL DEFAULT 1,
    -- billable = hours logged under this code are chargeable; non_billable = they are not.
    bill_type           TEXT NOT NULL DEFAULT 'billable' CHECK (bill_type IN ('billable', 'non_billable')),
    -- The organization this code belongs to; NULL = not assigned to one yet (superuser-only until it is).
    organization_id     TEXT REFERENCES organizations(id) ON DELETE SET NULL,
    -- Who created it. A manager sees only the bill codes they created; admins see their whole organization's.
    created_by          TEXT,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);

-- Custom roles a superuser defines (a name + description + the access level
-- it carries). "Superuser" can never be created here: it is not an access level
-- and reserved names are rejected in the service layer.
CREATE TABLE IF NOT EXISTS roles (
    id                  TEXT PRIMARY KEY,
    name                TEXT NOT NULL UNIQUE,
    position_code       TEXT,                   -- POS-0001, auto-generated unless typed; unique
    description         TEXT,
    base_role           TEXT NOT NULL CHECK (base_role IN ('employee', 'manager', 'admin')) DEFAULT 'employee',
    -- The organization this role belongs to; NULL = not assigned to one yet (superuser-only until it is).
    organization_id     TEXT REFERENCES organizations(id) ON DELETE SET NULL,
    -- Who created it. A manager sees only the positions they created (and those on projects they manage).
    created_by          TEXT,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id                  TEXT PRIMARY KEY,
    email               TEXT NOT NULL UNIQUE,
    hashed_password     TEXT,
    full_name           TEXT NOT NULL,
    role                TEXT NOT NULL CHECK (role IN ('employee', 'manager', 'admin')) DEFAULT 'employee',
    manager_id          TEXT REFERENCES users(id) ON DELETE SET NULL,
    is_superuser        INTEGER NOT NULL DEFAULT 0,
    role_id             TEXT REFERENCES roles(id) ON DELETE SET NULL,
    organization_id     TEXT REFERENCES organizations(id) ON DELETE SET NULL,
    is_active           INTEGER NOT NULL DEFAULT 1,
    removed_at          TEXT,
    removed_by          TEXT,
    archived_at         TEXT,
    archived_by         TEXT,
    purge_status        TEXT,
    auth_provider       TEXT NOT NULL CHECK (auth_provider IN ('local', 'google', 'microsoft', 'apple')) DEFAULT 'local',
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_users_manager_id ON users(manager_id);

CREATE TABLE IF NOT EXISTS oauth_accounts (
    id                  TEXT PRIMARY KEY,
    user_id             TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    provider            TEXT NOT NULL CHECK (provider IN ('google', 'microsoft', 'apple')),
    provider_user_id    TEXT NOT NULL,
    created_at          TEXT NOT NULL,
    UNIQUE (provider, provider_user_id)
);
CREATE INDEX IF NOT EXISTS idx_oauth_user_id ON oauth_accounts(user_id);

CREATE TABLE IF NOT EXISTS refresh_tokens (
    id                  TEXT PRIMARY KEY,
    user_id             TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash          TEXT NOT NULL UNIQUE,
    expires_at          TEXT NOT NULL,
    revoked             INTEGER NOT NULL DEFAULT 0,
    created_at          TEXT NOT NULL,
    -- One id for a whole sign-in: kept when the refresh token rotates and carried inside its access tokens,
    -- so ending the session (User Session Management, logout, password reset) rejects them at once.
    session_id          TEXT
);
CREATE INDEX IF NOT EXISTS idx_refresh_tokens_user_id ON refresh_tokens(user_id);
CREATE INDEX IF NOT EXISTS idx_refresh_tokens_session_id ON refresh_tokens(session_id);

-- "Forgot password" links. Only the SHA-256 hash of the token is stored
-- (see app/core/security.py's generate_password_reset_token /
-- hash_opaque_token) — the raw token only ever exists in the emailed
-- link and the client's URL fragment, never in the database or logs.
-- Single-use (`used`) and short-lived (see PASSWORD_RESET_TOKEN_EXPIRE_MINUTES).
CREATE TABLE IF NOT EXISTS password_reset_tokens (
    id                  TEXT PRIMARY KEY,
    user_id             TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash          TEXT NOT NULL UNIQUE,
    expires_at          TEXT NOT NULL,
    used                INTEGER NOT NULL DEFAULT 0,
    created_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_password_reset_tokens_user_id ON password_reset_tokens(user_id);

-- Organizations (master data) that projects can belong to.
CREATE TABLE IF NOT EXISTS organizations (
    id                  TEXT PRIMARY KEY,
    name                TEXT NOT NULL UNIQUE,
    code                TEXT,                   -- used in this organization's project codes (ABC -> PRJ-ABC-0001)
    description         TEXT,
    is_active           INTEGER NOT NULL DEFAULT 1,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id                  TEXT PRIMARY KEY,
    project_code        TEXT,                   -- PRJ-0001, auto-generated unless typed; unique
    name                TEXT NOT NULL,
    client_name         TEXT,
    organization_id     TEXT REFERENCES organizations(id) ON DELETE SET NULL,
    manager_id          TEXT REFERENCES users(id) ON DELETE SET NULL,
    status              TEXT NOT NULL CHECK (status IN ('active', 'completed', 'archived')) DEFAULT 'active',
    start_date          TEXT,
    end_date            TEXT,
    bill_hours          REAL NOT NULL DEFAULT 8,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_projects_project_code ON projects(project_code);
CREATE INDEX IF NOT EXISTS idx_projects_manager_id ON projects(manager_id);
CREATE INDEX IF NOT EXISTS idx_projects_organization_id ON projects(organization_id);
CREATE INDEX IF NOT EXISTS idx_projects_status ON projects(status);

-- Bill codes assigned to a project, each with a project-specific bill rate.
-- UNIQUE(bill_code_id): a bill code can belong to at most one project.
CREATE TABLE IF NOT EXISTS project_bill_codes (
    id                  TEXT PRIMARY KEY,
    project_id          TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    bill_code_id        TEXT NOT NULL UNIQUE REFERENCES bill_codes(id) ON DELETE RESTRICT,
    bill_rate           REAL NOT NULL DEFAULT 0,
    -- The project role this bill code is mapped to on this project. Creating
    -- an assignment with that role automatically maps this bill code (and
    -- rate) onto the assignment. NULL = not mapped to any role.
    role_id             TEXT REFERENCES roles(id) ON DELETE SET NULL,
    -- Overtime on this line: when enabled, overtime hours are billed at overtime_percent % of bill_rate.
    overtime_enabled INTEGER NOT NULL DEFAULT 0,
    overtime_percent REAL,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_project_bill_codes_project_id ON project_bill_codes(project_id);
-- One bill code per role per project (NULLs, i.e. unmapped codes, are exempt).
CREATE UNIQUE INDEX IF NOT EXISTS uq_project_bill_codes_project_role ON project_bill_codes(project_id, role_id);

CREATE TABLE IF NOT EXISTS project_members (
    id                  TEXT PRIMARY KEY,
    project_id          TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_id             TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at          TEXT NOT NULL,
    UNIQUE (project_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_project_members_user_id ON project_members(user_id);

-- A user's assignment to a project for a date range, in a project role. The
-- bill code and rate are the ones mapped to that role on the project at the
-- time of assignment (snapshotted, so later rate edits don't rewrite history).
-- An assignment's end_date must be before the project's end date (enforced in
-- app/services/assignment_service.py).
CREATE TABLE IF NOT EXISTS project_assignments (
    id                  TEXT PRIMARY KEY,
    assignment_code     TEXT,                   -- ASN-0001, auto-generated; unique
    project_id          TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_id             TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role_id             TEXT NOT NULL REFERENCES roles(id) ON DELETE RESTRICT,
    bill_code_id        TEXT NOT NULL REFERENCES bill_codes(id) ON DELETE RESTRICT,
    bill_rate           REAL NOT NULL DEFAULT 0,
    start_date          TEXT NOT NULL,
    end_date            TEXT NOT NULL,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_project_assignments_code ON project_assignments(assignment_code);
CREATE UNIQUE INDEX IF NOT EXISTS uq_roles_position_code ON roles(position_code);
CREATE INDEX IF NOT EXISTS idx_project_assignments_project_id ON project_assignments(project_id);
CREATE INDEX IF NOT EXISTS idx_project_assignments_user_id ON project_assignments(user_id);

-- Tasks and milestones of a project; hours can be logged against a task (timesheet_entries.task_id).
-- Project budgets (hours and/or money) are compared with logged and billed time.
CREATE TABLE IF NOT EXISTS project_tasks (
    id                  TEXT PRIMARY KEY,
    project_id          TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    external_id         TEXT,
    name                TEXT NOT NULL,
    description         TEXT,
    is_milestone        INTEGER NOT NULL DEFAULT 0,
    status              TEXT NOT NULL CHECK (status IN ('todo', 'in_progress', 'blocked', 'done', 'cancelled')) DEFAULT 'todo',
    owner_id            TEXT REFERENCES users(id) ON DELETE SET NULL,
    start_date          TEXT,
    due_date            TEXT,
    estimated_hours     REAL,
    completed_at        TEXT,
    created_by          TEXT REFERENCES users(id) ON DELETE SET NULL,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_project_tasks_project_id ON project_tasks(project_id);
CREATE INDEX IF NOT EXISTS idx_project_tasks_owner_id ON project_tasks(owner_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_project_tasks_external ON project_tasks(project_id, external_id);

-- Finish-to-start: `task_id` can't start until `depends_on_id` is finished. Both tasks are in the same project.
CREATE TABLE IF NOT EXISTS task_dependencies (
    task_id             TEXT NOT NULL REFERENCES project_tasks(id) ON DELETE CASCADE,
    depends_on_id       TEXT NOT NULL REFERENCES project_tasks(id) ON DELETE CASCADE,
    PRIMARY KEY (task_id, depends_on_id),
    CHECK (task_id <> depends_on_id)
);
CREATE INDEX IF NOT EXISTS idx_task_dependencies_dep ON task_dependencies(depends_on_id);

CREATE TABLE IF NOT EXISTS project_budgets (
    project_id          TEXT PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
    budget_hours        REAL,
    budget_amount       REAL,
    alert_pct           REAL NOT NULL DEFAULT 80,
    updated_at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS timesheets (
    id                  TEXT PRIMARY KEY,
    user_id             TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    week_start_date     TEXT NOT NULL,
    week_end_date       TEXT NOT NULL,
    status              TEXT NOT NULL CHECK (status IN ('draft', 'submitted', 'approved', 'rejected')) DEFAULT 'draft',
    submitted_at        TEXT,
    reviewed_by         TEXT REFERENCES users(id) ON DELETE SET NULL,
    reviewed_at         TEXT,
    rejection_reason    TEXT,
    manager_comment     TEXT,
    employee_comment    TEXT,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL,
    UNIQUE (user_id, week_start_date)
);
CREATE INDEX IF NOT EXISTS idx_timesheets_status ON timesheets(status);

CREATE TABLE IF NOT EXISTS timesheet_entries (
    id                  TEXT PRIMARY KEY,
    timesheet_id        TEXT NOT NULL REFERENCES timesheets(id) ON DELETE CASCADE,
    project_id          TEXT NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
    task_name           TEXT,
    task_id             TEXT REFERENCES project_tasks(id) ON DELETE SET NULL,
    entry_date          TEXT NOT NULL,
    hours               REAL NOT NULL CHECK (hours >= 0 AND hours <= 24),
    is_overtime         INTEGER NOT NULL DEFAULT 0,  -- 1 = overtime hours (billed at the bill code's overtime %)
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_entries_timesheet_id ON timesheet_entries(timesheet_id);
CREATE INDEX IF NOT EXISTS idx_entries_project_id ON timesheet_entries(project_id);
CREATE INDEX IF NOT EXISTS idx_entries_entry_date ON timesheet_entries(entry_date);
CREATE INDEX IF NOT EXISTS idx_entries_task_id ON timesheet_entries(task_id);

CREATE TABLE IF NOT EXISTS notifications (
    id                  TEXT PRIMARY KEY,
    user_id             TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    message             TEXT NOT NULL,
    is_read             INTEGER NOT NULL DEFAULT 0,
    created_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_notifications_user_id ON notifications(user_id);

-- Admin-controlled notification settings. scope = 'global' or an organization id (no FK so 'global' fits).
CREATE TABLE IF NOT EXISTS notification_settings (
    id                  TEXT PRIMARY KEY,
    scope               TEXT NOT NULL,
    type_key            TEXT NOT NULL,
    enabled             INTEGER NOT NULL,
    email_enabled       INTEGER NOT NULL DEFAULT 0,
    params              TEXT,
    updated_by          TEXT,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL,
    UNIQUE (scope, type_key)
);

-- Which overdue reminders were sent, so they repeat only every N days and stop after a maximum.
CREATE TABLE IF NOT EXISTS notification_log (
    id                  TEXT PRIMARY KEY,
    type_key            TEXT NOT NULL,
    subject_key         TEXT NOT NULL,
    user_id             TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    send_count          INTEGER NOT NULL DEFAULT 1,
    last_sent_at        TEXT NOT NULL,
    UNIQUE (type_key, subject_key, user_id)
);
CREATE INDEX IF NOT EXISTS idx_notification_log_sent ON notification_log(last_sent_at);

-- Billing: per-project billing model, billing runs (invoice drafts) and their lines.
CREATE TABLE IF NOT EXISTS project_billing_settings (
    project_id          TEXT PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
    billing_model       TEXT NOT NULL CHECK (billing_model IN ('time_material', 'fixed_price')) DEFAULT 'time_material',
    fixed_price         REAL,
    budgeted_cost       REAL,
    currency            TEXT NOT NULL DEFAULT 'INR',
    updated_at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS billing_runs (
    id                  TEXT PRIMARY KEY,
    project_id          TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    period_start        TEXT NOT NULL,
    period_end          TEXT NOT NULL,
    billing_model       TEXT NOT NULL,
    currency            TEXT NOT NULL DEFAULT 'INR',
    status              TEXT NOT NULL CHECK (status IN ('draft', 'ready', 'invoiced')) DEFAULT 'draft',
    invoice_ref         TEXT,
    notes               TEXT,
    created_by          TEXT REFERENCES users(id) ON DELETE SET NULL,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL,
    ready_at            TEXT,
    invoiced_at         TEXT
);
CREATE INDEX IF NOT EXISTS idx_billing_runs_project_id ON billing_runs(project_id);

CREATE TABLE IF NOT EXISTS billing_lines (
    id                  TEXT PRIMARY KEY,
    run_id              TEXT NOT NULL REFERENCES billing_runs(id) ON DELETE CASCADE,
    kind                TEXT NOT NULL CHECK (kind IN ('effort', 'fixed', 'expense', 'adjustment')),
    description         TEXT NOT NULL,
    line_date           TEXT,
    user_id             TEXT REFERENCES users(id) ON DELETE SET NULL,
    user_name           TEXT,
    bill_code           TEXT,
    hours               REAL,
    rate                REAL,
    cost                REAL,
    markup_pct          REAL,
    amount              REAL NOT NULL DEFAULT 0,
    sort_order          INTEGER NOT NULL DEFAULT 0,
    created_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_billing_lines_run_id ON billing_lines(run_id);

-- Invoicing: an invoice is created from a Ready billing run; its items are a snapshot of what is billed.
CREATE TABLE IF NOT EXISTS invoices (
    id                  TEXT PRIMARY KEY,
    invoice_number      TEXT NOT NULL UNIQUE,
    run_id              TEXT NOT NULL REFERENCES billing_runs(id) ON DELETE CASCADE,
    project_id          TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    project_name        TEXT NOT NULL,
    issuer_name         TEXT,
    bill_to_name        TEXT NOT NULL,
    bill_to_address     TEXT,
    issue_date          TEXT NOT NULL,
    due_date            TEXT NOT NULL,
    currency            TEXT NOT NULL DEFAULT 'INR',
    status              TEXT NOT NULL CHECK (status IN ('issued', 'paid', 'void')) DEFAULT 'issued',
    tax_pct             REAL NOT NULL DEFAULT 0,
    subtotal            REAL NOT NULL DEFAULT 0,
    tax_amount          REAL NOT NULL DEFAULT 0,
    total               REAL NOT NULL DEFAULT 0,
    notes               TEXT,
    paid_at             TEXT,
    created_by          TEXT REFERENCES users(id) ON DELETE SET NULL,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_invoices_project_id ON invoices(project_id);
CREATE INDEX IF NOT EXISTS idx_invoices_run_id ON invoices(run_id);

CREATE TABLE IF NOT EXISTS invoice_items (
    id                  TEXT PRIMARY KEY,
    invoice_id          TEXT NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    kind                TEXT NOT NULL,
    description         TEXT NOT NULL,
    quantity            REAL NOT NULL DEFAULT 1,
    unit                TEXT,
    unit_price          REAL NOT NULL DEFAULT 0,
    amount              REAL NOT NULL DEFAULT 0,
    sort_order          INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_invoice_items_invoice_id ON invoice_items(invoice_id);

-- Connectors: saved data-source definitions (file / http) that import projects, plus a log of every run.
CREATE TABLE IF NOT EXISTS connectors (
    id                  TEXT PRIMARY KEY,
    -- Connectors are per organization: what they import lands in this organization (NULL = made before that; superuser only).
    organization_id     TEXT REFERENCES organizations(id) ON DELETE SET NULL,
    name                TEXT NOT NULL,
    source_type         TEXT NOT NULL CHECK (source_type IN ('file', 'http')),
    config              TEXT NOT NULL DEFAULT '{}',
    mapping             TEXT NOT NULL DEFAULT '{}',
    target              TEXT NOT NULL DEFAULT 'projects',   -- what it imports: 'projects' or 'tasks'
    schedule_frequency  TEXT NOT NULL DEFAULT 'none',       -- none | hourly | daily | weekly | monthly (http sources only)
    schedule_time       TEXT NOT NULL DEFAULT '09:00',      -- HH:MM in the schedule's own time zone (minute only, for hourly)
    schedule_weekday    INTEGER NOT NULL DEFAULT 0,         -- weekly: 0 = Monday ... 6 = Sunday
    schedule_day        INTEGER NOT NULL DEFAULT 1,         -- monthly: day of month, 1-28
    schedule_tz_offset  INTEGER NOT NULL DEFAULT 0,         -- minutes east of UTC
    next_run_at         TEXT,                               -- UTC 'YYYY-MM-DD HH:MM:SS'; NULL = not scheduled
    schedule_failures   INTEGER NOT NULL DEFAULT 0,         -- consecutive failed scheduled runs
    schedule_note       TEXT,                               -- why a schedule was switched off
    on_duplicate        TEXT NOT NULL CHECK (on_duplicate IN ('skip', 'fail')) DEFAULT 'skip',
    created_by          TEXT REFERENCES users(id) ON DELETE SET NULL,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS connector_runs (
    id                  TEXT PRIMARY KEY,
    connector_id        TEXT NOT NULL REFERENCES connectors(id) ON DELETE CASCADE,
    status              TEXT NOT NULL,
    started_at          TEXT NOT NULL,
    finished_at         TEXT,
    source_rows         INTEGER NOT NULL DEFAULT 0,
    created             INTEGER NOT NULL DEFAULT 0,
    skipped             INTEGER NOT NULL DEFAULT 0,
    failed              INTEGER NOT NULL DEFAULT 0,
    bill_codes_added    INTEGER NOT NULL DEFAULT 0,
    bill_codes_created  INTEGER NOT NULL DEFAULT 0,
    report              TEXT,
    triggered_by        TEXT REFERENCES users(id) ON DELETE SET NULL,
    trigger_kind        TEXT NOT NULL DEFAULT 'manual'      -- manual | schedule
);
CREATE INDEX IF NOT EXISTS idx_connector_runs_connector_id ON connector_runs(connector_id);

-- ----------------------------------------------------------------------------
-- Licensing module (license_plans / license_prices / license_features).
-- Deliberately self-contained: nothing here references timesheets, projects,
-- or any other Tsheet-specific table (only `users`, for who can edit it, via
-- the require_roles("admin") dependency — not a foreign key). That makes
-- this whole block, plus app/models/licensing.py, app/repositories/
-- licensing_repo.py, app/services/licensing_service.py and
-- app/routers/licensing.py, copy-pasteable into another app's backend
-- as-is. See scripts/migrate_licensing.py for the seed data and for
-- backfilling these tables into a database that predates this module.
-- ----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS license_plans (
    id                  TEXT PRIMARY KEY,
    key                 TEXT NOT NULL UNIQUE,   -- e.g. 'standard', 'premium' — stable, code-facing
    name                TEXT NOT NULL,          -- display name, editable
    sort_order          INTEGER NOT NULL DEFAULT 0,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS license_prices (
    id                  TEXT PRIMARY KEY,
    plan_id             TEXT NOT NULL REFERENCES license_plans(id) ON DELETE CASCADE,
    billing_type        TEXT NOT NULL CHECK (billing_type IN (
                            'individual_monthly', 'individual_yearly',
                            'enterprise_monthly', 'enterprise_yearly'
                        )),
    price               REAL NOT NULL,          -- INR amounts; set only by scripts/set_pricing.py, not the API
    currency            TEXT NOT NULL DEFAULT 'INR',
    min_users           INTEGER,                -- NULL for individual billing types
    payment_url         TEXT,                   -- optional manual fallback link; the Pay button uses Razorpay checkout instead
    updated_at          TEXT NOT NULL,
    UNIQUE (plan_id, billing_type)
);
CREATE INDEX IF NOT EXISTS idx_license_prices_plan_id ON license_prices(plan_id);

CREATE TABLE IF NOT EXISTS license_features (
    id                  TEXT PRIMARY KEY,
    plan_id             TEXT NOT NULL REFERENCES license_plans(id) ON DELETE CASCADE,
    text                TEXT NOT NULL,
    sort_order          INTEGER NOT NULL DEFAULT 0,
    created_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_license_features_plan_id ON license_features(plan_id);

-- Plan-based feature management: a global catalog of application features
-- (app_features), each independently assignable to Standard and/or Premium
-- via app_feature_plan_assignments — enabled/disabled per plan, and marked
-- default vs. optional there. Distinct from license_features above, which
-- is just the plain marketing bullet list a plan's Pricing card shows;
-- these drive real feature gating (see app/models/feature.py and
-- app/services/feature_service.get_effective_features). A feature can be
-- assigned to both plans, one, or neither (catalogued but unused).
CREATE TABLE IF NOT EXISTS app_features (
    id                  TEXT PRIMARY KEY,
    key                 TEXT NOT NULL UNIQUE,   -- stable, code-facing identifier, e.g. 'mobile_app_access'
    name                TEXT NOT NULL,          -- display name shown in the admin panel
    description         TEXT,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_feature_plan_assignments (
    id                  TEXT PRIMARY KEY,
    feature_id          TEXT NOT NULL REFERENCES app_features(id) ON DELETE CASCADE,
    plan_id             TEXT NOT NULL REFERENCES license_plans(id) ON DELETE CASCADE,
    enabled             INTEGER NOT NULL DEFAULT 1,   -- can be turned off without losing the assignment
    is_default          INTEGER NOT NULL DEFAULT 1,   -- "available by default" vs. an optional add-on, for this plan
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL,
    UNIQUE (feature_id, plan_id)
);
CREATE INDEX IF NOT EXISTS idx_app_feature_plan_assignments_feature_id ON app_feature_plan_assignments(feature_id);
CREATE INDEX IF NOT EXISTS idx_app_feature_plan_assignments_plan_id ON app_feature_plan_assignments(plan_id);

-- Per-customer feature overrides: forces one feature on or off for one organization, taking
-- precedence over what the plan says. No row = follow the plan.
CREATE TABLE IF NOT EXISTS org_feature_overrides (
    id                  TEXT PRIMARY KEY,
    organization_id     TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    feature_id          TEXT NOT NULL REFERENCES app_features(id) ON DELETE CASCADE,
    enabled             INTEGER NOT NULL,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL,
    UNIQUE (organization_id, feature_id)
);
CREATE INDEX IF NOT EXISTS idx_org_feature_overrides_org ON org_feature_overrides(organization_id);

-- Razorpay checkout attempts, one row per order created. `status` starts
-- 'created' and only moves to 'paid' once /licensing/checkout/verify
-- confirms the payment signature server-side.
CREATE TABLE IF NOT EXISTS license_orders (
    id                  TEXT PRIMARY KEY,
    user_id             TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    plan_id             TEXT NOT NULL REFERENCES license_plans(id) ON DELETE CASCADE,
    billing_type        TEXT NOT NULL CHECK (billing_type IN (
                            'individual_monthly', 'individual_yearly',
                            'enterprise_monthly', 'enterprise_yearly'
                        )),
    amount              REAL NOT NULL,
    currency            TEXT NOT NULL DEFAULT 'INR',
    razorpay_order_id   TEXT NOT NULL UNIQUE,
    razorpay_payment_id TEXT,
    seats               INTEGER NOT NULL DEFAULT 1,
    -- The organization the license was bought for (NULL = bought before purchases were per organization).
    organization_id     TEXT REFERENCES organizations(id) ON DELETE SET NULL,
    status              TEXT NOT NULL CHECK (status IN ('created', 'paid', 'failed')) DEFAULT 'created',
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_license_orders_user_id ON license_orders(user_id);
CREATE INDEX IF NOT EXISTS idx_license_orders_org ON license_orders(organization_id);

-- Activation codes generated by the separate codegen/ app and registered
-- here so a superuser can map users onto them. `total_seats` and
-- `expires_at` are never typed in by the superuser — they're decoded from
-- the code's signed payload when it's registered (see
-- app/services/activation_code.py and app/services/licensing_service.py's
-- create_activation_code). `expires_at` is an ISO date ("YYYY-MM-DD");
-- the code grants access through the end of that day.
CREATE TABLE IF NOT EXISTS license_activation_codes (
    id                  TEXT PRIMARY KEY,
    code                TEXT NOT NULL UNIQUE,
    plan_id             TEXT NOT NULL REFERENCES license_plans(id) ON DELETE CASCADE,
    total_seats         INTEGER NOT NULL CHECK (total_seats >= 1),
    expires_at          TEXT NOT NULL,
    -- A license belongs to one organization (NULL = registered before licenses were per organization).
    -- Active = is_enabled = 1 AND starts_at <= today <= expires_at. A renewal starts the day after the
    -- organization's current license ends; is_enabled = 0 is a manual "expire" by the superuser.
    organization_id     TEXT REFERENCES organizations(id) ON DELETE SET NULL,
    starts_at           TEXT,
    is_enabled          INTEGER NOT NULL DEFAULT 1,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_license_activation_codes_org ON license_activation_codes(organization_id);
CREATE INDEX IF NOT EXISTS idx_license_activation_codes_plan_id ON license_activation_codes(plan_id);

CREATE TABLE IF NOT EXISTS license_code_assignments (
    id                  TEXT PRIMARY KEY,
    code_id             TEXT NOT NULL REFERENCES license_activation_codes(id) ON DELETE CASCADE,
    user_id             TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    assigned_at         TEXT NOT NULL,
    UNIQUE (code_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_license_code_assignments_code_id ON license_code_assignments(code_id);
CREATE INDEX IF NOT EXISTS idx_license_code_assignments_user_id ON license_code_assignments(user_id);

-- Approval delegation: a manager hands approvals to a person, or to the AI agent, for a period.
CREATE TABLE IF NOT EXISTS approval_delegations (
    id                  TEXT PRIMARY KEY,
    manager_id          TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    mode                TEXT NOT NULL,
    delegate_id         TEXT REFERENCES users(id) ON DELETE CASCADE,
    start_date          TEXT NOT NULL,
    end_date            TEXT NOT NULL,
    ai_rules            TEXT,
    revoked_at          TEXT,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_approval_delegations_manager_id ON approval_delegations(manager_id);
CREATE INDEX IF NOT EXISTS idx_approval_delegations_delegate_id ON approval_delegations(delegate_id);

-- Leave calendar: one row per leave an employee marks (or imports). days = working days (0.5 for a half day).
CREATE TABLE IF NOT EXISTS leaves (
    id                  TEXT PRIMARY KEY,
    user_id             TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    organization_id     TEXT REFERENCES organizations(id) ON DELETE SET NULL,
    leave_type          TEXT NOT NULL CHECK (leave_type IN ('annual', 'sick', 'casual', 'comp', 'unpaid')),
    from_date           TEXT NOT NULL,
    to_date             TEXT NOT NULL CHECK (to_date >= from_date),
    day_part            TEXT NOT NULL DEFAULT 'full' CHECK (day_part IN ('full', 'first', 'second')),
    days                REAL NOT NULL,
    reason              TEXT,
    source              TEXT NOT NULL DEFAULT 'manual',
    status              TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    reviewed_by         TEXT REFERENCES users(id) ON DELETE SET NULL,
    reviewed_at         TEXT,
    review_note         TEXT,
    created_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_leaves_user_dates ON leaves(user_id, from_date, to_date);
CREATE INDEX IF NOT EXISTS idx_leaves_org_dates ON leaves(organization_id, from_date);

-- Organization settings (superuser-managed): the country whose national holidays the org's Leave Calendars show,
-- and the org's default currency. `holidays` are per organization (seeded from a built-in calendar, then editable).
CREATE TABLE IF NOT EXISTS organization_settings (
    organization_id     TEXT PRIMARY KEY REFERENCES organizations(id) ON DELETE CASCADE,
    country_code        TEXT,
    currency            TEXT,
    -- Minutes of inactivity after which the organization's people are signed out (NULL = never).
    idle_timeout_minutes INTEGER,
    updated_at          TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS holidays (
    id                  TEXT PRIMARY KEY,
    organization_id     TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    holiday_date        TEXT NOT NULL,
    name                TEXT NOT NULL,
    created_at          TEXT NOT NULL,
    UNIQUE (organization_id, holiday_date)
);
CREATE INDEX IF NOT EXISTS idx_holidays_org_date ON holidays(organization_id, holiday_date);

-- Document knowledge base (Documents menu). One row per uploaded file; the text chunks and their vectors live in Milvus.
CREATE TABLE IF NOT EXISTS rag_documents (
    id                  TEXT PRIMARY KEY,
    organization_id     TEXT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    filename            TEXT NOT NULL,
    file_type           TEXT NOT NULL,
    size_bytes          INTEGER NOT NULL,
    sha256              TEXT NOT NULL,
    storage_path        TEXT NOT NULL,
    status              TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','processing','ready','failed')),
    access_level        TEXT NOT NULL DEFAULT 'managers' CHECK (access_level IN ('managers','admins','superuser')),
    error               TEXT,
    chunk_count         INTEGER NOT NULL DEFAULT 0,
    page_count          INTEGER NOT NULL DEFAULT 0,
    embed_key           TEXT,
    uploaded_by         TEXT REFERENCES users(id) ON DELETE SET NULL,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL,
    UNIQUE (organization_id, sha256)
);
CREATE INDEX IF NOT EXISTS idx_rag_documents_org ON rag_documents(organization_id, created_at);
CREATE INDEX IF NOT EXISTS idx_rag_documents_status ON rag_documents(status, updated_at);
