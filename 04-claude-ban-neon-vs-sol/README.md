# Забанили Claude? Тест GPT-6.2 Sol vs Gemini 4 Neon на 4 реальных задачах

Все исходники, ТЗ, грязная таблица продаж `raw_sales_2026.csv`, эталонные расчёты `dataset_truth.json` и готовые HTML-артефакты (все версии `v1`, `v2`, `v3`) из выпуска YouTube-канала **«Кабинет Гэндо»**.

- **Канал YouTube:** [youtube.com/@gendocabinet](https://www.youtube.com/@gendocabinet)
- **Telegram:** [t.me/gendocabinet](https://t.me/gendocabinet)

| GPT-6.2 Sol (`v2`, игра «ЯДРО РИКОШЕТА») | Gemini 4 Neon (`v3`, тепловая карта CSV) |
|---|---|
| ![Sol игра](previews/r4_game_sol_v2_action.png) | ![Neon CSV](previews/r3_excel_neon_v3_charts.png) |

## Условия теста

- **Участники:** **GPT-6.2 Sol** (Codex) и **Gemini 4 Neon** (Antigravity), обе модели в массовом тарифе `$20/мес`.
- **Одинаковые исходники:** общие ТЗ в `briefs/`, 3 общие студийные фотографии кофе в `briefs/assets/`, сырая простыня заметок `briefs/raw_pitch_notes.txt` и грязный CSV `briefs/raw_sales_2026.csv` (860 строк, 34 дубля, 6 пустых строк, 820 уникальных заказов).
- **Итеративный протокол:** первую версию (`v1`) каждая модель собирала вслепую без доступа к папке соперника и эталону `dataset_truth.json`. Дальше я открывал сборку в Chrome `1920×1080`, проверял глазами и через консоль браузера (0 ошибок), давал предметные правки заказчика и доводил до продакшн-уровня (`v2` / `v3`).

## Итоги по 4 раундам (счёт `GPT-6.2 Sol 3 : 1 Gemini 4 Neon`)

| Раунд | Задача | GPT-6.2 Sol | Gemini 4 Neon | Победитель |
|---|---|---|---|---|
| **1** | Лендинг обжарщика кофе «ТЕРРА» | [`v1`](r1_landing/sol/v1/index.html) → **[`v2`](r1_landing/sol/v2/index.html)** (2 шага) | [`v1`](r1_landing/neon/v1/index.html) → [`v2`](r1_landing/neon/v2/index.html) → **[`v3`](r1_landing/neon/v3/index.html)** (3 шага) | **GPT-6.2 Sol** |
| **2** | КП-презентация на 8 слайдов «КОНТУР × Хлеб & Соль» | [`v1`](r2_pitch/sol/v1/index.html) → **[`v2`](r2_pitch/sol/v2/index.html)** (2 шага) | [`v1`](r2_pitch/neon/v1/index.html) → [`v2`](r2_pitch/neon/v2/index.html) → **[`v3`](r2_pitch/neon/v3/index.html)** (3 шага) | **GPT-6.2 Sol** |
| **3** | Грязный Excel (860 строк) → дашборд «Северная Лавка» | [`v1`](r3_excel/sol/v1/index.html) (ошибка по Екб) → **[`v2`](r3_excel/sol/v2/index.html)** (2 шага) | [`v1`](r3_excel/neon/v1/index.html) (нашла 3 дыры сразу) → [`v2`](r3_excel/neon/v2/index.html) → **[`v3`](r3_excel/neon/v3/index.html)** (3 шага) | **Gemini 4 Neon** |
| **4** | Браузерная аркада с физикой и звуком | [`v1`](r4_game/sol/v1/index.html) (EN) → **[`v2`](r4_game/sol/v2/index.html)** (2 шага) | [`v1`](r4_game/neon/v1/index.html) → [`v2`](r4_game/neon/v2/index.html) → **[`v3`](r4_game/neon/v3/index.html)** (3 шага) | **GPT-6.2 Sol** |

## Главный кейс теста: грязный CSV (`raw_sales_2026.csv`)

- **Сырые строки:** `860` → удалено `34` дубля и `6` пустых строк → **`820` уникальных заказов**.
- **Бумажный оборот:** `4 183 365 ₽` (`4 346 310 ₽` с дублями) → **Реальная выручка:** `3 488 385 ₽` → **Чистая прибыль:** `360 423 ₽` (`10,3%`).
- **3 денежные дыры:**
  1. Таргет VK (Холодный): **`−293 171 ₽`** (`37,4%` возвратов).
  2. Промокод `SALE35` на «Крупный декор»: **`−117 380 ₽`**.
  3. Екатеринбург строго с августа по ноябрь: **`−73 027 ₽`** (доставка выросла с `545 ₽` до `1 998 ₽`, в `3,7×`), тогда как остальные 8 месяцев дали **`+33 803 ₽`** (годовой итог города `−39 224 ₽`).

| GPT-6.2 Sol `v1` (ошибка: «Отключить Екатеринбург») | GPT-6.2 Sol `v2` (исправлено после 1 подсказки) |
|---|---|
| ![Sol Excel v1](previews/r3_excel_sol_v1_top.png) | ![Sol Excel v2](previews/r3_excel_sol_v2_top.png) |

## Как открыть артефакты локально

1. Скачай репозиторий (`Code → Download ZIP`) или клонируй его:
   ```bash
   git clone https://github.com/gendocabinet/lab.git
   ```
2. Открой любой `index.html` в папках `r1_landing/`, `r2_pitch/`, `r3_excel/` или `r4_game/` двойным кликом в браузере (все файлы автономные, сборка не требуется; для лендинга «ТЕРРА» сохрани папку `briefs/assets/` на месте, чтобы подгрузились общие фото кофе).
3. Полный протокол сравнения лежит в [`battle_summary.md`](battle_summary.md), а эталонные цифры таблицы в [`briefs/dataset_truth.json`](briefs/dataset_truth.json).
