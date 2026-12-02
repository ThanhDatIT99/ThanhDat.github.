import base64
import csv
import json
import os
import sqlite3
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from cryptography.exceptions import InvalidTag

from core.vault import Vault
from core.proxy import proxy_endpoint

SENSITIVE = ("password", "recovery_email", "totp_secret", "note", "proxy")
FIELDS = ("email", "account_group", *SENSITIVE)
PRESETS = (
    ("Gmail", "https://mail.google.com/"),
    ("Google Drive", "https://drive.google.com/"),
    ("YouTube", "https://www.youtube.com/"),
)


def data_root():
    if os.name == "nt":
        return Path(os.getenv("LOCALAPPDATA", Path.home())) / "MultiAccountQuickLogin"
    return Path(os.getenv("XDG_DATA_HOME", Path.home() / ".local/share")) / "multi-account-quick-login"


def validate_url(url):
    try:
        parts = urlsplit(url)
        if (parts.scheme in {"https", "http"} and parts.hostname and
                parts.username is None and parts.password is None and
                not any(ch.isspace() or ord(ch) < 32 or ch == chr(92) for ch in url)):
            _ = parts.port
            return
    except ValueError:
        pass
    raise ValueError("Hãy nhập URL hợp lệ, ví dụ https://example.com.")


class Database:
    def __init__(self, directory):
        self.directory = directory.resolve()
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.conn = sqlite3.connect(self.directory / "accounts.sqlite3", timeout=5)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS sites (
                id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE NOT NULL,
                url TEXT NOT NULL, indicator TEXT NOT NULL DEFAULT '', login_script TEXT);
            CREATE TABLE IF NOT EXISTS accounts (
                id TEXT PRIMARY KEY, email TEXT COLLATE NOCASE UNIQUE NOT NULL,
                account_group TEXT NOT NULL, password BLOB NOT NULL, recovery_email BLOB NOT NULL,
                totp_secret BLOB NOT NULL, note BLOB NOT NULL, proxy BLOB NOT NULL,
                profile_dir TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Đã đóng');
            CREATE TABLE IF NOT EXISTS window_geometry (
                account_id TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
                x INTEGER NOT NULL, y INTEGER NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS assignments (
                account_id TEXT REFERENCES accounts(id) ON DELETE CASCADE,
                site_id INTEGER REFERENCES sites(id) ON DELETE CASCADE,
                is_primary INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(account_id, site_id));
            CREATE UNIQUE INDEX IF NOT EXISTS one_primary ON assignments(account_id) WHERE is_primary = 1;
            CREATE TABLE IF NOT EXISTS presets (id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL);
            CREATE TABLE IF NOT EXISTS preset_items (
                preset_id INTEGER REFERENCES presets(id) ON DELETE CASCADE,
                account_id TEXT REFERENCES accounts(id) ON DELETE CASCADE,
                site_id INTEGER REFERENCES sites(id) ON DELETE CASCADE,
                PRIMARY KEY(preset_id, account_id));
        """)
        columns = {row["name"] for row in self.conn.execute("PRAGMA table_info(accounts)")}
        if "login_ready" not in columns:
            with self.conn:
                self.conn.execute("ALTER TABLE accounts ADD COLUMN login_ready INTEGER NOT NULL DEFAULT 0")
        self.vault = None

    def meta(self, key):
        row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def unlock(self, password):
        if not self.meta("salt"):
            if len(password) < 8:
                raise ValueError("Mật khẩu chính phải có ít nhất 8 ký tự.")
            salt = os.urandom(16)
            vault = Vault(password, salt)
            with self.conn:
                self.conn.executemany("INSERT INTO meta VALUES (?,?)", [
                    ("salt", salt), ("check", vault.encrypt("quick-login", "master-check")),
                ])
                self.conn.executemany("INSERT INTO sites (name,url) VALUES (?,?)", PRESETS)
        else:
            vault = Vault(password, self.meta("salt"))
            try:
                if vault.decrypt(self.meta("check"), "master-check") != "quick-login":
                    raise InvalidTag
            except InvalidTag:
                raise ValueError("Mật khẩu chính không đúng.") from None
        self.vault = vault
        with self.conn:
            self.conn.execute("UPDATE accounts SET status='Đã đóng'")

    def accounts(self):
        return list(self.conn.execute("""
            SELECT a.id, a.email, a.account_group, a.profile_dir, a.status, a.login_ready, t.site_id
            FROM accounts a LEFT JOIN assignments t ON t.account_id=a.id AND t.is_primary=1
            ORDER BY a.email
        """))

    def save_account(self, fields, account_id=None, preserve_empty=False):
        email = fields["email"].strip()
        if "@" not in email or any(ch.isspace() for ch in email):
            raise ValueError("Địa chỉ email không hợp lệ.")
        row = self.conn.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()
        account_id = row["id"] if row else uuid4().hex
        proxy_endpoint(fields.get("proxy", ""))
        encrypted = []
        for field in SENSITIVE:
            value = fields.get(field, "")
            encrypted.append(row[field] if row and preserve_empty and not value else
                             self.vault.encrypt(value, account_id + ":" + field))
        self.conn.execute("""
            INSERT INTO accounts (id,email,account_group,password,recovery_email,totp_secret,note,proxy,profile_dir)
            VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
            email=excluded.email, account_group=excluded.account_group, password=excluded.password,
            recovery_email=excluded.recovery_email, totp_secret=excluded.totp_secret,
            note=excluded.note, proxy=excluded.proxy
        """, (account_id, email, fields.get("account_group", "").strip(), *encrypted, account_id))
        if row is None:
            self.conn.execute(
                """INSERT INTO assignments SELECT ?, id, 1 FROM sites
                ORDER BY (url='https://mail.google.com/') DESC, id LIMIT 1""", (account_id,))
        return account_id

    def import_accounts(self, filename):
        with open(filename, encoding="utf-8-sig", newline="") as file:
            first = file.readline()
            file.seek(0)
            delimiter = "|" if Path(filename).suffix.lower() == ".txt" or first.rstrip("\r\n") == "email|pass|recovery|2fa_secret" else ","
            reader = csv.reader(file, delimiter=delimiter, strict=True)
            added = skipped = 0
            with self.conn:
                for line, values in enumerate(reader, 1):
                    if not values or not any(values):
                        continue
                    if line == 1 and values[0].strip().casefold() == "email":
                        continue
                    if not 2 <= len(values) <= 4:
                        raise ValueError(f"Dòng {line}: cần từ 2 đến 4 cột.")
                    values += [""] * (4 - len(values))
                    fields = dict(zip(("email", "password", "recovery_email", "totp_secret"), values))
                    try:
                        self.save_account(fields)
                        added += 1
                    except sqlite3.IntegrityError:
                        skipped += 1
                    except ValueError:
                        raise ValueError(f"Dòng {line}: địa chỉ email không hợp lệ.") from None
            return added, skipped

    def backup_accounts(self, filename):
        encode = lambda value: base64.b64encode(value).decode("ascii")
        rows = []
        for row in self.conn.execute("SELECT * FROM accounts ORDER BY email"):
            rows.append({"id": row["id"], "email": row["email"], "account_group": row["account_group"],
                         **{key: encode(row[key]) for key in SENSITIVE}})
        backup = {"format": "quick-login-accounts-v1", "salt": encode(self.meta("salt")),
                  "check": encode(self.meta("check")), "accounts": rows}
        Path(filename).write_text(json.dumps(backup, ensure_ascii=False), encoding="utf-8")

    def restore_accounts(self, filename, password):
        def decode(value):
            return base64.b64decode(value, validate=True)

        try:
            backup = json.loads(Path(filename).read_text(encoding="utf-8"))
            if backup["format"] != "quick-login-accounts-v1":
                raise ValueError
            salt = decode(backup["salt"])
            if len(salt) != 16:
                raise ValueError
            vault = Vault(password, salt)
            if vault.decrypt(decode(backup["check"]), "master-check") != "quick-login":
                raise InvalidTag
            added = skipped = 0
            with self.conn:
                for row in backup["accounts"]:
                    fields = {key: row[key] for key in ("email", "account_group")}
                    for key in SENSITIVE:
                        fields[key] = vault.decrypt(decode(row[key]), row["id"] + ":" + key)
                    try:
                        self.save_account(fields)
                        added += 1
                    except sqlite3.IntegrityError:
                        skipped += 1
            return added, skipped
        except InvalidTag:
            raise ValueError("Mật khẩu sao lưu không đúng hoặc dữ liệu đã thay đổi.") from None
        except (KeyError, TypeError, AttributeError, UnicodeError, ValueError):
            raise ValueError("Tệp sao lưu không hợp lệ.") from None

    def secret(self, account, field):
        if field not in SENSITIVE:
            raise ValueError("Trường bảo mật không hợp lệ.")
        row = self.conn.execute("SELECT * FROM accounts WHERE id=?", (account,)).fetchone()
        if row is None:
            return ""
        try:
            return self.vault.decrypt(row[field], account + ":" + field)
        except (InvalidTag, ValueError):
            raise ValueError("Không đọc được trường bảo mật của tài khoản.") from None

    def set_login_ready(self, account, ready):
        with self.conn:
            self.conn.execute("UPDATE accounts SET login_ready=? WHERE id=?", (int(ready), account))

    def export_accounts(self, filename):
        delimiter = "|" if Path(filename).suffix.lower() == ".txt" else ","
        with open(filename, "w", encoding="utf-8-sig", newline="") as file:
            writer = csv.writer(file, delimiter=delimiter)
            writer.writerow(("email", "pass", "recovery", "2fa_secret"))
            for row in self.accounts():
                writer.writerow((row["email"], *(self.secret(row["id"], key)
                                 for key in ("password", "recovery_email", "totp_secret"))))

    def sites(self):
        return list(self.conn.execute("SELECT * FROM sites ORDER BY name COLLATE NOCASE"))

    def save_site(self, site_id, name, url, indicator=""):
        if not name:
            raise ValueError("Hãy nhập tên website.")
        validate_url(url)
        with self.conn:
            if site_id is None:
                self.conn.execute("INSERT INTO sites(name,url,indicator) VALUES (?,?,?)", (name, url, indicator))
            else:
                self.conn.execute("UPDATE sites SET name=?, url=?, indicator=? WHERE id=?", (name, url, indicator, site_id))

    def assign(self, pairs):
        with self.conn:
            for account, site in pairs:
                self.conn.execute("UPDATE assignments SET is_primary=0 WHERE account_id=?", (account,))
                if site is not None:
                    self.conn.execute("""
                        INSERT INTO assignments VALUES (?,?,1)
                        ON CONFLICT(account_id,site_id) DO UPDATE SET is_primary=1
                    """, (account, site))

    def save_preset(self, name, pairs):
        with self.conn:
            self.conn.execute("INSERT INTO presets(name) VALUES (?) ON CONFLICT(name) DO NOTHING", (name,))
            key = self.conn.execute("SELECT id FROM presets WHERE name=?", (name,)).fetchone()[0]
            self.conn.execute("DELETE FROM preset_items WHERE preset_id=?", (key,))
            self.conn.executemany("INSERT INTO preset_items VALUES (?,?,?)", [(key, a, s) for a, s in pairs])

    def presets(self):
        return list(self.conn.execute("SELECT * FROM presets ORDER BY name"))

    def preset_items(self, key):
        return [(row[0], row[1]) for row in self.conn.execute(
            "SELECT account_id, site_id FROM preset_items WHERE preset_id=?", (key,))]

    def settings(self):
        settings = json.loads(self.meta("launch_settings") or "[4, 0, 1]")
        return (settings + [12, 1][max(0, len(settings) - 3):])[:5]

    def save_settings(self, settings):
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO meta VALUES ('launch_settings',?)", (json.dumps(settings),))

    def chrome_executable(self):
        return self.meta("chrome_executable") or ""

    def save_chrome_executable(self, path):
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO meta VALUES ('chrome_executable',?)", (path,))

    def window_geometry(self, account):
        row = self.conn.execute(
            "SELECT x,y,width,height FROM window_geometry WHERE account_id=?", (account,)).fetchone()
        return tuple(row) if row else None

    def save_window_geometry(self, account, bounds):
        with self.conn:
            self.conn.execute("""
                INSERT INTO window_geometry VALUES (?,?,?,?,?)
                ON CONFLICT(account_id) DO UPDATE SET
                    x=excluded.x,y=excluded.y,width=excluded.width,height=excluded.height
            """, (account, *bounds))
