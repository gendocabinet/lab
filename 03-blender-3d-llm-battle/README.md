# Claude vs GPT vs Gemini в 3D: тест в Blender 4.5 LTS

Исходники, финальные `.blend`-сцены, промпты и раннер автопрогона из выпуска YouTube-канала **«Кабинет Гэндо»**.

- **Канал YouTube:** [youtube.com/@gendocabinet](https://www.youtube.com/@gendocabinet)
- **Telegram:** [t.me/gendocabinet](https://t.me/gendocabinet)

![Сравнение всех трёх финальных комнат](previews/comparison_all_three.png)

## Условия теста

- **Движок:** Blender `4.5.17 LTS` в headless-режиме (Cycles CPU + OpenImageDenoise, `1280×720`).
- **Ограничения:** пустая сцена, 0 готовых 3D-моделей, 0 внешних текстур и 0 ручных правок. Всё строится одним Python-скриптом (`bpy`).
- **Два шага:** сначала каждая модель собирает 3D-гостиную вслепую по координатам, затем получает свой готовый рендер и лист с 4 ракурсами (камера, изометрия 3/4, вид сверху, сетка) и делает одну правку.
- **Общий бюджет эксперимента:** `$4.88` за 8 запросов через OpenRouter API.

## Главный контраст: Gemini 4 Neon ДО и ПОСЛЕ одной правки

| Вслепую (до показа рендера) | После 1 взгляда на свой рендер (`4 мин 40 с`, `$0.59`) |
|---|---|
| ![Gemini до](previews/gemini_round1_blind.png) | ![Gemini после](previews/gemini_round2_vision.png) |

## Итоговые цифры по моделям

| Модель | Финальная сцена | Код | Полигоны | Строк Python | Расход (все прогоны) |
|---|---|---|---|---|---|
| **GPT-6.2 Sol** | [`scene.blend`](scenes/gpt-6.2-sol/scene.blend) | [`scene.py`](scenes/gpt-6.2-sol/scene.py) | `151 514` | `848` | `$0.48` (2 запроса) |
| **Claude Opus 5.5** | [`scene.blend`](scenes/claude-opus-5.5/scene.blend) | [`scene.py`](scenes/claude-opus-5.5/scene.py) | `41 092` | `922` | `$2.87` (3 запроса) |
| **Gemini 4 Neon** | [`scene.blend`](scenes/gemini-4-neon/scene.blend) | [`scene.py`](scenes/gemini-4-neon/scene.py) | `20 600` | `1 422` | `$1.53` (3 запроса) |

## Что лежит в папке

- `scenes/`: финальные `.blend`-файлы (открываются напрямую в Blender 4.5 LTS) и исходные `scene.py` каждой модели.
- `prompts/`: точные [`prompt.md`](prompts/prompt.md) и [`system_prompt.md`](prompts/system_prompt.md), которые получали все три модели.
- `runner/`: скрипты автопрогона (`blender_battle_runner.py` и `blender_harness.py`) для запуска моделей через OpenRouter, снятия метрик и рендера 4 ракурсов и 360-градусного облёта.
- `previews/`: финальные рендеры всех трёх комнат и сравнение Gemini ДО и ПОСЛЕ.

## Как открыть сцену или повторить запуск

1. **Просто покрутить комнаты:** скачай любой `scene.blend` из `scenes/` и открой в [Blender 4.5 LTS](https://www.blender.org/download/lts/4-5/).
2. **Запустить только рендер своего Python-скрипта через harness:**
   ```bash
   blender --background --factory-startup --disable-autoexec --offline-mode \
     --python runner/pipeline/blender_harness.py -- \
     --script scenes/gpt-6.2-sol/scene.py \
     --output ./out_gpt
   ```
3. **Запустить полный баттл через OpenRouter API:**
   ```bash
   cd runner
   pip install -r requirements.txt
   # Укажи ключ в .env: OPENROUTER_BENCHMARK_API_KEY=sk-or-...
   python pipeline/blender_battle_runner.py --help
   ```
