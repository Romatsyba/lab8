"""REST API магазину (лабораторна 5).

Дві версії API працюють паралельно:
  /api/v1/...  - базова версія: прості JSON-списки
  /api/v2/...  - те саме + пагінація зі структурою {"data", "meta"}, PATCH для товарів,
                 перевірка промокоду, категорія товару як вкладений об'єкт

Документація (Swagger UI): /api/docs
Специфікація OpenAPI:      /api/v1/openapi.json, /api/v2/openapi.json

Коди відповідей:
  200 OK, 201 Created, 204 No Content
  400 некоректний JSON або параметри запиту
  401 немає API-ключа, 403 хибний ключ
  404 ресурс не знайдено
  409 конфлікт (не вистачає товару на складі, товар є в замовленнях)
  422 помилка валідації вхідних даних
Захищені endpoint-и вимагають заголовок X-API-Key.
"""
import hmac
import sqlite3
from functools import wraps

from flask import Blueprint, current_app, jsonify, render_template, request, url_for

import db

ORDER_STATUSES = ("new", "processing", "shipped", "completed", "cancelled")
PRODUCT_SORT = {"name": "p.name", "price": "p.price ASC", "-price": "p.price DESC", "id": "p.id"}


# ---------------------------------------------------------------------------
# Помилки та допоміжні функції
# ---------------------------------------------------------------------------
class ApiError(Exception):
    """Помилка, яку можна кинути з будь-якого місця - вона стане JSON-відповіддю."""

    def __init__(self, status, message, details=None):
        super().__init__(message)
        self.status, self.message, self.details = status, message, details


def error(status, message, details=None):
    """Єдиний формат помилок: {"error": {"status", "message", "details"?}}"""
    body = {"error": {"status": status, "message": message}}
    if details:
        body["error"]["details"] = details
    return jsonify(body), status


def require_key(view):
    """Перевіряє заголовок X-API-Key (401 - немає, 403 - хибний)."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        key = request.headers.get("X-API-Key")
        if not key:
            raise ApiError(401, "Потрібен заголовок X-API-Key")
        if not hmac.compare_digest(key.encode(), current_app.config["API_KEY"].encode()):
            raise ApiError(403, "Невірний API-ключ")
        return view(*args, **kwargs)
    return wrapper


def json_body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError(400, "Тіло запиту має бути JSON-об'єктом (Content-Type: application/json)")
    return data


def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def query_int(name, default=None, minimum=None, maximum=None):
    """Читає цілий параметр з рядка запиту (?page=2), інакше 400."""
    raw = request.args.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ApiError(400, f"Параметр {name} має бути цілим числом")
    if (minimum is not None and value < minimum) or (maximum is not None and value > maximum):
        raise ApiError(400, f"Параметр {name} має бути в межах {minimum}..{maximum}")
    return value


def query_float(name):
    raw = request.args.get(name)
    if raw is None or raw == "":
        return None
    try:
        return float(raw)
    except ValueError:
        raise ApiError(400, f"Параметр {name} має бути числом")


def list_response(version, sql, args, serialize):
    """v1 повертає звичайний масив; v2 - пагінацію {"data": [...], "meta": {...}}."""
    conn = db.get_db()
    if version == 1:
        return jsonify([serialize(r) for r in conn.execute(sql, args)])
    page = query_int("page", 1, minimum=1)
    per_page = query_int("per_page", 10, minimum=1, maximum=100)
    total = conn.execute(f"SELECT COUNT(*) FROM ({sql})", args).fetchone()[0]
    rows = conn.execute(sql + " LIMIT ? OFFSET ?", (*args, per_page, (page - 1) * per_page))
    return jsonify({
        "data": [serialize(r) for r in rows],
        "meta": {"page": page, "per_page": per_page, "total": total,
                 "pages": (total + per_page - 1) // per_page},
    })


# ---------------------------------------------------------------------------
# Валідація та серіалізація
# ---------------------------------------------------------------------------
def validate_product(data, partial=False):
    """Перевіряє тіло запиту для товару. partial=True (PATCH) - лише передані поля."""
    errors, clean = {}, {}

    if "name" in data or not partial:
        v = data.get("name")
        if not isinstance(v, str) or not 1 <= len(v.strip()) <= 100:
            errors["name"] = "рядок від 1 до 100 символів"
        else:
            clean["name"] = v.strip()
    if "description" in data or not partial:
        v = data.get("description") or ""
        if not isinstance(v, str) or len(v) > 500:
            errors["description"] = "рядок до 500 символів"
        else:
            clean["description"] = v.strip()
    if "price" in data or not partial:
        v = data.get("price")
        if not is_num(v) or v < 0:
            errors["price"] = "число, не менше 0"
        else:
            clean["price"] = round(float(v), 2)
    if "stock" in data or not partial:
        v = data.get("stock", 0)
        if not is_int(v) or v < 0:
            errors["stock"] = "ціле число, не менше 0"
        else:
            clean["stock"] = v
    if "category_id" in data:
        v = data["category_id"]
        exists = v is None or (is_int(v) and db.get_db().execute(
            "SELECT 1 FROM categories WHERE id = ?", (v,)).fetchone())
        if not exists:
            errors["category_id"] = "id існуючої категорії або null"
        else:
            clean["category_id"] = v
    elif not partial:
        clean["category_id"] = None

    if errors:
        raise ApiError(422, "Помилка валідації", errors)
    return clean


PRODUCT_SQL = ("SELECT p.*, c.name AS category_name FROM products p "
               "LEFT JOIN categories c ON c.id = p.category_id")


def fetch_product(pid):
    row = db.get_db().execute(PRODUCT_SQL + " WHERE p.id = ?", (pid,)).fetchone()
    if row is None:
        raise ApiError(404, f"Товар {pid} не знайдено")
    return row


def product_v1(r):
    return {"id": r["id"], "name": r["name"], "description": r["description"] or "",
            "price": r["price"], "stock": r["stock"],
            "category_id": r["category_id"], "category": r["category_name"]}


def product_v2(r):
    return {"id": r["id"], "name": r["name"], "description": r["description"] or "",
            "price": r["price"], "stock": r["stock"], "in_stock": r["stock"] > 0,
            "category": {"id": r["category_id"], "name": r["category_name"]}
            if r["category_id"] else None}


ORDER_SQL = ("SELECT o.*, c.name AS cname, c.email AS cemail, c.phone AS cphone, "
             "c.address AS caddress FROM orders o JOIN customers c ON c.id = o.customer_id")


def serialize_order(r):
    items = db.get_db().execute(
        "SELECT oi.product_id, p.name, oi.quantity, oi.price FROM order_items oi "
        "JOIN products p ON p.id = oi.product_id WHERE oi.order_id = ?", (r["id"],))
    return {
        "id": r["id"], "status": r["status"], "created_at": r["created_at"],
        "promo_code": r["promo_code"], "discount": r["discount"], "total": r["total"],
        "customer": {"id": r["customer_id"], "name": r["cname"], "email": r["cemail"],
                     "phone": r["cphone"], "address": r["caddress"]},
        "items": [{"product_id": i["product_id"], "name": i["name"],
                   "quantity": i["quantity"], "price": i["price"]} for i in items],
    }


def fetch_order(order_id):
    row = db.get_db().execute(ORDER_SQL + " WHERE o.id = ?", (order_id,)).fetchone()
    if row is None:
        raise ApiError(404, f"Замовлення {order_id} не знайдено")
    return row


def serialize_feedback(r):
    return {"id": r["id"], "name": r["name"], "email": r["email"], "message": r["message"],
            "rating": r["rating"], "created_at": r["created_at"]}


# ---------------------------------------------------------------------------
# Створення blueprint для версії API (весь код endpoint-ів спільний для v1 і v2)
# ---------------------------------------------------------------------------
def make_blueprint(version):
    bp = Blueprint(f"api_v{version}", __name__, url_prefix=f"/api/v{version}")
    serialize_product = product_v2 if version == 2 else product_v1

    # ---- Товари -----------------------------------------------------------
    @bp.get("/products")
    def list_products():
        """Список товарів з пошуком (q), фільтрами та сортуванням."""
        sql, args = PRODUCT_SQL + " WHERE 1=1", []
        q = request.args.get("q", "").strip().lower()
        if q:
            sql += " AND (ulower(p.name) LIKE ? OR ulower(p.description) LIKE ?)"
            args += [f"%{q}%", f"%{q}%"]
        category_id = query_int("category_id")
        if category_id is not None:
            sql += " AND p.category_id = ?"
            args.append(category_id)
        for param, op in (("min_price", ">="), ("max_price", "<=")):
            value = query_float(param)
            if value is not None:
                sql += f" AND p.price {op} ?"
                args.append(value)
        sort = request.args.get("sort", "name")
        if sort not in PRODUCT_SORT:
            raise ApiError(400, f"Невідоме сортування, доступні: {', '.join(PRODUCT_SORT)}")
        sql += " ORDER BY " + PRODUCT_SORT[sort]
        return list_response(version, sql, args, serialize_product)

    @bp.get("/products/<int:product_id>")
    def get_product(product_id):
        return jsonify(serialize_product(fetch_product(product_id)))

    @bp.post("/products")
    @require_key
    def create_product():
        clean = validate_product(json_body())
        conn = db.get_db()
        cur = conn.execute(
            "INSERT INTO products (name, description, price, stock, category_id) "
            "VALUES (:name, :description, :price, :stock, :category_id)", clean)
        conn.commit()
        resp = jsonify(serialize_product(fetch_product(cur.lastrowid)))
        resp.status_code = 201
        resp.headers["Location"] = url_for(f"api_v{version}.get_product", product_id=cur.lastrowid)
        return resp

    @bp.put("/products/<int:product_id>")
    @require_key
    def replace_product(product_id):
        fetch_product(product_id)  # 404, якщо немає
        clean = validate_product(json_body())
        clean["id"] = product_id
        conn = db.get_db()
        conn.execute("UPDATE products SET name=:name, description=:description, price=:price, "
                     "stock=:stock, category_id=:category_id WHERE id=:id", clean)
        conn.commit()
        return jsonify(serialize_product(fetch_product(product_id)))

    @bp.delete("/products/<int:product_id>")
    @require_key
    def delete_product(product_id):
        fetch_product(product_id)
        conn = db.get_db()
        try:
            conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
            conn.commit()
        except sqlite3.IntegrityError:
            conn.rollback()
            raise ApiError(409, "Товар є в замовленнях, його не можна видалити")
        return "", 204

    if version == 2:
        @bp.patch("/products/<int:product_id>")
        @require_key
        def update_product(product_id):
            """Часткове оновлення: змінюються лише передані поля."""
            fetch_product(product_id)
            clean = validate_product(json_body(), partial=True)
            if not clean:
                raise ApiError(422, "Передайте хоча б одне поле для зміни")
            sets = ", ".join(f"{col} = :{col}" for col in clean)  # назви колонок - з нашого коду
            clean["id"] = product_id
            conn = db.get_db()
            conn.execute(f"UPDATE products SET {sets} WHERE id = :id", clean)
            conn.commit()
            return jsonify(serialize_product(fetch_product(product_id)))

        @bp.get("/promo/<code>")
        def check_promo(code):
            """Перевірка промокоду перед оформленням замовлення."""
            row = db.get_db().execute(
                "SELECT code, discount_percent FROM promo_codes WHERE code = ? AND is_active = 1",
                (code.strip().upper(),)).fetchone()
            if row is None:
                raise ApiError(404, "Промокод не знайдено або вимкнений")
            return jsonify({"code": row["code"], "discount_percent": row["discount_percent"]})

    # ---- Категорії --------------------------------------------------------
    @bp.get("/categories")
    def list_categories():
        sql = ("SELECT c.id, c.name, (SELECT COUNT(*) FROM products WHERE category_id = c.id) "
               "AS products_count FROM categories c ORDER BY c.name")
        return list_response(version, sql, [], lambda r: {
            "id": r["id"], "name": r["name"], "products_count": r["products_count"]})

    # ---- Замовлення (читання - лише з ключем) -----------------------------
    @bp.get("/orders")
    @require_key
    def list_orders():
        sql, args = ORDER_SQL, []
        status = request.args.get("status")
        if status:
            if status not in ORDER_STATUSES:
                raise ApiError(400, f"Невідомий статус, доступні: {', '.join(ORDER_STATUSES)}")
            sql += " WHERE o.status = ?"
            args.append(status)
        return list_response(version, sql + " ORDER BY o.id DESC", args, serialize_order)

    @bp.get("/orders/<int:order_id>")
    @require_key
    def get_order(order_id):
        return jsonify(serialize_order(fetch_order(order_id)))

    @bp.post("/orders")
    def create_order():
        """Створення замовлення (відкрите для клієнтів магазину)."""
        data = json_body()
        errors = {}
        customer = data.get("customer")
        if not isinstance(customer, dict) or not isinstance(customer.get("name"), str) \
                or not customer["name"].strip():
            errors["customer.name"] = "обов'язкове поле"
        else:
            email = customer.get("email")
            if email is not None and (not isinstance(email, str) or "@" not in email):
                errors["customer.email"] = "некоректний email"
        items = data.get("items")
        if not isinstance(items, list) or not items:
            errors["items"] = "непорожній список позицій"
        else:
            for i, it in enumerate(items):
                if not isinstance(it, dict) or not is_int(it.get("product_id")) \
                        or not is_int(it.get("quantity")) or it["quantity"] < 1:
                    errors[f"items[{i}]"] = "потрібні цілі product_id та quantity >= 1"
        promo_code = data.get("promo_code")
        if promo_code is not None and not isinstance(promo_code, str):
            errors["promo_code"] = "має бути рядком"
        if errors:
            raise ApiError(422, "Помилка валідації", errors)

        quantities = {}  # однакові товари об'єднуємо
        for it in items:
            quantities[it["product_id"]] = quantities.get(it["product_id"], 0) + it["quantity"]

        conn = db.get_db()
        try:
            lines, subtotal = [], 0.0
            for pid, qty in quantities.items():
                p = conn.execute("SELECT * FROM products WHERE id = ?", (pid,)).fetchone()
                if p is None:
                    raise ApiError(404, f"Товар {pid} не знайдено")
                if p["stock"] < qty:
                    raise ApiError(409, f"Недостатньо товару «{p['name']}» на складі",
                                   {"product_id": pid, "available": p["stock"], "requested": qty})
                lines.append((p, qty))
                subtotal += p["price"] * qty

            discount = 0.0
            if promo_code:
                promo = conn.execute(
                    "SELECT * FROM promo_codes WHERE code = ? AND is_active = 1",
                    (promo_code.strip().upper(),)).fetchone()
                if promo is None:
                    raise ApiError(422, "Помилка валідації",
                                   {"promo_code": "невідомий або вимкнений промокод"})
                discount = round(subtotal * promo["discount_percent"] / 100, 2)

            # Клієнта шукаємо за email, інакше створюємо нового
            email = (customer.get("email") or "").strip().lower() or None
            row = conn.execute("SELECT id FROM customers WHERE email = ?", (email,)).fetchone() \
                if email else None
            if row:
                customer_id = row["id"]
                conn.execute("UPDATE customers SET phone = COALESCE(?, phone), "
                             "address = COALESCE(?, address) WHERE id = ?",
                             (customer.get("phone"), customer.get("address"), customer_id))
            else:
                customer_id = conn.execute(
                    "INSERT INTO customers (name, email, phone, address) VALUES (?,?,?,?)",
                    (customer["name"].strip(), email, customer.get("phone"),
                     customer.get("address"))).lastrowid

            order_id = conn.execute(
                "INSERT INTO orders (customer_id, promo_code, discount, total) VALUES (?,?,?,?)",
                (customer_id, promo_code.strip().upper() if promo_code else None,
                 discount, round(subtotal - discount, 2))).lastrowid
            for p, qty in lines:
                updated = conn.execute(
                    "UPDATE products SET stock = stock - ? WHERE id = ? AND stock >= ?",
                    (qty, p["id"], qty)).rowcount
                if not updated:
                    raise ApiError(409, f"Недостатньо товару «{p['name']}» на складі")
                conn.execute("INSERT INTO order_items (order_id, product_id, quantity, price) "
                             "VALUES (?,?,?,?)", (order_id, p["id"], qty, p["price"]))
            conn.commit()
        except Exception:
            conn.rollback()  # жодних наполовину створених замовлень
            raise

        resp = jsonify(serialize_order(fetch_order(order_id)))
        resp.status_code = 201
        resp.headers["Location"] = url_for(f"api_v{version}.get_order", order_id=order_id)
        return resp

    @bp.patch("/orders/<int:order_id>/status")
    @require_key
    def update_order_status(order_id):
        order = fetch_order(order_id)
        new_status = json_body().get("status")
        if new_status not in ORDER_STATUSES:
            raise ApiError(422, "Помилка валідації",
                           {"status": f"одне з: {', '.join(ORDER_STATUSES)}"})
        try:
            db.change_order_status(db.get_db(), order_id, order["status"], new_status)
        except ValueError as e:
            raise ApiError(409, str(e))
        return jsonify(serialize_order(fetch_order(order_id)))

    # ---- Відгуки ----------------------------------------------------------
    @bp.get("/feedback")
    def list_feedback():
        return list_response(version, "SELECT * FROM feedback ORDER BY created_at DESC, id DESC",
                             [], serialize_feedback)

    @bp.post("/feedback")
    def create_feedback():
        data = json_body()
        errors = {}
        name, message = data.get("name"), data.get("message")
        email, rating = data.get("email"), data.get("rating", 5)
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 100:
            errors["name"] = "рядок від 1 до 100 символів"
        if not isinstance(message, str) or not 1 <= len(message.strip()) <= 1000:
            errors["message"] = "рядок від 1 до 1000 символів"
        if email is not None and (not isinstance(email, str) or "@" not in email):
            errors["email"] = "некоректний email"
        if not is_int(rating) or not 1 <= rating <= 5:
            errors["rating"] = "ціле число від 1 до 5"
        if errors:
            raise ApiError(422, "Помилка валідації", errors)
        conn = db.get_db()
        cur = conn.execute("INSERT INTO feedback (name, email, message, rating) VALUES (?,?,?,?)",
                           (name.strip(), email, message.strip(), rating))
        conn.commit()
        row = conn.execute("SELECT * FROM feedback WHERE id = ?", (cur.lastrowid,)).fetchone()
        resp = jsonify(serialize_feedback(row))
        resp.status_code = 201
        return resp

    return bp


# ---------------------------------------------------------------------------
# Підключення до застосунку
# ---------------------------------------------------------------------------
def init_api(app):
    from openapi import build_spec  # специфікація для Swagger-документації

    app.register_blueprint(make_blueprint(1))
    app.register_blueprint(make_blueprint(2))

    # CORS (лаба 6): дозволяє сторінці з іншого джерела (напр. Live Server :5500) звертатися до API.
    # Достатньо для навчального проєкту; без зовнішніх бібліотек. Для сторінки з цього ж сервера не потрібен.
    @app.after_request
    def add_cors_headers(resp):
        if request.path.startswith("/api/"):
            resp.headers["Access-Control-Allow-Origin"] = "*"
            resp.headers["Access-Control-Allow-Headers"] = "Content-Type, X-API-Key"
            resp.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
        return resp

    @app.errorhandler(ApiError)
    def handle_api_error(e):
        return error(e.status, e.message, e.details)

    # Для шляхів /api/... відповідаємо JSON, для решти лишається HTML-сторінка помилки
    for code, text in ((400, "Некоректний запит"), (405, "Метод не дозволений для цього ресурсу"),
                       (500, "Внутрішня помилка сервера")):
        def handler(e, code=code, text=text):
            if request.path.startswith("/api/"):
                return error(code, text)
            return render_template("error.html", code=code, text=text), code
        app.register_error_handler(code, handler)

    @app.get("/api")
    @app.get("/api/")
    def api_index():
        return jsonify({"versions": {"v1": "/api/v1", "v2": "/api/v2"}, "docs": "/api/docs"})

    @app.get("/api/v<int:version>/openapi.json")
    def openapi_spec(version):
        if version not in (1, 2):
            raise ApiError(404, "Така версія API не існує")
        return jsonify(build_spec(version))

    @app.get("/api/docs")
    def api_docs():
        return render_template("api_docs.html")
