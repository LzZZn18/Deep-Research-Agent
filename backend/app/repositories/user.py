import psycopg
from psycopg.rows import dict_row


class UserRepository:
    def __init__(self, dsn: str):
        self.dsn = dsn

    def _one(self, sql, *params):
        with psycopg.connect(self.dsn, row_factory=dict_row) as conn:
            return conn.execute(sql, params).fetchone()

    def create(self, username: str, email: str, password_hash: str) -> dict:
        return self._one(
            "INSERT INTO users (username, email, password_hash, last_login_at) "
            "VALUES (%s, %s, %s, now()) RETURNING *", username, email, password_hash,
        )

    def find_login(self, identifier: str) -> dict | None:
        return self._one(
            "SELECT * FROM users WHERE lower(username) = lower(%s) OR lower(email) = lower(%s)",
            identifier, identifier,
        )

    def record_login(self, user_id: int, version: int) -> dict | None:
        return self._one(
            "UPDATE users SET last_login_at = now() WHERE id = %s AND auth_version = %s "
            "AND is_active RETURNING *", user_id, version,
        )

    def active(self, user_id: int, version: int) -> dict | None:
        return self._one(
            "SELECT * FROM users WHERE id = %s AND auth_version = %s AND is_active",
            user_id, version,
        )

    def update(self, user_id: int, version: int, username: str, email: str) -> dict | None:
        return self._one(
            "UPDATE users SET username = %s, email = %s, updated_at = now() "
            "WHERE id = %s AND auth_version = %s AND is_active RETURNING *",
            username, email, user_id, version,
        )

    def change_password(self, user_id: int, version: int, password_hash: str) -> bool:
        return self._one(
            "UPDATE users SET password_hash = %s, auth_version = auth_version + 1, updated_at = now() "
            "WHERE id = %s AND auth_version = %s AND is_active RETURNING id",
            password_hash, user_id, version,
        ) is not None
