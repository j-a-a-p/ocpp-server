-- One row per device that is signed in. The auth cookie is a JWT whose jti is token_id, so a
-- phone and a laptop each have their own session and either one can be signed out on its own.
-- Deleting the resident deletes the sessions.
CREATE TABLE auth_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    resident_id INTEGER NOT NULL,
    token_id TEXT NOT NULL,
    device_name TEXT NOT NULL,
    created DATETIME NOT NULL,
    last_used_at DATETIME NOT NULL,
    expires_at DATETIME NOT NULL,
    FOREIGN KEY (resident_id) REFERENCES residents (id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX idx_auth_sessions_token_id ON auth_sessions (token_id);
CREATE INDEX idx_auth_sessions_resident_id ON auth_sessions (resident_id);
