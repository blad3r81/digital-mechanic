CREATE TABLE chats (id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL, vehicle_id TEXT NOT NULL, session_id TEXT NOT NULL, created REAL NOT NULL, expires REAL NOT NULL, state TEXT NOT NULL, busy_until REAL NOT NULL DEFAULT 0);
--> statement-breakpoint
CREATE INDEX chats_owner ON chats(owner,expires);
--> statement-breakpoint
CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE, role TEXT NOT NULL, content TEXT NOT NULL, created REAL NOT NULL);
--> statement-breakpoint
CREATE TABLE drafts (id TEXT PRIMARY KEY, chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE, payload TEXT NOT NULL, status TEXT NOT NULL, ticket_id TEXT, created REAL NOT NULL);
--> statement-breakpoint
CREATE TABLE spend (id TEXT PRIMARY KEY, micro_rub INTEGER NOT NULL, status TEXT NOT NULL, created REAL NOT NULL, owner TEXT NOT NULL);
--> statement-breakpoint
CREATE TABLE mock_tickets (id INTEGER PRIMARY KEY AUTOINCREMENT, payload TEXT NOT NULL, created REAL NOT NULL);
--> statement-breakpoint
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
