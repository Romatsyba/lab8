"""Автоматична перевірка REST API: python api_test.py
Працює з тимчасовою базою, основну shop.db не чіпає."""
import json
import os
import tempfile

os.environ["SHOP_DB"] = os.path.join(tempfile.mkdtemp(), "api_test.db")

from app import app  # noqa: E402

KEY = {"X-API-Key": "dev-api-key"}
c = app.test_client()
passed = 0


def check(cond, msg):
    global passed
    print(("OK   " if cond else "FAIL ") + msg)
    assert cond, msg
    passed += 1


def call(method, url, data=None, headers=None):
    r = getattr(c, method)(url, json=data, headers=headers or {})
    return r, (r.get_json(silent=True) if r.data else None)


# --- Загальне ------------------------------------------------------------
r, j = call("get", "/api")
check(r.status_code == 200 and "v1" in j["versions"], "GET /api: індекс з версіями")
r, j = call("get", "/api/nope")
check(r.status_code == 404 and j["error"]["status"] == 404, "невідомий шлях API -> JSON 404")
r, j = call("delete", "/api/v1/categories")
check(r.status_code == 405 and "error" in j, "неправильний метод -> JSON 405")

# --- v1: товари ----------------------------------------------------------
r, j = call("get", "/api/v1/products")
check(r.status_code == 200 and isinstance(j, list) and len(j) == 7, "v1 GET /products: масив із 7 товарів")
r, j = call("get", "/api/v1/products?q=КАПУЧ")
check([p["name"] for p in j] == ["Капучино"], "v1 пошук q (кирилиця, будь-який регістр)")
r, j = call("get", "/api/v1/products?category_id=2&sort=-price")
check(len(j) == 2 and j[0]["price"] >= j[1]["price"], "v1 фільтр за категорією + сортування")
r, j = call("get", "/api/v1/products?min_price=70&max_price=80")
check({p["name"] for p in j} == {"Капучино", "Лате"}, "v1 фільтр за ціною")
r, j = call("get", "/api/v1/products?sort=xxx")
check(r.status_code == 400, "v1 невідоме сортування -> 400")
r, j = call("get", "/api/v1/products?min_price=abc")
check(r.status_code == 400, "v1 некоректний min_price -> 400")
r, j = call("get", "/api/v1/products/1")
check(r.status_code == 200 and j["name"] == "Еспресо" and j["category"] == "Кава", "v1 GET /products/1")
r, j = call("get", "/api/v1/products/9999")
check(r.status_code == 404 and j["error"]["status"] == 404, "v1 неіснуючий товар -> 404")

new = {"name": "Мокачино", "description": "Кава з шоколадом", "price": 85.5, "stock": 40, "category_id": 1}
r, j = call("post", "/api/v1/products", new)
check(r.status_code == 401, "POST без ключа -> 401")
r, j = call("post", "/api/v1/products", new, {"X-API-Key": "wrong"})
check(r.status_code == 403, "POST з хибним ключем -> 403")
r, j = call("post", "/api/v1/products", {"name": "", "price": -5, "stock": 1.5, "category_id": 99}, KEY)
check(r.status_code == 422 and set(j["error"]["details"]) == {"name", "price", "stock", "category_id"},
      "POST: валідація повертає 422 з details по полях")
r = c.post("/api/v1/products", data="not json", headers={**KEY, "Content-Type": "application/json"})
check(r.status_code == 400, "POST зі зламаним JSON -> 400")
r, j = call("post", "/api/v1/products", new, KEY)
pid = j["id"]
check(r.status_code == 201 and r.headers["Location"].endswith(f"/products/{pid}"), "POST /products -> 201 + Location")
r, j = call("put", f"/api/v1/products/{pid}", {**new, "price": 90, "name": "Мокачино XL"}, KEY)
check(r.status_code == 200 and j["price"] == 90 and j["name"] == "Мокачино XL", "PUT /products/{id}")
r, j = call("put", "/api/v1/products/9999", new, KEY)
check(r.status_code == 404, "PUT неіснуючого -> 404")
r, j = call("patch", f"/api/v1/products/{pid}", {"price": 1}, KEY)
check(r.status_code == 405, "PATCH у v1 не існує -> 405")
r, j = call("delete", f"/api/v1/products/{pid}", None, KEY)
check(r.status_code == 204 and not r.data, "DELETE /products/{id} -> 204")
r, j = call("get", f"/api/v1/products/{pid}")
check(r.status_code == 404, "після DELETE товар -> 404")

# --- категорії -----------------------------------------------------------
r, j = call("get", "/api/v1/categories")
check(r.status_code == 200 and {x["name"] for x in j} == {"Кава", "Чай", "Десерти"}, "v1 GET /categories")

# --- замовлення ----------------------------------------------------------
order = {"customer": {"name": "Іван", "email": "Ivan@Example.com", "phone": "+380501112233", "address": "Київ"},
         "items": [{"product_id": 2, "quantity": 2}, {"product_id": 2, "quantity": 1}], "promo_code": "welcome10"}
r, j = call("post", "/api/v1/orders", order)
oid = j["id"]
check(r.status_code == 201 and j["total"] == 202.5 and j["discount"] == 22.5 and len(j["items"]) == 1
      and j["items"][0]["quantity"] == 3, "POST /orders: 3x75, промокод -10% = 202.5, позиції об'єднано")
r, j = call("get", "/api/v1/products/2")
check(j["stock"] == 97, "після замовлення склад зменшився")
r, j = call("post", "/api/v1/orders", {**order, "items": [{"product_id": 2, "quantity": 5000}]})
check(r.status_code == 409 and j["error"]["details"]["available"] == 97, "не вистачає товару -> 409")
r, j = call("post", "/api/v1/orders", {**order, "items": [{"product_id": 999, "quantity": 1}]})
check(r.status_code == 404, "замовлення неіснуючого товару -> 404")
r, j = call("post", "/api/v1/orders", {"customer": {}, "items": []})
check(r.status_code == 422 and "customer.name" in j["error"]["details"] and "items" in j["error"]["details"],
      "POST /orders: валідація -> 422")
r, j = call("post", "/api/v1/orders", {**order, "promo_code": "NOPE"})
check(r.status_code == 422, "невідомий промокод -> 422")
r, j = call("get", "/api/v1/products/2")
check(j["stock"] == 97, "невдалі замовлення склад не змінюють (rollback)")
r, j = call("get", "/api/v1/orders")
check(r.status_code == 401, "GET /orders без ключа -> 401")
r, j = call("get", "/api/v1/orders", None, KEY)
check(r.status_code == 200 and len(j) == 1 and j[0]["customer"]["email"] == "ivan@example.com", "GET /orders з ключем")
r, j = call("get", "/api/v1/orders?status=bad", None, KEY)
check(r.status_code == 400, "GET /orders?status=bad -> 400")
r, j = call("get", f"/api/v1/orders/{oid}", None, KEY)
check(r.status_code == 200 and j["status"] == "new", "GET /orders/{id}")
r, j = call("patch", f"/api/v1/orders/{oid}/status", {"status": "bad"}, KEY)
check(r.status_code == 422, "PATCH статус: невідомий -> 422")
r, j = call("patch", f"/api/v1/orders/{oid}/status", {"status": "shipped"}, KEY)
check(r.status_code == 200 and j["status"] == "shipped", "PATCH /orders/{id}/status")
r, j = call("patch", f"/api/v1/orders/{oid}/status", {"status": "cancelled"}, KEY)
r2, j2 = call("get", "/api/v1/products/2")
check(j["status"] == "cancelled" and j2["stock"] == 100, "скасування повертає товар на склад")
r, j = call("delete", "/api/v1/products/2", None, KEY)
check(r.status_code == 409, "DELETE товару з замовлення -> 409")

# --- відгуки -------------------------------------------------------------
r, j = call("post", "/api/v1/feedback", {"name": "Тест", "message": "Супер", "rating": 4})
check(r.status_code == 201 and j["rating"] == 4, "POST /feedback -> 201")
r, j = call("post", "/api/v1/feedback", {"name": "Тест", "message": "x", "rating": 9})
check(r.status_code == 422 and "rating" in j["error"]["details"], "POST /feedback: рейтинг 9 -> 422")
r, j = call("get", "/api/v1/feedback")
check(r.status_code == 200 and j[0]["message"] == "Супер", "GET /feedback (найновіші першими)")

# --- v2 ------------------------------------------------------------------
r, j = call("get", "/api/v2/products?per_page=3&page=2")
check(r.status_code == 200 and len(j["data"]) == 3 and j["meta"] == {"page": 2, "per_page": 3, "total": 7, "pages": 3},
      "v2 пагінація: data + meta")
check(j["data"][0]["category"]["name"] and "in_stock" in j["data"][0], "v2 товар: category як об'єкт, in_stock")
r, j = call("get", "/api/v2/products?per_page=1000")
check(r.status_code == 400, "v2 per_page=1000 -> 400")
r, j = call("get", "/api/v2/products?page=0")
check(r.status_code == 400, "v2 page=0 -> 400")
r, j = call("post", "/api/v2/products", {"name": "Тест v2", "price": 10}, KEY)
p2 = j["id"]
check(r.status_code == 201 and j["stock"] == 0 and j["category"] is None, "v2 POST товару (stock за замовч. 0)")
r, j = call("patch", f"/api/v2/products/{p2}", {"price": 12.5, "stock": 7}, KEY)
check(r.status_code == 200 and j["price"] == 12.5 and j["stock"] == 7 and j["name"] == "Тест v2" and j["in_stock"],
      "v2 PATCH змінює лише передані поля")
r, j = call("patch", f"/api/v2/products/{p2}", {}, KEY)
check(r.status_code == 422, "v2 PATCH з порожнім тілом -> 422")
r, j = call("patch", f"/api/v2/products/{p2}", {"price": "дорого"}, KEY)
check(r.status_code == 422, "v2 PATCH з поганою ціною -> 422")
r, j = call("get", "/api/v2/promo/welcome10")
check(r.status_code == 200 and j == {"code": "WELCOME10", "discount_percent": 10}, "v2 GET /promo/{code}")
r, j = call("get", "/api/v2/promo/xxx")
check(r.status_code == 404, "v2 невідомий промокод -> 404")
r, j = call("get", "/api/v1/promo/WELCOME10")
check(r.status_code == 404, "промокоди є лише у v2")
r, j = call("get", "/api/v2/orders", None, KEY)
check(r.status_code == 200 and j["meta"]["total"] == 1, "v2 GET /orders (з пагінацією)")
r, j = call("get", "/api/v2/categories")
check(j["meta"]["total"] == 3, "v2 GET /categories")
r, j = call("get", "/api/v2/feedback")
check(j["meta"]["total"] == 2, "v2 GET /feedback")
call("delete", f"/api/v2/products/{p2}", None, KEY)

# --- документація --------------------------------------------------------
for v in (1, 2):
    r, spec = call("get", f"/api/v{v}/openapi.json")
    check(r.status_code == 200 and spec["openapi"].startswith("3."), f"openapi.json v{v} віддається")
    text = json.dumps(spec)
    refs = {x.split('"')[0] for x in text.split('"$ref": "#/components/schemas/')[1:]}
    check(refs <= set(spec["components"]["schemas"]), f"v{v}: усі $ref вказують на існуючі схеми")
    ops = sum(1 for p in spec["paths"].values() for m in p if m in ("get", "post", "put", "patch", "delete"))
    print(f"     endpoint-ів у специфікації v{v}: {ops}")
check(call("get", "/api/v3/openapi.json")[0].status_code == 404, "openapi.json для неіснуючої версії -> 404")
check(call("get", "/api/docs")[0].status_code == 200, "сторінка /api/docs відкривається")

print(f"\nУсі {passed} перевірок API пройдені.")
