# ТЗ для Cursor: CLI AI-агент с инструментами

## 1. Цель и рамки

Реализовать консольного AI-агента на Python, который через **function calling** сам решает, когда вызывать инструменты: поиск в DuckDuckGo, погода, курсы криптовалют, работа с файлами, курсы фиатных валют, генерация QR-кодов (+ опционально калькулятор). История диалога сохраняется в `memory.json` и восстанавливается при перезапуске.

**Жёсткие ограничения:**
- Python 3.11+, только OpenAI SDK (`openai`) — **без LangChain, AutoGen и прочих агентных фреймворков**. Цикл агента пишется вручную.
- Провайдер LLM — любой OpenAI-совместимый: OpenAI или Polza.ai (переключается через `OPENAI_BASE_URL` в `.env`, код при этом не меняется).
- Все секреты — только в `.env`, в репозиторий не попадают.
- Никаких заглушек и `TODO` — каждый инструмент реализован полностью.

## 2. Зависимости

Runtime: `openai>=1.60`, `ddgs>=9` (пакет переименован из `duckduckgo-search`, импорт `from ddgs import DDGS`), `httpx>=0.27`, `qrcode[pil]>=8`, `python-dotenv>=1.0`, `rich>=13`.

Dev: `pytest>=8`, `pytest-mock`, `respx>=0.21` (мок httpx), `pytest-cov`, `ruff>=0.8`.

Управление — `pyproject.toml` (PEP 621), установка `pip install -e ".[dev]"`.

## 3. Структура проекта

```
ai-agent/
├── agent/
│   ├── __init__.py
│   ├── __main__.py          # точка входа: python -m agent
│   ├── config.py            # загрузка .env, dataclass Settings
│   ├── llm.py               # фабрика OpenAI-клиента + retry-обёртка запросов
│   ├── core.py              # класс Agent, цикл function calling
│   ├── memory.py            # MemoryStore: load/save/trim memory.json
│   ├── cli.py               # REPL + one-shot режим
│   └── tools/
│       ├── __init__.py      # реестр: TOOL_SCHEMAS (list) + HANDLERS (dict), dispatch()
│       ├── web_search.py
│       ├── weather.py
│       ├── crypto.py
│       ├── fiat.py
│       ├── files.py
│       ├── qr.py
│       └── calculator.py    # опционально
├── workspace/               # песочница файлов и QR (.gitkeep, содержимое в .gitignore)
├── tests/                   # test_memory.py, test_files.py, test_tools.py, test_agent_loop.py, ...
├── .env.example
├── .gitignore               # .env, memory.json, workspace/*, __pycache__, .pytest_cache, .coverage
├── pyproject.toml
└── README.md
```

Каждый модуль инструментов экспортирует `SCHEMA: dict` (OpenAI tool schema) и функции-обработчики. `tools/__init__.py` собирает их в реестр **явно, без магии и декораторов**.

## 4. Конфигурация

`.env.example`:
```env
OPENAI_API_KEY=sk-...
OPENAI_BASE_URL=https://api.openai.com/v1   # для Polza.ai — его OpenAI-совместимый endpoint, см. доки провайдера
MODEL_NAME=gpt-4o-mini                       # имя модели в формате провайдера
MEMORY_PATH=memory.json
WORKSPACE_DIR=workspace
MAX_TOOL_ITERATIONS=8
CONTEXT_MAX_MESSAGES=40
LOG_LEVEL=INFO
```

`config.py`: dataclass `Settings`, загрузка через `python-dotenv`, валидация (пустой `OPENAI_API_KEY` → понятная ошибка при старте, а не traceback из SDK). Логирование через `logging`, **никаких `print` в библиотечном коде** (rich — только в `cli.py`).

## 5. Ядро агента (`core.py`)

Класс `Agent(settings, memory, client)`, метод `run(user_input: str) -> str`.

Алгоритм:
```python
messages = memory.load()          # при пустой истории — создать system prompt
messages.append({"role": "user", "content": user_input})

for _ in range(settings.max_tool_iterations):
    resp = chat_with_retry(client, model, messages_for_llm(messages), tools=TOOL_SCHEMAS)
    msg = resp.choices[0].message
    messages.append(msg.model_dump(exclude_none=True))
    if not msg.tool_calls:
        break
    for tc in msg.tool_calls:
        result = dispatch(tc.function.name, tc.function.arguments)  # всегда dict, ошибки внутри
        messages.append({"role": "tool", "tool_call_id": tc.id,
                         "content": json.dumps(result, ensure_ascii=False)[:8000]})
else:
    # лимит итераций: финальный запрос с tool_choice="none" и пометкой «дай финальный ответ»

memory.save(messages)
return messages[-1]["content"]
```

Требования:
- `dispatch()` **никогда не бросает исключение наружу**: неизвестный инструмент, невалидный JSON аргументов, любая ошибка хендлера → возврат `{"error": "<понятное описание>"}`, модель получает его и решает, что делать.
- Retry запросов к LLM (`llm.py`): 3 попытки, backoff 1/2/4 с на 429/5xx/timeout; на 401 — понятная ошибка про ключ/base_url без retry.
- System prompt (зафиксировать в коде, дата подставляется динамически):

> Ты — полезный AI-ассистент. Сегодня {текущая дата}. Отвечай на языке пользователя. Для актуальных данных (новости, погода, курсы) обязательно используй инструменты, не выдумывай факты. В ответах по результатам поиска указывай источники (URL). Файлы доступны только внутри песочницы workspace. Если инструмент вернул error — сообщи пользователю понятным языком или попробуй другой подход.

## 6. Память (`memory.py`, `memory.json`)

Формат файла:
```json
{
  "version": 1,
  "updated_at": "2026-12-05T12:00:00+00:00",
  "messages": [
    {"role": "system", "content": "..."},
    {"role": "user", "content": "..."},
    {"role": "assistant", "tool_calls": ["..."]},
    {"role": "tool", "tool_call_id": "...", "content": "..."},
    {"role": "assistant", "content": "..."}
  ]
}
```

- Хранятся **полные сообщения в формате OpenAI**, включая `tool_calls` и `role=tool`.
- Запись атомарная: `memory.json.tmp` → `os.replace`.
- Битый JSON при старте: переименовать в `memory.json.bak`, начать с чистой истории, warning в лог — **не падать**.
- Два уровня усечения: в файл — не более 1000 сообщений; в контекст LLM — system + последние `CONTEXT_MAX_MESSAGES`. Резать **только по границе сообщения `user`**, чтобы в контексте не оставалось «осиротевших» `tool`-сообщений без своего `assistant.tool_calls`.
- Публичные методы: `load()`, `save(messages)`, `reset()`, `messages_for_llm(messages)`.

## 7. Инструменты

Общий контракт: хендлер принимает типизированные аргументы, возвращает JSON-сериализуемый `dict`. Все HTTP-запросы через `httpx` с `timeout=10`, обработкой 429 (1 повтор с паузой) и сетевых ошибок. Формат схемы — как в примере:

```json
{
  "type": "function",
  "function": {
    "name": "web_search",
    "description": "Поиск в интернете через DuckDuckGo. Для актуальных новостей, фактов и данных, которых нет у модели.",
    "parameters": {
      "type": "object",
      "properties": {
        "query": {"type": "string", "description": "Поисковый запрос"},
        "max_results": {"type": "integer", "minimum": 1, "maximum": 10, "default": 5}
      },
      "required": ["query"],
      "additionalProperties": false
    }
  }
}
```

### 7.1 `web_search(query, max_results=5)`
- `DDGS().text(query, max_results=...)`.
- Возврат: `{"results": [{"title", "url", "snippet"}]}`. Пустая выдача → `{"results": [], "note": "ничего не найдено"}`.

### 7.2 `get_weather(city)`
- Open-Meteo, **без API-ключа**: геокодинг `https://geocoding-api.open-meteo.com/v1/search?name={city}&count=1&language=ru`, затем `https://api.open-meteo.com/v1/forecast?latitude=..&longitude=..&current=temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m&daily=temperature_2m_max,temperature_2m_min&timezone=auto&forecast_days=1`.
- Возврат: `{"city", "country", "temperature_c", "feels_like_c", "humidity_pct", "wind_kmh", "description", "today_min_c", "today_max_c"}`.
- WMO `weather_code` → русское описание (словарь: 0 — ясно, 1–3 — переменная облачность, 45/48 — туман, 51–67 — морось/дождь, 71–77 — снег, 80–82 — ливни, 95–99 — гроза).
- Город не найден → `{"error": "город не найден: ..."}`.

### 7.3 `get_crypto_price(coins: list[str], vs_currency="usd")`
- CoinGecko `GET /api/v3/simple/price?ids=..&vs_currencies=..&include_24hr_change=true` (без ключа).
- Статическая карта символов: `btc→bitcoin, eth→ethereum, sol→solana, ton→the-open-network, xrp→ripple, doge→dogecoin` и т.п. (≥10 монет). Неизвестный символ → фолбэк `GET /api/v3/search?query=..`, берём первый `id`; не нашли → error по конкретной монете, остальные возвращаем.
- Возврат: `{"vs_currency": "usd", "prices": {"bitcoin": {"price": 97000.1, "change_24h_pct": 2.3}}}`.

### 7.4 `get_fiat_rates(base="USD", targets=["EUR","RUB"])` *(доп. инструмент №1)*
- `GET https://open.er-api.com/v6/latest/{base}` (без ключа, содержит RUB).
- Возврат: `{"base", "rates": {"EUR": 0.92, "RUB": 92.5}, "updated_at"}`. Неизвестная валюта в `targets` — перечислить в `"unknown"`, не падать.

### 7.5 Файлы: `read_file(path)`, `write_file(path, content, mode="w")`, `list_files()`
- **Песочница**: все пути только относительно `WORKSPACE_DIR`. Проверка: `resolved.is_relative_to(base_resolved)`; абсолютные пути и `..` → `{"error": "доступ запрещён"}`.
- `write_file`: mode `w|a`, создавать родительские директории, лимит контента 1 МБ, UTF-8. Возврат `{"path", "bytes_written"}`.
- `read_file`: лимит чтения 256 КБ (обрезать + `"truncated": true`), файла нет → error. Возврат `{"path", "content"}`.
- `list_files`: относительные пути + размеры.

### 7.6 `generate_qr(text, filename="qr.png")` *(доп. инструмент №2)*
- Библиотека `qrcode`, PNG сохраняется **в песочницу** (те же проверки путей, расширение `.png` принудительно).
- Возврат: `{"path": "workspace/qr.png", "data": "<исходный текст>"}`. В CLI путь выводится пользователю.

### 7.7 `calculate(expression)` *(опционально, бонус)*
- Безопасный разбор через `ast` с whitelist узлов (`+ - * / // % **`, унарный минус, скобки, числа) и функций `sqrt, sin, cos, tan, log, log10, exp, abs, round, pi, e`. **Никакого `eval` произвольного кода.**
- `"2+2*2"` → `{"result": 6}`; `"__import__('os')"` → `{"error": "недопустимое выражение"}`.

## 8. CLI (`cli.py`, `python -m agent`)

- Без аргументов — интерактивный REPL (rich): приглашение `you>`, перед финальным ответом тускло показывать вызовы инструментов: `🔧 get_weather({"city": "Казань"})`. Финальный ответ — рендер Markdown.
- `python -m agent "вопрос"` — one-shot: один прогон, ответ в stdout, память всё равно сохраняется.
- Команды REPL: `/help`, `/tools` (список инструментов), `/history [n]`, `/reset` (очистить память с подтверждением), `/exit`.
- Ctrl+C — прервать текущий ввод, не убивать процесс; Ctrl+D / `/exit` — корректно сохранить память и выйти.

## 9. Тесты (pytest, **без реальных сетевых вызовов**)

Все HTTP — через `respx`, DDGS — через `pytest-mock`, LLM — фейковый клиент со скриптованными ответами. Файловые тесты — в `tmp_path`. Минимум 20 тестов, покрытие пакета `agent/` ≥ 80% (`pytest --cov=agent`).

Обязательные кейсы:
1. Memory: roundtrip с tool-сообщениями; атомарность; битый файл → `.bak` + чистый старт; усечение не оставляет осиротевших `tool`-сообщений и всегда сохраняет system.
2. Files: запись/чтение/append; `../evil` и абсолютный путь → отказ; усечение большого файла; list.
3. web_search: нормализация результатов, пустая выдача, исключение DDGS → error-dict.
4. weather: мок геокодинга+прогноза, неизвестный город, маппинг weather_code.
5. crypto: маппинг `btc→bitcoin`, фолбэк через search, 429 → повтор → error.
6. fiat: фильтрация targets, неизвестная валюта.
7. qr: PNG создан (magic bytes `\x89PNG`), попытка выхода из песочницы → отказ.
8. calculator: корректные выражения, отклонение `__import__`/`open`.
9. dispatch: неизвестный инструмент, невалидный JSON аргументов.
10. Agent loop (fake client): сценарий «tool_call → tool result → финальный текст» — порядок сообщений, сохранение памяти; сценарий достижения лимита итераций.

## 10. Качество кода

- `ruff check .` и `ruff format --check .` — без замечаний. Конфиг в pyproject: `line-length = 100`, `select = ["E","F","I","UP","B","SIM"]`.
- Type hints на всех публичных функциях, docstrings на модулях и инструментах.
- Функции короткие, одна ответственность; магические числа — в константы.

## 11. README.md

Описание, возможности, установка (`pip install -e ".[dev]"`), настройка `.env` (отдельно пример для OpenAI и для Polza.ai), запуск REPL и one-shot, список инструментов с примерами вопросов, описание формата `memory.json`, запуск тестов и линтера, раздел «Ограничения» (rate limits бесплатных API, песочница файлов).

## 12. Критерии приёмки (ручные сценарии с реальной сетью)

1. «Какая погода в Казани?» → вызов `get_weather`, ответ с температурой и описанием.
2. «Сколько стоят BTC и ETH в долларах?» → `get_crypto_price`, обе цены + изменение за 24ч.
3. «Найди в интернете, что такое <тема>, и сохрани краткое резюме в notes.txt» → цепочка `web_search → write_file`.
4. «Прочитай notes.txt и переведи на английский» → `read_file`.
5. «Сделай QR-код для https://example.com» → PNG в `workspace/`.
6. «Сколько рублей стоят 150 евро?» → `get_fiat_rates` + расчёт.
7. Перезапуск CLI → «О чём мы говорили в прошлый раз?» → агент помнит контекст из `memory.json`.
8. `/reset` → история очищена, файл пересоздан.
9. Отключить сеть → понятное сообщение об ошибке, процесс не падает.

**Definition of Done:** все сценарии выше проходят; `ruff check`, `ruff format --check`, `pytest --cov=agent` — зелёные; `.env`, `memory.json`, содержимое `workspace/` не в git.

## 13. План работ по этапам (для Cursor)

Каждый этап завершается прогоном `ruff check . && pytest -q` — всё зелёное, затем коммит.

1. **Каркас**: pyproject, структура, config, .env.example, .gitignore, логирование.
2. **Memory**: `memory.py` + тесты (п. 9.1).
3. **Инструменты по одному**: files → weather → crypto → fiat → web_search → qr → calculator; каждый сразу с тестами и регистрацией в реестре.
4. **Ядро**: `llm.py`, `core.py`, dispatch + тесты цикла на фейковом клиенте.
5. **CLI**: REPL, one-shot, команды, rich-вывод.
6. **Финал**: README, добор покрытия до 80%, прогон всех проверок, самопроверка по разделу 12.

## 14. Правила для Cursor

- Реализуй строго по этому ТЗ, не добавляй лишних зависимостей и фреймворков.
- Не оставляй заглушки, `pass`, `TODO` — только рабочий код.
- Не выдумывай API: используй только endpoint'ы, указанные в ТЗ.
- Тесты не должны ходить в сеть и не должны зависеть от наличия API-ключа.
- После каждого этапа запускай линтер и тесты и показывай результат.
