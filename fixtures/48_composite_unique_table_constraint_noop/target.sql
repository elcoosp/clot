CREATE TABLE memberships (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, org_id INTEGER NOT NULL, UNIQUE (user_id, org_id))
