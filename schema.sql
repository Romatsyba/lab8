-- Схема бази даних SQLite для магазину "Кав'ярня"
-- Виконується при кожному старті (IF NOT EXISTS), тому безпечно перезапускати.

-- Відгуки користувачів (Рівень 1)
CREATE TABLE IF NOT EXISTS feedback (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT    NOT NULL,
    email      TEXT,
    message    TEXT    NOT NULL,
    rating     INTEGER NOT NULL DEFAULT 5 CHECK (rating BETWEEN 1 AND 5),
    created_at TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Категорії товарів (для фільтрації)
CREATE TABLE IF NOT EXISTS categories (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);

-- Товари. Видалення категорії не видаляє товар (category_id стає NULL)
CREATE TABLE IF NOT EXISTS products (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL,
    description TEXT,
    price       REAL    NOT NULL CHECK (price >= 0),
    stock       INTEGER NOT NULL DEFAULT 0 CHECK (stock >= 0),
    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL
);

-- Клієнти (Рівень 2) - окрема таблиця, з якою зв'язані замовлення
CREATE TABLE IF NOT EXISTS customers (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    email      TEXT,
    phone      TEXT,
    address    TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Користувачі сайту з ролями (Рівень 3, функція 1)
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL DEFAULT 'customer' CHECK (role IN ('admin', 'customer')),
    customer_id   INTEGER REFERENCES customers(id) ON DELETE SET NULL
);

-- Промокоди (Рівень 3, функція 2)
CREATE TABLE IF NOT EXISTS promo_codes (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    code             TEXT    NOT NULL UNIQUE,
    discount_percent INTEGER NOT NULL CHECK (discount_percent BETWEEN 1 AND 100),
    is_active        INTEGER NOT NULL DEFAULT 1
);

-- Замовлення. Клієнта з замовленнями видалити не можна (RESTRICT)
CREATE TABLE IF NOT EXISTS orders (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE RESTRICT,
    status      TEXT    NOT NULL DEFAULT 'new'
                CHECK (status IN ('new', 'processing', 'shipped', 'completed', 'cancelled')),
    promo_code  TEXT,
    discount    REAL    NOT NULL DEFAULT 0,
    total       REAL    NOT NULL,
    created_at  TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Позиції замовлення: зв'язок багато-до-багатьох між orders і products.
-- price - ціна на момент покупки (щоб зміна ціни не псувала історію).
CREATE TABLE IF NOT EXISTS order_items (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id   INTEGER NOT NULL REFERENCES orders(id)   ON DELETE CASCADE,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
    quantity   INTEGER NOT NULL CHECK (quantity > 0),
    price      REAL    NOT NULL
);
