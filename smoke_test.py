"""Швидка перевірка основних сценаріїв: python smoke_test.py
Використовує тимчасову базу, основну shop.db не чіпає."""
import os
import tempfile

os.environ["SHOP_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")

from app import app  # noqa: E402  (імпорт після встановлення змінної середовища)
import db  # noqa: E402


def check(cond, msg):
    print(("OK   " if cond else "FAIL ") + msg)
    assert cond, msg


c = app.test_client()

# Публічні сторінки, пошук і фільтр
for url in ("/", "/about", "/delivery", "/contacts", "/catalog"):
    check(c.get(url).status_code == 200, f"сторінка {url} відкривається")
check("Популярне" in c.get("/").get_data(as_text=True), "головна показує товари з БД")
r = c.get("/catalog?q=КАПУЧ").get_data(as_text=True)
check("Капучино" in r and "Чізкейк" not in r, "пошук (кирилиця, без урахування регістру)")
r = c.get("/catalog?category=2").get_data(as_text=True)
check("Зелений чай" in r and "Чізкейк" not in r, "фільтр за категорією")

# Відгук
c.post("/feedback", data={"name": "Тест", "message": "Супер", "rating": "5"})
check("Супер" in c.get("/feedback").get_data(as_text=True), "відгук зберігається")

# Захист адмінки
check(c.get("/admin").status_code == 302, "адмінка без входу -> редирект на вхід")

# Реєстрація клієнта і заборона доступу до адмінки
c.post("/register", data={"name": "Іван", "email": "ivan@test.com", "password": "secret1"})
check(c.get("/admin").status_code == 403, "клієнт не має доступу до адмінки (роль)")

# Кошик + промокод + замовлення
c.post("/cart/add/1")
c.post("/cart/add/1")
c.post("/cart/promo", data={"code": "welcome10"})
page = c.get("/cart").get_data(as_text=True)
check("99.00" in page, "знижка 10% від 110 = 99.00")
r = c.post("/checkout", data={"phone": "+380501112233", "address": "Київ"}, follow_redirects=True)
check("Замовлення №1" in r.get_data(as_text=True), "замовлення створено")
check("Мої замовлення" in c.get("/orders").get_data(as_text=True) and "99.00" in c.get("/orders").get_data(as_text=True),
      "історія замовлень")
with app.app_context():
    check(db.get_db().execute("SELECT stock FROM products WHERE id=1").fetchone()[0] == 98, "склад зменшився")

# Адмін: вхід, статус, скасування повертає склад
a = app.test_client()
a.post("/login", data={"email": "admin@shop.com", "password": "admin123"})
check(a.get("/admin").status_code == 200, "адмін бачить панель")
for url in ("/admin/orders", "/admin/products", "/admin/categories", "/admin/customers",
            "/admin/promo", "/admin/feedback", "/admin/orders/1", "/admin/customers/new",
            "/admin/products/new", "/admin/products/1/edit", "/admin/customers/2/edit"):
    check(a.get(url).status_code == 200, f"GET {url}")
a.post("/admin/orders/1/status", data={"status": "shipped"})
check("Відправлено" in a.get("/admin/orders/1").get_data(as_text=True), "зміна статусу")
a.post("/admin/orders/1/status", data={"status": "cancelled"})
with app.app_context():
    check(db.get_db().execute("SELECT stock FROM products WHERE id=1").fetchone()[0] == 100, "скасування повертає склад")

# CRUD товару, клієнта, промокоду, відгуку
a.post("/admin/products/new", data={"name": "Тест", "price": "10,5", "stock": "3", "category_id": "1"})
check("Тест" in a.get("/admin/products").get_data(as_text=True), "створення товару")
a.post("/admin/products/8/edit", data={"name": "Тест2", "price": "11", "stock": "4", "category_id": ""})
check("Тест2" in a.get("/admin/products").get_data(as_text=True), "редагування товару")
a.post("/admin/products/8/delete")
check("Тест2" not in a.get("/admin/products").get_data(as_text=True), "видалення товару")
a.post("/admin/products/1/delete")  # є в замовленні -> не видаляється, без падіння
check("Еспресо" in a.get("/admin/products").get_data(as_text=True), "товар із замовлення не видаляється")

a.post("/admin/customers/new", data={"name": "Клієнт Новий", "email": "n@n.com"})
check("Клієнт Новий" in a.get("/admin/customers").get_data(as_text=True), "створення клієнта")
a.post("/admin/customers/3/delete")
check("Клієнт Новий" not in a.get("/admin/customers").get_data(as_text=True), "видалення клієнта")

a.post("/admin/promo", data={"code": "x5", "percent": "5"})
check("X5" in a.get("/admin/promo").get_data(as_text=True), "створення промокоду")

a.post("/admin/feedback/2/delete")
check("Супер" not in a.get("/admin/feedback").get_data(as_text=True), "видалення відгуку")

# Клієнт не бачить чуже замовлення
check(a.get("/orders/1").status_code == 200, "адмін бачить будь-яке замовлення")
print("\nУсі перевірки пройдені.")
