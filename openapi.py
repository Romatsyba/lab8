"""Специфікація OpenAPI 3 для документації REST API (відображається Swagger UI на /api/docs).

build_spec(version) повертає словник з описом усіх endpoint-ів, схем запитів/відповідей
та прикладів використання для /api/v1 або /api/v2.
"""


def S(name):
    """Посилання на схему з розділу components."""
    return {"$ref": f"#/components/schemas/{name}"}


def body(schema, example):
    return {"required": True, "content": {"application/json": {"schema": schema, "example": example}}}


def resp(description, schema=None, example=None):
    r = {"description": description}
    if schema is not None:
        content = {"schema": schema}
        if example is not None:
            content["example"] = example
        r["content"] = {"application/json": content}
    return r


def err(description, status, message, details=None):
    e = {"error": {"status": status, "message": message}}
    if details:
        e["error"]["details"] = details
    return resp(description, S("Error"), e)


def path_param(name, description, example):
    return {"name": name, "in": "path", "required": True, "description": description,
            "schema": {"type": "integer" if name.endswith("_id") else "string"}, "example": example}


def query_param(name, description, schema, example=None):
    p = {"name": name, "in": "query", "description": description, "schema": schema}
    if example is not None:
        p["example"] = example
    return p


KEY = [{"ApiKey": []}]
NOT_FOUND = err("Ресурс не знайдено", 404, "Товар 999 не знайдено")
UNAUTH = err("Немає заголовка X-API-Key", 401, "Потрібен заголовок X-API-Key")
FORBIDDEN = err("Хибний API-ключ", 403, "Невірний API-ключ")
INVALID = err("Помилка валідації", 422, "Помилка валідації", {"price": "число, не менше 0"})


def build_spec(version):
    v2 = version == 2
    product_example = ({"id": 2, "name": "Капучино", "description": "Еспресо з молочною пінкою",
                        "price": 75.0, "stock": 100, "in_stock": True,
                        "category": {"id": 1, "name": "Кава"}} if v2 else
                       {"id": 2, "name": "Капучино", "description": "Еспресо з молочною пінкою",
                        "price": 75.0, "stock": 100, "category_id": 1, "category": "Кава"})
    order_example = {
        "id": 1, "status": "new", "created_at": "2026-12-22 12:00:00", "promo_code": "WELCOME10",
        "discount": 7.5, "total": 67.5,
        "customer": {"id": 2, "name": "Іван", "email": "ivan@example.com",
                     "phone": "+380501112233", "address": "Київ, вул. Прикладна, 1"},
        "items": [{"product_id": 2, "name": "Капучино", "quantity": 1, "price": 75.0}]}
    feedback_example = {"id": 1, "name": "Олена", "email": "olena@example.com",
                        "message": "Дуже смачна кава!", "rating": 5, "created_at": "2026-12-22 12:00:00"}

    def listing(item_schema, item_example):
        """Відповідь для списків: масив (v1) або сторінка з meta (v2)."""
        if not v2:
            return resp("Список", {"type": "array", "items": item_schema}, [item_example])
        return resp("Сторінка результатів",
                    {"type": "object", "properties": {
                        "data": {"type": "array", "items": item_schema}, "meta": S("PageMeta")}},
                    {"data": [item_example],
                     "meta": {"page": 1, "per_page": 10, "total": 1, "pages": 1}})

    page_params = [query_param("page", "Номер сторінки", {"type": "integer", "minimum": 1, "default": 1}),
                   query_param("per_page", "Елементів на сторінці",
                               {"type": "integer", "minimum": 1, "maximum": 100, "default": 10})] if v2 else []

    product_input_example = {"name": "Мокачино", "description": "Кава з шоколадом", "price": 85.5,
                             "stock": 40, "category_id": 1}

    paths = {
        "/products": {
            "get": {"tags": ["Товари"], "summary": "Список товарів з пошуком і фільтрами",
                    "parameters": [
                        query_param("q", "Пошук за назвою або описом", {"type": "string"}, "кава"),
                        query_param("category_id", "Фільтр за категорією", {"type": "integer"}, 1),
                        query_param("min_price", "Мінімальна ціна", {"type": "number"}, 50),
                        query_param("max_price", "Максимальна ціна", {"type": "number"}, 100),
                        query_param("sort", "Сортування", {"type": "string",
                                    "enum": ["name", "price", "-price", "id"], "default": "name"}),
                    ] + page_params,
                    "responses": {"200": listing(S("Product"), product_example),
                                  "400": err("Некоректний параметр запиту", 400,
                                             "Параметр page має бути цілим числом")}},
            "post": {"tags": ["Товари"], "summary": "Створити товар", "security": KEY,
                     "requestBody": body(S("ProductInput"), product_input_example),
                     "responses": {"201": resp("Товар створено (заголовок Location вказує на нього)",
                                               S("Product"), product_example),
                                   "400": err("Тіло - не JSON", 400, "Тіло запиту має бути JSON-об'єктом"),
                                   "401": UNAUTH, "403": FORBIDDEN, "422": INVALID}},
        },
        "/products/{product_id}": {
            "parameters": [path_param("product_id", "ID товару", 2)],
            "get": {"tags": ["Товари"], "summary": "Отримати товар за id",
                    "responses": {"200": resp("Товар", S("Product"), product_example), "404": NOT_FOUND}},
            "put": {"tags": ["Товари"], "summary": "Повністю замінити товар", "security": KEY,
                    "requestBody": body(S("ProductInput"), product_input_example),
                    "responses": {"200": resp("Оновлений товар", S("Product"), product_example),
                                  "401": UNAUTH, "403": FORBIDDEN, "404": NOT_FOUND, "422": INVALID}},
            "delete": {"tags": ["Товари"], "summary": "Видалити товар", "security": KEY,
                       "responses": {"204": resp("Видалено, тіла відповіді немає"),
                                     "401": UNAUTH, "403": FORBIDDEN, "404": NOT_FOUND,
                                     "409": err("Товар є в замовленнях", 409,
                                                "Товар є в замовленнях, його не можна видалити")}},
        },
        "/categories": {
            "get": {"tags": ["Категорії"], "summary": "Список категорій", "parameters": page_params,
                    "responses": {"200": listing(S("Category"),
                                                 {"id": 1, "name": "Кава", "products_count": 3})}}},
        "/orders": {
            "get": {"tags": ["Замовлення"], "summary": "Список замовлень", "security": KEY,
                    "parameters": [query_param("status", "Фільтр за статусом", S("OrderStatus"), "new")]
                                  + page_params,
                    "responses": {"200": listing(S("Order"), order_example),
                                  "401": UNAUTH, "403": FORBIDDEN}},
            "post": {"tags": ["Замовлення"], "summary": "Створити замовлення",
                     "description": "Відкритий endpoint. Склад зменшується автоматично, "
                                    "промокод (необов'язково) дає знижку.",
                     "requestBody": body(S("OrderInput"), {
                         "customer": {"name": "Іван", "email": "ivan@example.com",
                                      "phone": "+380501112233", "address": "Київ, вул. Прикладна, 1"},
                         "items": [{"product_id": 2, "quantity": 1}], "promo_code": "WELCOME10"}),
                     "responses": {"201": resp("Замовлення створено", S("Order"), order_example),
                                   "404": NOT_FOUND, "422": INVALID,
                                   "409": err("Не вистачає товару", 409, "Недостатньо товару «Капучино» на складі",
                                              {"product_id": 2, "available": 3, "requested": 5})}},
        },
        "/orders/{order_id}": {
            "parameters": [path_param("order_id", "ID замовлення", 1)],
            "get": {"tags": ["Замовлення"], "summary": "Отримати замовлення", "security": KEY,
                    "responses": {"200": resp("Замовлення", S("Order"), order_example),
                                  "401": UNAUTH, "403": FORBIDDEN,
                                  "404": err("Не знайдено", 404, "Замовлення 999 не знайдено")}}},
        "/orders/{order_id}/status": {
            "parameters": [path_param("order_id", "ID замовлення", 1)],
            "patch": {"tags": ["Замовлення"], "summary": "Змінити статус замовлення", "security": KEY,
                      "description": "Скасування повертає товари на склад.",
                      "requestBody": body({"type": "object", "required": ["status"],
                                           "properties": {"status": S("OrderStatus")}},
                                          {"status": "shipped"}),
                      "responses": {"200": resp("Оновлене замовлення", S("Order"), order_example),
                                    "401": UNAUTH, "403": FORBIDDEN,
                                    "404": err("Не знайдено", 404, "Замовлення 999 не знайдено"),
                                    "409": err("Не вистачає товару для відновлення", 409,
                                               "Не можна відновити замовлення: товару не вистачає на складі."),
                                    "422": err("Невідомий статус", 422, "Помилка валідації",
                                               {"status": "одне з: new, processing, shipped, completed, cancelled"})}}},
        "/feedback": {
            "get": {"tags": ["Відгуки"], "summary": "Список відгуків", "parameters": page_params,
                    "responses": {"200": listing(S("Feedback"), feedback_example)}},
            "post": {"tags": ["Відгуки"], "summary": "Залишити відгук",
                     "requestBody": body(S("FeedbackInput"), {
                         "name": "Олена", "email": "olena@example.com",
                         "message": "Дуже смачна кава!", "rating": 5}),
                     "responses": {"201": resp("Відгук збережено", S("Feedback"), feedback_example),
                                   "422": err("Помилка валідації", 422, "Помилка валідації",
                                              {"rating": "ціле число від 1 до 5"})}}},
    }

    if v2:
        paths["/products/{product_id}"]["patch"] = {
            "tags": ["Товари"], "summary": "Часткове оновлення товару (лише v2)", "security": KEY,
            "description": "Змінюються лише передані поля.",
            "requestBody": body(S("ProductInput"), {"price": 90, "stock": 25}),
            "responses": {"200": resp("Оновлений товар", S("Product"), product_example),
                          "401": UNAUTH, "403": FORBIDDEN, "404": NOT_FOUND, "422": INVALID}}
        paths["/promo/{code}"] = {
            "parameters": [path_param("code", "Промокод", "WELCOME10")],
            "get": {"tags": ["Промокоди"], "summary": "Перевірити промокод (лише v2)",
                    "responses": {"200": resp("Промокод чинний", S("Promo"),
                                              {"code": "WELCOME10", "discount_percent": 10}),
                                  "404": err("Немає такого промокоду", 404, "Промокод не знайдено або вимкнений")}}}

    product_props = {
        "id": {"type": "integer", "example": 2},
        "name": {"type": "string", "example": "Капучино"},
        "description": {"type": "string", "example": "Еспресо з молочною пінкою"},
        "price": {"type": "number", "example": 75.0},
        "stock": {"type": "integer", "example": 100},
    }
    if v2:
        product_props["in_stock"] = {"type": "boolean", "example": True}
        product_props["category"] = {"type": "object", "nullable": True, "properties": {
            "id": {"type": "integer"}, "name": {"type": "string"}}}
    else:
        product_props["category_id"] = {"type": "integer", "nullable": True, "example": 1}
        product_props["category"] = {"type": "string", "nullable": True, "example": "Кава"}

    schemas = {
        "Product": {"type": "object", "properties": product_props},
        "ProductInput": {"type": "object", "required": [] if v2 else ["name", "price"], "properties": {
            "name": {"type": "string", "minLength": 1, "maxLength": 100},
            "description": {"type": "string", "maxLength": 500},
            "price": {"type": "number", "minimum": 0},
            "stock": {"type": "integer", "minimum": 0, "default": 0},
            "category_id": {"type": "integer", "nullable": True}},
            "description": "Для POST і PUT обов'язкові name та price" + (
                "; для PATCH (v2) - будь-яка підмножина полів" if v2 else "")},
        "Category": {"type": "object", "properties": {"id": {"type": "integer"},
                     "name": {"type": "string"}, "products_count": {"type": "integer"}}},
        "OrderStatus": {"type": "string", "enum": ["new", "processing", "shipped", "completed", "cancelled"]},
        "Order": {"type": "object", "properties": {
            "id": {"type": "integer"}, "status": S("OrderStatus"), "created_at": {"type": "string"},
            "promo_code": {"type": "string", "nullable": True}, "discount": {"type": "number"},
            "total": {"type": "number"},
            "customer": {"type": "object", "properties": {
                "id": {"type": "integer"}, "name": {"type": "string"}, "email": {"type": "string"},
                "phone": {"type": "string"}, "address": {"type": "string"}}},
            "items": {"type": "array", "items": {"type": "object", "properties": {
                "product_id": {"type": "integer"}, "name": {"type": "string"},
                "quantity": {"type": "integer"}, "price": {"type": "number"}}}}}},
        "OrderInput": {"type": "object", "required": ["customer", "items"], "properties": {
            "customer": {"type": "object", "required": ["name"], "properties": {
                "name": {"type": "string"}, "email": {"type": "string"},
                "phone": {"type": "string"}, "address": {"type": "string"}}},
            "items": {"type": "array", "minItems": 1, "items": {
                "type": "object", "required": ["product_id", "quantity"], "properties": {
                    "product_id": {"type": "integer"}, "quantity": {"type": "integer", "minimum": 1}}}},
            "promo_code": {"type": "string"}}},
        "Feedback": {"type": "object", "properties": {
            "id": {"type": "integer"}, "name": {"type": "string"}, "email": {"type": "string", "nullable": True},
            "message": {"type": "string"}, "rating": {"type": "integer"}, "created_at": {"type": "string"}}},
        "FeedbackInput": {"type": "object", "required": ["name", "message"], "properties": {
            "name": {"type": "string", "maxLength": 100}, "email": {"type": "string"},
            "message": {"type": "string", "maxLength": 1000},
            "rating": {"type": "integer", "minimum": 1, "maximum": 5, "default": 5}}},
        "Promo": {"type": "object", "properties": {"code": {"type": "string"},
                                                    "discount_percent": {"type": "integer"}}},
        "PageMeta": {"type": "object", "properties": {"page": {"type": "integer"},
                     "per_page": {"type": "integer"}, "total": {"type": "integer"},
                     "pages": {"type": "integer"}}},
        "Error": {"type": "object", "properties": {"error": {"type": "object", "properties": {
            "status": {"type": "integer"}, "message": {"type": "string"},
            "details": {"type": "object", "additionalProperties": {"type": "string"}}}}}},
    }

    return {
        "openapi": "3.0.3",
        "info": {
            "title": f"API магазину «Кав'ярня» (v{version})",
            "version": f"{version}.0",
            "description": (
                "REST API навчального інтернет-магазину. Дані у форматі JSON.\n\n"
                "**Авторизація.** Endpoint-и з замком потребують заголовок `X-API-Key` "
                "(у навчальному проєкті за замовчуванням `dev-api-key`). Кнопка Authorize "
                "вгорі сторінки підставляє його у всі запити.\n\n"
                "**Помилки** завжди мають вигляд `{\"error\": {\"status\", \"message\", \"details\"}}`."
                + ("\n\n**Що нового у v2:** пагінація списків (`page`, `per_page`), PATCH для "
                   "товарів, `GET /promo/{code}`, категорія товару як вкладений об'єкт."
                   if v2 else "\n\nДив. також v2: `/api/v2` (пагінація, PATCH, промокоди).")),
        },
        "servers": [{"url": f"/api/v{version}"}],
        "tags": [{"name": "Товари"}, {"name": "Категорії"}, {"name": "Замовлення"},
                 {"name": "Відгуки"}] + ([{"name": "Промокоди"}] if v2 else []),
        "paths": paths,
        "components": {
            "securitySchemes": {"ApiKey": {"type": "apiKey", "in": "header", "name": "X-API-Key"}},
            "schemas": schemas,
        },
    }
