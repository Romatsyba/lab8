# REST API «Кав'ярні»

Інтерактивна документація (Swagger UI) з прикладами та кнопкою **Try it out**:
**http://127.0.0.1:5000/api/docs** (перемикач версій v1 / v2 угорі).
Специфікація OpenAPI: `/api/v1/openapi.json`, `/api/v2/openapi.json`.

## Загальні правила

- Формат даних - JSON (`Content-Type: application/json`).
- Базові адреси: `/api/v1` і `/api/v2`.
- **Авторизація:** endpoint-и, які змінюють дані або показують замовлення, потребують заголовок
  `X-API-Key`. У навчальному проєкті ключ за замовчуванням `dev-api-key`
  (змінюється змінною середовища `API_KEY`).
- **Формат помилок** єдиний для всіх endpoint-ів:

```json
{"error": {"status": 422, "message": "Помилка валідації", "details": {"price": "число, не менше 0"}}}
```

| Код | Коли |
|-----|------|
| 200 / 201 / 204 | успіх / створено / видалено (без тіла) |
| 400 | зламаний JSON, некоректний параметр запиту (`page=abc`, `per_page=1000`) |
| 401 / 403 | немає API-ключа / хибний ключ |
| 404 | ресурс або шлях не знайдено |
| 405 | метод не підтримується (наприклад, PATCH у v1) |
| 409 | конфлікт: не вистачає товару на складі, товар є в замовленнях |
| 422 | помилка валідації (у `details` - по кожному полю) |

## Endpoint-и

🔒 - потрібен `X-API-Key`.

| Метод | Шлях | Опис | Версія |
|-------|------|------|--------|
| GET | `/products` | список товарів; параметри `q`, `category_id`, `min_price`, `max_price`, `sort` (`name`, `price`, `-price`, `id`) | v1, v2 |
| GET | `/products/{id}` | один товар | v1, v2 |
| POST | `/products` 🔒 | створити товар | v1, v2 |
| PUT | `/products/{id}` 🔒 | замінити товар | v1, v2 |
| PATCH | `/products/{id}` 🔒 | змінити лише передані поля | **v2** |
| DELETE | `/products/{id}` 🔒 | видалити (409, якщо є в замовленнях) | v1, v2 |
| GET | `/categories` | категорії з кількістю товарів | v1, v2 |
| GET | `/orders` 🔒 | список замовлень, фільтр `?status=` | v1, v2 |
| GET | `/orders/{id}` 🔒 | замовлення з позиціями та клієнтом | v1, v2 |
| POST | `/orders` | створити замовлення (зменшує склад, застосовує промокод) | v1, v2 |
| PATCH | `/orders/{id}/status` 🔒 | змінити статус (скасування повертає склад) | v1, v2 |
| GET | `/feedback` | відгуки | v1, v2 |
| POST | `/feedback` | залишити відгук | v1, v2 |
| GET | `/promo/{code}` | перевірити промокод | **v2** |

## Чим відрізняються версії

| | v1 | v2 |
|---|----|----|
| Списки | простий масив `[...]` | `{"data": [...], "meta": {"page", "per_page", "total", "pages"}}`, параметри `page`, `per_page` (1-100) |
| Товар | `"category_id": 1, "category": "Кава"` | `"category": {"id": 1, "name": "Кава"}`, `"in_stock": true` |
| Нові endpoint-и | - | `PATCH /products/{id}`, `GET /promo/{code}` |

## Приклади (curl)

Список товарів з пошуком:

```bash
curl "http://127.0.0.1:5000/api/v1/products?q=чай&sort=-price"
```

Створення товару:

```bash
curl -X POST http://127.0.0.1:5000/api/v1/products \
  -H "Content-Type: application/json" -H "X-API-Key: dev-api-key" \
  -d '{"name": "Мокачино", "price": 85.5, "stock": 40, "category_id": 1}'
```

Відповідь `201 Created`:

```json
{"id": 8, "name": "Мокачино", "description": "", "price": 85.5, "stock": 40, "category_id": 1, "category": "Кава"}
```

Створення замовлення з промокодом:

```bash
curl -X POST http://127.0.0.1:5000/api/v1/orders -H "Content-Type: application/json" \
  -d '{"customer": {"name": "Іван", "email": "ivan@example.com"},
       "items": [{"product_id": 2, "quantity": 2}], "promo_code": "WELCOME10"}'
```

Пагінація у v2 і часткове оновлення:

```bash
curl "http://127.0.0.1:5000/api/v2/products?page=2&per_page=3"
curl -X PATCH http://127.0.0.1:5000/api/v2/products/3 \
  -H "Content-Type: application/json" -H "X-API-Key: dev-api-key" -d '{"price": 90}'
```

Помилка валідації (`422`):

```bash
curl -X POST http://127.0.0.1:5000/api/v1/feedback -H "Content-Type: application/json" \
  -d '{"name": "Тест", "message": "Привіт", "rating": 9}'
# {"error": {"status": 422, "message": "Помилка валідації", "details": {"rating": "ціле число від 1 до 5"}}}
```

## Про бібліотеку flasgger

У завданні для документації рекомендовано `flasgger`. Тут специфікація OpenAPI 3 описана в
`openapi.py` безпосередньо, а відображає її той самий Swagger UI, який використовує flasgger.
Результат для читача документації однаковий: список endpoint-ів, схеми запитів і відповідей,
приклади та можливість виконати запит прямо зі сторінки.
