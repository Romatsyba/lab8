// Лабораторна 6: клієнтська частина, що працює з REST API з лабораторної 5.
// Ресурс, з яким працюємо: відгуки (/api/v1/feedback).
//   GET  - отримати список відгуків (відкритий endpoint)
//   POST - додати новий відгук (відкритий endpoint, дані перевіряються на сервері)

// ===================== НАЛАШТУВАННЯ =====================
// Сторінку віддає той самий Flask-сервер, що й API, тому достатньо відносної адреси.
// Якщо сторінку відкрито з іншого джерела (наприклад Live Server, порт 5500),
// додайте до адреси ?api=http://127.0.0.1:5000 - тоді працює CORS (див. api.py).
const API_BASE = new URLSearchParams(location.search).get("api") || "";
const API_URL = API_BASE + "/api/v1/feedback";

// ===================== ДОПОМІЖНІ ФУНКЦІЇ =====================
function showLoading(show) {
  document.getElementById("loading").classList.toggle("show", show);
}

let messageTimer = null;
function showMessage(text, type) {
  const box = document.getElementById("message");
  box.textContent = text;
  box.className = "show " + type; // type: success | error
  clearTimeout(messageTimer);
  // повідомлення про успіх зникає саме, помилка лишається, поки користувач не виправить дані
  if (type === "success") {
    messageTimer = setTimeout(() => { box.className = ""; }, 4000);
  }
}

// Формує зрозумілий текст помилки з відповіді сервера.
// Формат помилок API: {"error": {"status", "message", "details"?}}
async function getErrorText(response) {
  try {
    const body = await response.json();
    const err = body.error || {};
    let text = err.message || "Помилка " + response.status;
    if (err.details) {
      // details - це об'єкт {поле: опис проблеми}
      text += ": " + Object.entries(err.details).map(([f, d]) => f + " - " + d).join("; ");
    }
    return text;
  } catch {
    // відповідь не JSON (наприклад, сервер повернув HTML-сторінку)
    return "Помилка сервера (код " + response.status + ")";
  }
}

// Обгортка над fetch: перевіряє response.ok, бо fetch сам не вважає 4xx/5xx помилкою
async function request(url, options) {
  let response;
  try {
    response = await fetch(url, options);
  } catch {
    // сюди потрапляємо, коли сервера немає взагалі (не запущений, немає мережі)
    throw new Error("Не вдалося зв'язатися із сервером. Перевірте, що API запущено.");
  }
  if (!response.ok) {
    throw new Error(await getErrorText(response));
  }
  return response.json();
}

// ===================== РОБОТА З API =====================
async function loadData() {
  try {
    showLoading(true);
    const data = await request(API_URL);
    displayData(data);
  } catch (error) {
    showMessage("❌ " + error.message, "error");
    console.error("Помилка завантаження:", error);
  } finally {
    showLoading(false); // виконається і при успіху, і при помилці
  }
}

async function addItem(itemData) {
  try {
    showLoading(true);
    await request(API_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(itemData),
    });
    showMessage("✅ Відгук успішно додано!", "success");
    await loadData(); // оновлюємо список, щоб новий запис з'явився одразу
    return true;
  } catch (error) {
    showMessage("❌ " + error.message, "error");
    console.error("Помилка додавання:", error);
    return false;
  } finally {
    showLoading(false);
  }
}

// ===================== ВІДОБРАЖЕННЯ ДАНИХ =====================
function displayData(items) {
  const container = document.getElementById("dataList");
  container.innerHTML = "";

  if (!items || items.length === 0) {
    container.innerHTML = '<div class="empty-state">📭 Відгуків поки немає. Будьте першим!</div>';
    return;
  }

  items.forEach((item) => {
    const card = document.createElement("div");
    card.className = "item";

    // Дані користувача вставляємо через textContent, а не innerHTML:
    // так введений текст не може виконатися як HTML/JS (захист від XSS)
    const title = document.createElement("strong");
    title.textContent = item.name + "  " + "★".repeat(item.rating) + "☆".repeat(5 - item.rating);

    const text = document.createElement("p");
    text.textContent = item.message;

    const date = document.createElement("small");
    date.textContent = item.created_at;

    card.append(title, text, date);
    container.appendChild(card);
  });
}

// ===================== ОБРОБКА ФОРМИ =====================
document.getElementById("addForm").addEventListener("submit", async (event) => {
  event.preventDefault(); // не перезавантажувати сторінку

  const name = document.getElementById("name").value.trim();
  const email = document.getElementById("email").value.trim();
  const message = document.getElementById("text").value.trim();
  const rating = Number(document.getElementById("rating").value);

  // Перевірка на боці клієнта (сервер перевіряє ще раз - довіряти лише клієнту не можна)
  if (name.length === 0) {
    showMessage("❌ Вкажіть ім'я", "error");
    return;
  }
  if (message.length < 3) {
    showMessage("❌ Відгук має містити щонайменше 3 символи", "error");
    return;
  }
  if (email && !email.includes("@")) {
    showMessage("❌ Email виглядає некоректно", "error");
    return;
  }

  const itemData = { name, message, rating };
  if (email) itemData.email = email; // необов'язкове поле

  const ok = await addItem(itemData);
  if (ok) event.target.reset(); // форму очищаємо лише після успіху
});

// ===================== ІНІЦІАЛІЗАЦІЯ =====================
loadData();
