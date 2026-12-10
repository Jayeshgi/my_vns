"""Exercise the forward migrations against isolated legacy tables, then roll back."""

import asyncio
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.core.config import settings
from app.db.session import engine


async def run():
    if settings.app_env == "production":
        raise RuntimeError("Use a local or test database for migration QA.")
    namespace = "migration_test_" + uuid4().hex
    async with engine.connect() as conn:
        driver = (await conn.get_raw_connection()).driver_connection
        transaction = driver.transaction()
        await transaction.start()
        try:
            await driver.execute(f"""
                CREATE SCHEMA {namespace};
                SET LOCAL search_path TO {namespace};
                CREATE TYPE brand_name_enum AS ENUM ('HONDA');
                CREATE TYPE model_name_enum AS ENUM ('CITY');
                CREATE TABLE vehicles (brand_name brand_name_enum, model_name model_name_enum);
                CREATE TABLE payments (payment_id uuid);
                CREATE TABLE subscriptions (subscription_id uuid);
                CREATE TABLE users (email text, phone text NOT NULL);
                INSERT INTO users VALUES ('legacy@example.com', '+919000000001');
                INSERT INTO vehicles VALUES ('HONDA','CITY');
            """)
            for script in sorted((ROOT / "scripts").glob("v05122026_*.sql")):
                await driver.execute(
                    script.read_text().replace("public.", namespace + ".")
                )
            assert await driver.fetchval("SELECT email_verified FROM users") is False
            await driver.execute(
                (ROOT / "scripts/v06122026_001_password_login.sql")
                .read_text()
                .replace("public.", namespace + ".")
            )
            assert await driver.fetchval("SELECT password_hash FROM users") is None
            await driver.execute(
                (ROOT / "scripts/v06122026_002_password_changes.sql")
                .read_text()
                .replace("public.", namespace + ".")
            )
            assert await driver.fetchval("SELECT session_version FROM users") == 0
            await driver.execute("INSERT INTO users(email) VALUES ('new@example.com')")
            original = await driver.fetchrow(
                "SELECT brand_name, model_name, catalog_source, share_contact FROM vehicles"
            )
            assert tuple(original) == ("HONDA", "CITY", "legacy", False)
            await driver.execute(
                "INSERT INTO vehicles(brand_name, model_name) VALUES ('OTHER','VINTAGE')"
            )
            assert (
                await driver.fetchval(
                    "SELECT catalog_source FROM vehicles WHERE brand_name='OTHER'"
                )
                == "custom"
            )
            await driver.execute(
                "INSERT INTO subscriptions(agreed_price) VALUES (12.34)"
            )
            fresh = namespace + "_fresh"
            await driver.execute(f"CREATE SCHEMA {fresh}")
            schema = (
                (ROOT / "createTable.sql")
                .read_text()
                .replace("public.", fresh + ".")
                .replace("'public'", "'" + fresh + "'")
            )
            await driver.execute(schema)
            assert await driver.fetchval(f"SELECT count(*) FROM {fresh}.plans") == 0
        finally:
            await transaction.rollback()
        assert await driver.fetchval("SELECT to_regnamespace($1)", namespace) is None
    await engine.dispose()
    print(
        "Passed forward migrations and rollback with an existing enum-backed registration."
    )


if __name__ == "__main__":
    asyncio.run(run())
