"""Робота з базою даних SQLite: підключення, створення таблиць, початкові дані."""
import os
import sqlite3

from flask import current_app, g
from werkzeug.security import generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def get_db():
    """Одне підключення на запит (зберігається в g)."""
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row  # доступ до колонок за назвою: row["name"]
        g.db.execute("PRAGMA foreign_keys = ON")  # у SQLite вимкнено за замовчуванням
        # LIKE у SQLite не враховує регістр лише для латиниці, тому для кирилиці
        # додаємо власну функцію нижнього регістру (використовується в пошуку).
        g.db.create_function("ulower", 1, lambda s: s.lower() if s else s)
    return g.db


def close_db(exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_db():
    """Створює таблиці зі schema.sql і додає демо-дані, якщо база порожня."""
    conn = get_db()
    with open(os.path.join(BASE_DIR, "schema.sql"), encoding="utf-8") as f:
        conn.executescript(f.read())

    if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        seed(conn)
    conn.commit()


def seed(conn):
    """Початкові дані: адмін, категорії, товари, промокод."""
    cur = conn.execute(
        "INSERT INTO customers (name, email) VALUES (?, ?)", ("Адміністратор", "admin@shop.com")
    )
    conn.execute(
        "INSERT INTO users (email, password_hash, role, customer_id) VALUES (?, ?, 'admin', ?)",
        ("admin@shop.com", generate_password_hash("admin123"), cur.lastrowid),
    )

    for name in ("Кава", "Чай", "Десерти"):
        conn.execute("INSERT INTO categories (name) VALUES (?)", (name,))

    products = [
        ("Еспресо", "Класичний міцний еспресо", 55, 100, 1),
        ("Капучино", "Еспресо з молочною пінкою", 75, 100, 1),
        ("Лате", "М'яка кава з великою кількістю молока", 80, 100, 1),
        ("Зелений чай", "Китайський чай сенча", 60, 50, 2),
        ("Чорний чай з бергамотом", "Earl Grey, листовий", 60, 50, 2),
        ("Чізкейк", "Ніжний чізкейк Нью-Йорк", 120, 20, 3),
        ("Круасан", "Свіжий масляний круасан", 65, 30, 3),
    ]
    conn.executemany(
        "INSERT INTO products (name, description, price, stock, category_id) VALUES (?,?,?,?,?)",
        products,
    )
    conn.execute("INSERT INTO promo_codes (code, discount_percent) VALUES ('WELCOME10', 10)")
    conn.execute(
        "INSERT INTO feedback (name, email, message, rating) VALUES (?,?,?,?)",
        ("Олена", "olena@example.com", "Дуже смачна кава, швидка доставка!", 5),
    )


def change_order_status(conn, order_id, old_status, new_status):
    """Змінює статус замовлення і коригує склад.

    Скасування повертає товари на склад, а відновлення скасованого замовлення
    списує їх знову. Якщо товару не вистачає - кидає ValueError.
    Використовується і адмін-панеллю, і REST API.
    """
    stock_sql = ("UPDATE products SET stock = stock {sign} (SELECT quantity FROM order_items "
                 "WHERE order_id = ? AND product_id = products.id) "
                 "WHERE id IN (SELECT product_id FROM order_items WHERE order_id = ?)")
    try:
        if new_status == "cancelled" and old_status != "cancelled":
            conn.execute(stock_sql.format(sign="+"), (order_id, order_id))
        elif old_status == "cancelled" and new_status != "cancelled":
            conn.execute(stock_sql.format(sign="-"), (order_id, order_id))
        conn.execute("UPDATE orders SET status = ? WHERE id = ?", (new_status, order_id))
        conn.commit()
    except sqlite3.IntegrityError:  # спрацював CHECK (stock >= 0)
        conn.rollback()
        raise ValueError("Не можна відновити замовлення: товару не вистачає на складі.")
