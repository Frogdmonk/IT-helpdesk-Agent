CREATE TABLE employees (
    id           TEXT PRIMARY KEY CHECK (id ~ '^E[0-9]{3}$'),
    name         TEXT NOT NULL,
    role         TEXT NOT NULL CHECK (role IN ('employee', 'manager', 'hr')),
    title        TEXT NOT NULL,
    department   TEXT NOT NULL,
    location     TEXT NOT NULL,
    manager_id   TEXT REFERENCES employees (id),
    email        TEXT NOT NULL,
    phone        TEXT NOT NULL,
    bank_account TEXT NOT NULL,
    national_id  TEXT NOT NULL
);

CREATE TABLE leave_balances (
    employee_id   TEXT NOT NULL REFERENCES employees (id),
    leave_type    TEXT NOT NULL CHECK (leave_type IN ('annual', 'sick', 'casual')),
    entitled_days NUMERIC(4, 1) NOT NULL CHECK (entitled_days >= 0),
    used_days     NUMERIC(4, 1) NOT NULL CHECK (used_days >= 0),
    PRIMARY KEY (employee_id, leave_type),
    CHECK (used_days <= entitled_days)
);

CREATE TABLE assets (
    tag         TEXT PRIMARY KEY,
    employee_id TEXT NOT NULL REFERENCES employees (id),
    asset_type  TEXT NOT NULL,
    model       TEXT NOT NULL,
    assigned_on DATE NOT NULL
);
CREATE INDEX assets_employee_idx ON assets (employee_id);

CREATE TABLE tickets (
    id           BIGINT GENERATED ALWAYS AS IDENTITY (START WITH 1001) PRIMARY KEY,
    request_id   UUID NOT NULL UNIQUE,
    requester_id TEXT NOT NULL REFERENCES employees (id),
    category     TEXT NOT NULL CHECK (category IN ('HR', 'IT')),
    summary      TEXT NOT NULL CHECK (length(summary) BETWEEN 5 AND 500),
    priority     TEXT NOT NULL CHECK (priority IN ('low', 'medium', 'high')),
    status       TEXT NOT NULL DEFAULT 'open',
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
