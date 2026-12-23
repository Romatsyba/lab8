"""Спільні налаштування pytest для тестів кав'ярні."""
import os
import tempfile

# Окрема база для тестів, щоб не змінювати робочу shop.db.
os.environ.setdefault("SHOP_DB", os.path.join(tempfile.gettempdir(), "coffee_shop_pytest_bootstrap.db"))

import pytest
from app import app
import db


@pytest.fixture
def client(tmp_path):
    """Тестовий клієнт Flask з чистою тимчасовою базою."""
    database = tmp_path / "test_shop.db"
    app.config.update(TESTING=True, DATABASE=str(database), API_KEY="test-api-key")
    with app.app_context():
        db.init_db()
    with app.test_client() as test_client:
        yield test_client


@pytest.fixture
def api_headers():
    return {"X-API-Key": "test-api-key"}
