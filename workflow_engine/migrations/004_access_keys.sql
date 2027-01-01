-- Who may use the API. Only a fingerprint of each key is kept, never the key itself
CREATE TABLE access_keys (
  name TEXT PRIMARY KEY, fingerprint TEXT NOT NULL UNIQUE, role TEXT NOT NULL CHECK (role IN ('viewer', 'worker', 'operator')),
  created_at REAL NOT NULL);
