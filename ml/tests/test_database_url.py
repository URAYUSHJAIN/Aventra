"""database_url(): explicit URL first, then separate parts (any password), then SQLite. No database server is contacted."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url

from ml import config
from ml.data import db, migrate

PASSWORDS = ("p@ss", "a/b:c", "x%40y", "100%", "%(name)s", "a#?&=b", "sp ace+plus", "q'\"$\\[]{}", " padded ")


def env(**values):
    cleared = {k: "" for k in ("AVENTRA_DATABASE_URL", "AVENTRA_DB_HOST", "AVENTRA_DB_PORT", "AVENTRA_DB_USER", "AVENTRA_DB_PASSWORD", "AVENTRA_DB_NAME")}
    return patch.dict(os.environ, {**cleared, **values})


class DatabaseUrlTests(unittest.TestCase):
    def test_difficult_passwords_survive_the_url(self):
        for password in PASSWORDS:
            with self.subTest(password=password), env(AVENTRA_DB_HOST="postgres", AVENTRA_DB_USER="us@r", AVENTRA_DB_PASSWORD=password, AVENTRA_DB_NAME="av"):
                url = make_url(db.database_url())
                self.assertEqual((url.drivername, url.username, url.password, url.host, url.port, url.database),
                                 ("postgresql+psycopg", "us@r", password, "postgres", 5432, "av"))

    def test_explicit_url_wins_and_is_unchanged(self):
        explicit = "postgresql+psycopg://u:p%40ss@db.example:6000/x"
        with env(AVENTRA_DATABASE_URL=explicit, AVENTRA_DB_HOST="postgres", AVENTRA_DB_PASSWORD="other"):
            self.assertEqual(db.database_url(), explicit)

    def test_defaults_and_sqlite_fallback(self):
        with env(AVENTRA_DB_HOST="h", AVENTRA_DB_PORT="6543"):
            url = make_url(db.database_url())
            self.assertEqual((url.username, url.password, url.port, url.database), ("aventra", None, 6543, "aventra"))
        with tempfile.TemporaryDirectory() as tmp, env(), patch.object(config, "DB_PATH", Path(tmp) / "x.sqlite3"):
            self.assertTrue(db.database_url().startswith("sqlite:///"))

    def test_percent_in_the_url_survives_alembic(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "a%40%(b)s 100%"
            folder.mkdir()
            url = f"sqlite:///{(folder / 'm.sqlite3').as_posix()}"
            with env(AVENTRA_DATABASE_URL=url):
                try:
                    self.assertEqual(migrate.alembic_config().attributes["url"], url)
                    migrate.upgrade()
                    engine = create_engine(url)
                    self.assertIn("alembic_version", inspect(engine).get_table_names())
                    engine.dispose()
                finally:
                    db.dispose_engines()


if __name__ == "__main__":
    unittest.main()
