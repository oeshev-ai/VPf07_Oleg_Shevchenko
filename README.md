# CLI AI-агент

Консольный ассистент на Python с **function calling**. Модель сама решает, когда вызвать инструменты: поиск DuckDuckGo, погода, курсы криптовалют и фиата, файлы в песочнице, QR-коды, калькулятор.

Цикл агента написан вручную на OpenAI SDK — без LangChain, AutoGen и других агентных фреймворков. Провайдер LLM — любой OpenAI-совместимый (OpenAI, Polza.ai, прокси): переключается через `OPENAI_BASE_URL`.

## Возможности

- Диалог в REPL и one-shot запрос из командной строки
- История в `memory.json`, восстанавливается после перезапуска
- Инструменты вызываются моделью через JSON-схемы
- Файлы и QR только внутри каталога `workspace/`

## Установка

Python 3.11+.

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
# source .venv/bin/activate

pip install -e ".[dev]"
```

## Настройка `.env`

Скопируйте пример и заполните ключ:

```bash
copy .env.example .env
```

### OpenAI

```env
OPENAI_API_KEY=sk-...
OPENAI_BASE_URL=https://api.openai.com/v1
MODEL_NAME=gpt-4o-mini
MEMORY_PATH=memory.json
WORKSPACE_DIR=workspace
MAX_TOOL_ITERATIONS=8
CONTEXT_MAX_MESSAGES=40
LOG_LEVEL=INFO
```

### Polza.ai (или другой OpenAI-совместимый endpoint)

Код не меняется — только URL и имя модели из документации провайдера:

```env
OPENAI_API_KEY=ваш-ключ-провайдера
OPENAI_BASE_URL=https://api.polza.ai/v1
MODEL_NAME=имя-модели-провайдера
```

### aitunnel.ru

```env
OPENAI_API_KEY=ваш-ключ-aitunnel
OPENAI_BASE_URL=https://api.aitunnel.ru/v1
MODEL_NAME=имя-модели-провайдера
```

Секреты хранятся только в `.env` и не попадают в git.

## Запуск

Интерактивный REPL:

```bash
python -m agent
```

Приглашение `you>`. Перед финальным ответом тускло показываются вызовы инструментов, ответ рендерится как Markdown.

One-shot (память всё равно сохраняется):

```bash
python -m agent "Какая погода в Казани?"
```

### Команды REPL

| Команда | Действие |
|---------|----------|
| `/help` | справка |
| `/tools` | список инструментов |
| `/history [n]` | последние сообщения |
| `/reset` | очистить память (с подтверждением) |
| `/exit` | выход |

Ctrl+C прерывает текущий ввод, процесс не завершается. Ctrl+D или `/exit` — выход (история уже на диске после каждого ответа).

## Инструменты и примеры вопросов

| Инструмент | Пример |
|------------|--------|
| `get_weather` | Какая погода в Казани? |
| `get_crypto_price` | Сколько стоят BTC и ETH в долларах? |
| `web_search` + `write_file` | Найди, что такое MCP, и сохрани краткое резюме в notes.txt |
| `read_file` | Прочитай notes.txt и переведи на английский |
| `generate_qr` | Сделай QR-код для https://example.com |
| `get_fiat_rates` | Сколько рублей стоят 150 евро? |
| `list_files` | Какие файлы есть в workspace? |
| `calculate` | Посчитай 2+2*2 |

## Формат `memory.json`

```json
{
  "version": 1,
  "updated_at": "2026-12-05T12:00:00+00:00",
  "messages": [
    {"role": "system", "content": "..."},
    {"role": "user", "content": "..."},
    {"role": "assistant", "tool_calls": [{"id": "...", "type": "function", "function": {"name": "...", "arguments": "..."}}]},
    {"role": "tool", "tool_call_id": "...", "content": "..."},
    {"role": "assistant", "content": "..."}
  ]
}
```

Запись атомарная (`memory.json.tmp` → replace). Битый файл переименовывается в `memory.json.bak`, агент стартует с чистой историей. В контекст LLM уходит system-сообщение и последние `CONTEXT_MAX_MESSAGES` реплик, обрезка только по границе `user`.

## Тесты и линтер

Тесты не ходят в сеть и не требуют API-ключа (HTTP — `respx`, поиск — мок DDGS, LLM — фейковый клиент).

```bash
ruff check .
ruff format --check .
pytest --cov=agent
```

## Ограничения

- Бесплатные API (Open-Meteo, CoinGecko, open.er-api.com, DuckDuckGo) имеют rate limits: при 429 инструмент повторяет запрос один раз, затем возвращает ошибку модели.
- Файлы и QR доступны только внутри `WORKSPACE_DIR`. Пути с `..` и абсолютные отклоняются.
- Калькулятор разбирает выражение через `ast`, без `eval` произвольного кода.
- Без сети LLM и инструменты, которым нужен HTTP, вернут понятную ошибку; процесс не падает.
