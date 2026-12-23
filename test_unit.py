"""Unit-тести допоміжних функцій і перевірки даних."""
import pytest

import api
from app import app


def test_is_int_accepts_integer():
    assert api.is_int(5) is True


def test_is_int_rejects_boolean():
    assert api.is_int(True) is False


def test_is_num_accepts_float():
    assert api.is_num(12.5) is True


def test_is_num_rejects_boolean():
    assert api.is_num(False) is False


def test_validate_product_returns_clean_data(client):
    with app.app_context():
        result = api.validate_product({
            "name": "  Капучино  ", "description": "  Кава  ",
            "price": 75, "stock": 10, "category_id": 1
        })
    assert result == {
        "name": "Капучино", "description": "Кава",
        "price": 75.0, "stock": 10, "category_id": 1
    }


def test_validate_product_rejects_negative_price(client):
    with app.app_context():
        with pytest.raises(api.ApiError) as error:
            api.validate_product({"name": "Чай", "price": -1, "stock": 2})
    assert error.value.status == 422
    assert "price" in error.value.details


def test_validate_product_partial_keeps_only_sent_fields(client):
    with app.app_context():
        result = api.validate_product({"price": 82.5}, partial=True)
    assert result == {"price": 82.5}
