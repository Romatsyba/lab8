"""Веб-застосунок "Кав'ярня" на Flask + SQLite.

Структура файлу:
  1. Налаштування та допоміжні функції
  2. Публічна частина: статичні сторінки (лаба 3), каталог (пошук/фільтр), відгуки (лаба 4)
  3. Користувачі: реєстрація, вхід, ролі
  4. Кошик, промокоди, оформлення замовлення, історія замовлень
  5. Адмін-панель: відгуки, товари, категорії, замовлення, клієнти, промокоди
REST API (лаба 5) винесено в окремий модуль api.py.
"""
import os
import sqlite3
from functools import wraps

from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import api
import db

# ---------------------------------------------------------------------------
# 1. Налаштування
# ---------------------------------------------------------------------------
app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-change-me")
app.config["DATABASE"] = os.environ.get("SHOP_DB", os.path.join(app.root_path, "shop.db"))
# Ключ для захищених endpoint-ів REST API (заголовок X-API-Key). У реальному проєкті - зі змінної середовища.
app.config["API_KEY"] = os.environ.get("API_KEY", "dev-api-key")
app.teardown_appcontext(db.close_db)

# Статуси замовлень: ключ у БД -> підпис для користувача
ORDER_STATUSES = {
    "new": "Нове",
    "processing": "В обробці",
    "shipped": "Відправлено",
    "completed": "Виконано",
    "cancelled": "Скасовано",
}

with app.app_context():
    db.init_db()

api.init_api(app)  # лаба 5: REST API (/api/v1, /api/v2) і документація (/api/docs)


def query(sql, args=(), one=False):
    """Скорочення для SELECT. Параметри передаються через ? (захист від SQL-ін'єкцій)."""
    rows = db.get_db().execute(sql, args).fetchall()
    return (rows[0] if rows else None) if one else rows


def execute(sql, args=()):
    conn = db.get_db()
    cur = conn.execute(sql, args)
    conn.commit()
    return cur


def to_number(value, cast=float, default=None):
    """Безпечно перетворює рядок з форми на число."""
    try:
        return cast(str(value).replace(",", ".").strip())
    except (ValueError, TypeError):
        return default


@app.before_request
def load_user():
    """Перед кожним запитом знаходимо поточного користувача за сесією."""
    g.user = None
    if session.get("user_id"):
        g.user = query("SELECT * FROM users WHERE id = ?", (session["user_id"],), one=True)


@app.context_processor
def inject_globals():
    """Змінні, доступні в усіх шаблонах."""
    return {"cart_count": sum(session.get("cart", {}).values()), "STATUSES": ORDER_STATUSES}


def login_required(view):
    @wraps(view)
    def wrapped(*a, **kw):
        if g.user is None:
            flash("Спочатку увійдіть в акаунт.", "error")
            return redirect(url_for("login", next=request.path))
        return view(*a, **kw)
    return wrapped


def admin_required(view):
    """Доступ тільки для ролі admin."""
    @wraps(view)
    def wrapped(*a, **kw):
        if g.user is None:
            return redirect(url_for("login", next=request.path))
        if g.user["role"] != "admin":
            abort(403)
        return view(*a, **kw)
    return wrapped


@app.errorhandler(403)
def forbidden(e):
    return render_template("error.html", code=403, text="Доступ заборонено"), 403


@app.errorhandler(404)
def not_found(e):
    if request.path.startswith("/api/"):
        return api.error(404, "Ресурс не знайдено")
    return render_template("error.html", code=404, text="Сторінку не знайдено"), 404


# ---------------------------------------------------------------------------
# 2a. ЛАБА 3: базовий вебпроєкт - статичні сторінки (Головна, Про нас, Доставка, Контакти)
# ---------------------------------------------------------------------------
@app.route("/api-demo")
def api_demo():
    """Лаба 6: клієнтська сторінка, що через fetch працює з REST API."""
    return render_template("api-demo.html")


@app.route("/")
def home():
    """Головна: вітання + кілька товарів із БД (зв'язок з лабою 4)."""
    featured = query("SELECT p.*, c.name AS category FROM products p "
                     "LEFT JOIN categories c ON c.id = p.category_id "
                     "WHERE p.stock > 0 ORDER BY p.id LIMIT 3")
    return render_template("home.html", featured=featured)


@app.route("/about")
def about():
    return render_template("about.html")


@app.route("/delivery")
def delivery():
    return render_template("delivery.html")


@app.route("/contacts")
def contacts():
    return render_template("contacts.html")


# ---------------------------------------------------------------------------
# 2b. ЛАБА 4: каталог з пошуком і фільтрами, відгуки
# ---------------------------------------------------------------------------
@app.route("/catalog")
def catalog():
    q = request.args.get("q", "").strip()
    category_id = request.args.get("category", type=int)
    sort = request.args.get("sort", "name")

    sql = ("SELECT p.*, c.name AS category FROM products p "
           "LEFT JOIN categories c ON c.id = p.category_id WHERE 1=1")
    args = []
    if q:
        sql += " AND (ulower(p.name) LIKE ? OR ulower(p.description) LIKE ?)"
        args += [f"%{q.lower()}%", f"%{q.lower()}%"]
    if category_id:
        sql += " AND p.category_id = ?"
        args.append(category_id)
    # ORDER BY не можна параметризувати, тому беремо значення зі словника-білого списку
    order = {"name": "p.name", "price_asc": "p.price ASC", "price_desc": "p.price DESC"}
    sql += " ORDER BY " + order.get(sort, "p.name")

    return render_template("catalog.html", products=query(sql, args),
                           categories=query("SELECT * FROM categories ORDER BY name"),
                           q=q, category_id=category_id, sort=sort)


@app.route("/feedback", methods=["GET", "POST"])
def feedback():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        message = request.form.get("message", "").strip()
        rating = to_number(request.form.get("rating"), int, 5)
        if not name or not message or not 1 <= rating <= 5:
            flash("Вкажіть ім'я, текст відгуку та оцінку від 1 до 5.", "error")
        else:
            execute("INSERT INTO feedback (name, email, message, rating) VALUES (?,?,?,?)",
                    (name, request.form.get("email", "").strip(), message, rating))
            flash("Дякуємо за відгук!", "ok")
            return redirect(url_for("feedback"))
    return render_template("feedback.html",
                           items=query("SELECT * FROM feedback ORDER BY created_at DESC, id DESC"))


# ---------------------------------------------------------------------------
# 3. Користувачі та ролі
# ---------------------------------------------------------------------------
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not name or "@" not in email or len(password) < 6:
            flash("Вкажіть ім'я, коректний email та пароль від 6 символів.", "error")
        elif query("SELECT 1 FROM users WHERE email = ?", (email,), one=True):
            flash("Користувач з таким email вже існує.", "error")
        else:
            # Реєстрація створює і запис клієнта (customers), і акаунт (users)
            cur = execute("INSERT INTO customers (name, email) VALUES (?, ?)", (name, email))
            cur = execute(
                "INSERT INTO users (email, password_hash, role, customer_id) VALUES (?,?,?,?)",
                (email, generate_password_hash(password), "customer", cur.lastrowid))
            session.clear()
            session["user_id"] = cur.lastrowid
            flash("Реєстрація успішна!", "ok")
            return redirect(url_for("home"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = query("SELECT * FROM users WHERE email = ?", (email,), one=True)
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            session.clear()
            session["user_id"] = user["id"]
            nxt = request.args.get("next", "")
            # redirect лише на внутрішні адреси
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("home"))
        flash("Невірний email або пароль.", "error")
    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("home"))


# ---------------------------------------------------------------------------
# 4. Кошик, промокоди, замовлення
# ---------------------------------------------------------------------------
def get_cart():
    """Повертає (рядки кошика, сума, знижка, промокод, разом)."""
    cart = session.get("cart", {})
    lines, subtotal = [], 0.0
    for pid, qty in cart.items():
        p = query("SELECT * FROM products WHERE id = ?", (int(pid),), one=True)
        if p:
            line_total = p["price"] * qty
            subtotal += line_total
            lines.append({"product": p, "qty": qty, "total": line_total})
    promo = None
    if session.get("promo"):
        promo = query("SELECT * FROM promo_codes WHERE code = ? AND is_active = 1",
                      (session["promo"],), one=True)
    discount = round(subtotal * promo["discount_percent"] / 100, 2) if promo else 0.0
    return lines, subtotal, discount, promo, round(subtotal - discount, 2)


@app.route("/cart")
def cart():
    lines, subtotal, discount, promo, total = get_cart()
    return render_template("cart.html", lines=lines, subtotal=subtotal,
                           discount=discount, promo=promo, total=total)


@app.route("/cart/add/<int:product_id>", methods=["POST"])
def cart_add(product_id):
    p = query("SELECT * FROM products WHERE id = ?", (product_id,), one=True)
    if p is None:
        abort(404)
    cart = session.get("cart", {})
    qty = cart.get(str(product_id), 0) + 1
    if qty > p["stock"]:
        flash(f"Недостатньо товару «{p['name']}» на складі.", "error")
    else:
        cart[str(product_id)] = qty
        session["cart"] = cart
        flash(f"«{p['name']}» додано в кошик.", "ok")
    return redirect(request.referrer or url_for("catalog"))


@app.route("/cart/remove/<int:product_id>", methods=["POST"])
def cart_remove(product_id):
    cart = session.get("cart", {})
    cart.pop(str(product_id), None)
    session["cart"] = cart
    return redirect(url_for("cart"))


@app.route("/cart/promo", methods=["POST"])
def cart_promo():
    code = request.form.get("code", "").strip().upper()
    if query("SELECT 1 FROM promo_codes WHERE code = ? AND is_active = 1", (code,), one=True):
        session["promo"] = code
        flash("Промокод застосовано.", "ok")
    else:
        session.pop("promo", None)
        flash("Такого активного промокоду немає.", "error")
    return redirect(url_for("cart"))


@app.route("/checkout", methods=["GET", "POST"])
@login_required
def checkout():
    lines, subtotal, discount, promo, total = get_cart()
    if not lines:
        flash("Кошик порожній.", "error")
        return redirect(url_for("cart"))

    customer = query("SELECT * FROM customers WHERE id = ?", (g.user["customer_id"],), one=True)
    if request.method == "POST":
        phone = request.form.get("phone", "").strip()
        address = request.form.get("address", "").strip()
        if not phone or not address:
            flash("Вкажіть телефон та адресу доставки.", "error")
            return render_template("checkout.html", lines=lines, total=total,
                                   discount=discount, customer=customer)

        conn = db.get_db()
        try:
            # Усе в одній транзакції: або створюються і замовлення, і позиції, і списання
            # зі складу, або нічого.
            conn.execute("UPDATE customers SET phone = ?, address = ? WHERE id = ?",
                         (phone, address, customer["id"]))
            cur = conn.execute(
                "INSERT INTO orders (customer_id, promo_code, discount, total) VALUES (?,?,?,?)",
                (customer["id"], promo["code"] if promo else None, discount, total))
            order_id = cur.lastrowid
            for line in lines:
                p, qty = line["product"], line["qty"]
                updated = conn.execute(
                    "UPDATE products SET stock = stock - ? WHERE id = ? AND stock >= ?",
                    (qty, p["id"], qty)).rowcount
                if not updated:
                    raise ValueError(f"Недостатньо товару «{p['name']}» на складі.")
                conn.execute(
                    "INSERT INTO order_items (order_id, product_id, quantity, price) VALUES (?,?,?,?)",
                    (order_id, p["id"], qty, p["price"]))
            conn.commit()
        except (ValueError, sqlite3.Error) as e:
            conn.rollback()
            flash(str(e) if isinstance(e, ValueError) else "Помилка при створенні замовлення.", "error")
            return redirect(url_for("cart"))

        session.pop("cart", None)
        session.pop("promo", None)
        flash(f"Замовлення №{order_id} створено!", "ok")
        return redirect(url_for("order_detail", order_id=order_id))

    return render_template("checkout.html", lines=lines, total=total,
                           discount=discount, customer=customer)


@app.route("/orders")
@login_required
def my_orders():
    """Історія замовлень поточного користувача."""
    orders = query("SELECT * FROM orders WHERE customer_id = ? ORDER BY id DESC",
                   (g.user["customer_id"],))
    return render_template("my_orders.html", orders=orders)


def load_order(order_id):
    """Замовлення бачить його власник або адмін."""
    order = query("SELECT o.*, c.name AS customer_name, c.email AS customer_email, "
                  "c.phone, c.address FROM orders o JOIN customers c ON c.id = o.customer_id "
                  "WHERE o.id = ?", (order_id,), one=True)
    if order is None:
        abort(404)
    if g.user["role"] != "admin" and order["customer_id"] != g.user["customer_id"]:
        abort(403)
    items = query("SELECT oi.*, p.name FROM order_items oi "
                  "JOIN products p ON p.id = oi.product_id WHERE oi.order_id = ?", (order_id,))
    return order, items


@app.route("/orders/<int:order_id>")
@login_required
def order_detail(order_id):
    order, items = load_order(order_id)
    return render_template("order_detail.html", order=order, items=items)


# ---------------------------------------------------------------------------
# 5. Адмін-панель
# ---------------------------------------------------------------------------
@app.route("/admin")
@admin_required
def admin_index():
    stats = {
        "orders": query("SELECT COUNT(*) FROM orders", one=True)[0],
        "revenue": query("SELECT COALESCE(SUM(total),0) FROM orders WHERE status != 'cancelled'", one=True)[0],
        "products": query("SELECT COUNT(*) FROM products", one=True)[0],
        "customers": query("SELECT COUNT(*) FROM customers", one=True)[0],
        "feedback": query("SELECT COUNT(*) FROM feedback", one=True)[0],
    }
    return render_template("admin/index.html", stats=stats)


# --- Відгуки: перегляд і видалення -----------------------------------------
@app.route("/admin/feedback")
@admin_required
def admin_feedback():
    return render_template("admin/feedback.html",
                           items=query("SELECT * FROM feedback ORDER BY created_at DESC, id DESC"))


@app.route("/admin/feedback/<int:fid>/delete", methods=["POST"])
@admin_required
def admin_feedback_delete(fid):
    execute("DELETE FROM feedback WHERE id = ?", (fid,))
    flash("Відгук видалено.", "ok")
    return redirect(url_for("admin_feedback"))


# --- Товари: CRUD -----------------------------------------------------------
def read_product_form():
    f = request.form
    data = {
        "name": f.get("name", "").strip(),
        "description": f.get("description", "").strip(),
        "price": to_number(f.get("price")),
        "stock": to_number(f.get("stock"), int),
        "category_id": to_number(f.get("category_id"), int),  # None = без категорії
    }
    ok = data["name"] and data["price"] is not None and data["price"] >= 0 \
        and data["stock"] is not None and data["stock"] >= 0
    return data, ok


@app.route("/admin/products")
@admin_required
def admin_products():
    rows = query("SELECT p.*, c.name AS category FROM products p "
                 "LEFT JOIN categories c ON c.id = p.category_id ORDER BY p.id")
    return render_template("admin/products.html", products=rows)


@app.route("/admin/products/new", methods=["GET", "POST"])
@admin_required
def admin_product_new():
    if request.method == "POST":
        data, ok = read_product_form()
        if ok:
            execute("INSERT INTO products (name, description, price, stock, category_id) "
                    "VALUES (:name, :description, :price, :stock, :category_id)", data)
            flash("Товар додано.", "ok")
            return redirect(url_for("admin_products"))
        flash("Перевірте поля: назва, ціна та кількість обов'язкові.", "error")
    return render_template("admin/product_form.html", product=None,
                           categories=query("SELECT * FROM categories ORDER BY name"))


@app.route("/admin/products/<int:pid>/edit", methods=["GET", "POST"])
@admin_required
def admin_product_edit(pid):
    product = query("SELECT * FROM products WHERE id = ?", (pid,), one=True)
    if product is None:
        abort(404)
    if request.method == "POST":
        data, ok = read_product_form()
        if ok:
            data["id"] = pid
            execute("UPDATE products SET name=:name, description=:description, price=:price, "
                    "stock=:stock, category_id=:category_id WHERE id=:id", data)
            flash("Товар оновлено.", "ok")
            return redirect(url_for("admin_products"))
        flash("Перевірте поля: назва, ціна та кількість обов'язкові.", "error")
    return render_template("admin/product_form.html", product=product,
                           categories=query("SELECT * FROM categories ORDER BY name"))


@app.route("/admin/products/<int:pid>/delete", methods=["POST"])
@admin_required
def admin_product_delete(pid):
    try:
        execute("DELETE FROM products WHERE id = ?", (pid,))
        flash("Товар видалено.", "ok")
    except sqlite3.IntegrityError:  # товар є в замовленнях (RESTRICT)
        flash("Не можна видалити товар, який є в замовленнях. Виставте кількість 0.", "error")
    return redirect(url_for("admin_products"))


# --- Категорії --------------------------------------------------------------
@app.route("/admin/categories", methods=["GET", "POST"])
@admin_required
def admin_categories():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        try:
            if not name:
                raise ValueError
            execute("INSERT INTO categories (name) VALUES (?)", (name,))
            flash("Категорію додано.", "ok")
        except (ValueError, sqlite3.IntegrityError):
            flash("Введіть унікальну назву категорії.", "error")
        return redirect(url_for("admin_categories"))
    rows = query("SELECT c.*, (SELECT COUNT(*) FROM products WHERE category_id = c.id) AS cnt "
                 "FROM categories c ORDER BY c.name")
    return render_template("admin/categories.html", categories=rows)


@app.route("/admin/categories/<int:cid>/delete", methods=["POST"])
@admin_required
def admin_category_delete(cid):
    execute("DELETE FROM categories WHERE id = ?", (cid,))
    flash("Категорію видалено (товари залишились без категорії).", "ok")
    return redirect(url_for("admin_categories"))


# --- Замовлення: перегляд і зміна статусу -----------------------------------
@app.route("/admin/orders")
@admin_required
def admin_orders():
    status = request.args.get("status", "")
    sql = ("SELECT o.*, c.name AS customer_name FROM orders o "
           "JOIN customers c ON c.id = o.customer_id")
    args = ()
    if status in ORDER_STATUSES:
        sql += " WHERE o.status = ?"
        args = (status,)
    return render_template("admin/orders.html", orders=query(sql + " ORDER BY o.id DESC", args),
                           current=status)


@app.route("/admin/orders/<int:order_id>")
@admin_required
def admin_order(order_id):
    order, items = load_order(order_id)
    return render_template("admin/order.html", order=order, items=items)


@app.route("/admin/orders/<int:order_id>/status", methods=["POST"])
@admin_required
def admin_order_status(order_id):
    new_status = request.form.get("status")
    order = query("SELECT * FROM orders WHERE id = ?", (order_id,), one=True)
    if order is None:
        abort(404)
    if new_status not in ORDER_STATUSES:
        abort(400)

    try:
        db.change_order_status(db.get_db(), order_id, order["status"], new_status)
        flash("Статус оновлено.", "ok")
    except ValueError as e:
        flash(str(e), "error")
    return redirect(url_for("admin_order", order_id=order_id))


# --- Клієнти: CRUD (Рівень 2) ----------------------------------------------
@app.route("/admin/customers")
@admin_required
def admin_customers():
    rows = query("SELECT c.*, (SELECT COUNT(*) FROM orders WHERE customer_id = c.id) AS orders_cnt "
                 "FROM customers c ORDER BY c.id")
    return render_template("admin/customers.html", customers=rows)


def read_customer_form():
    f = request.form
    return {k: f.get(k, "").strip() for k in ("name", "email", "phone", "address")}


@app.route("/admin/customers/new", methods=["GET", "POST"])
@admin_required
def admin_customer_new():
    if request.method == "POST":
        data = read_customer_form()
        if data["name"]:
            execute("INSERT INTO customers (name, email, phone, address) "
                    "VALUES (:name, :email, :phone, :address)", data)
            flash("Клієнта додано.", "ok")
            return redirect(url_for("admin_customers"))
        flash("Ім'я обов'язкове.", "error")
    return render_template("admin/customer_form.html", customer=None)


@app.route("/admin/customers/<int:cid>/edit", methods=["GET", "POST"])
@admin_required
def admin_customer_edit(cid):
    customer = query("SELECT * FROM customers WHERE id = ?", (cid,), one=True)
    if customer is None:
        abort(404)
    if request.method == "POST":
        data = read_customer_form()
        if data["name"]:
            data["id"] = cid
            execute("UPDATE customers SET name=:name, email=:email, phone=:phone, "
                    "address=:address WHERE id=:id", data)
            flash("Дані клієнта оновлено.", "ok")
            return redirect(url_for("admin_customers"))
        flash("Ім'я обов'язкове.", "error")
    orders = query("SELECT * FROM orders WHERE customer_id = ? ORDER BY id DESC", (cid,))
    return render_template("admin/customer_form.html", customer=customer, orders=orders)


@app.route("/admin/customers/<int:cid>/delete", methods=["POST"])
@admin_required
def admin_customer_delete(cid):
    try:
        execute("DELETE FROM customers WHERE id = ?", (cid,))
        flash("Клієнта видалено.", "ok")
    except sqlite3.IntegrityError:
        flash("Не можна видалити клієнта, у якого є замовлення.", "error")
    return redirect(url_for("admin_customers"))


# --- Промокоди --------------------------------------------------------------
@app.route("/admin/promo", methods=["GET", "POST"])
@admin_required
def admin_promo():
    if request.method == "POST":
        code = request.form.get("code", "").strip().upper()
        percent = to_number(request.form.get("percent"), int)
        try:
            if not code or percent is None:
                raise ValueError
            execute("INSERT INTO promo_codes (code, discount_percent) VALUES (?, ?)", (code, percent))
            flash("Промокод додано.", "ok")
        except (ValueError, sqlite3.IntegrityError):
            flash("Код має бути унікальним, а знижка - від 1 до 100%.", "error")
        return redirect(url_for("admin_promo"))
    return render_template("admin/promo.html", codes=query("SELECT * FROM promo_codes ORDER BY id"))


@app.route("/admin/promo/<int:pid>/toggle", methods=["POST"])
@admin_required
def admin_promo_toggle(pid):
    execute("UPDATE promo_codes SET is_active = 1 - is_active WHERE id = ?", (pid,))
    return redirect(url_for("admin_promo"))


@app.route("/admin/promo/<int:pid>/delete", methods=["POST"])
@admin_required
def admin_promo_delete(pid):
    execute("DELETE FROM promo_codes WHERE id = ?", (pid,))
    flash("Промокод видалено.", "ok")
    return redirect(url_for("admin_promo"))


if __name__ == "__main__":
    app.run(debug=True)
