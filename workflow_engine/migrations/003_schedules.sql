-- Workflows that start by themselves
CREATE TABLE schedules (
  name TEXT PRIMARY KEY, workflow TEXT NOT NULL, cron TEXT NOT NULL, input TEXT NOT NULL,
  next_at REAL NOT NULL, last_run TEXT, created_at REAL NOT NULL);
CREATE INDEX schedules_due ON schedules (next_at);
