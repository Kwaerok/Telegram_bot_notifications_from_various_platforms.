# Telegram-бот уведомлений о новом контенте

Следит за YouTube-каналами, Twitch-стримерами и RSS-лентами и присылает новые записи в Telegram.
Работает бесплатно на GitHub Actions: проверка каждые 10 минут, состояние хранится в этом же
репозитории (`seen.json`), отдельный сервер не нужен.

---

## Содержание

- [Что было сломано](#что-было-сломано)
- [Быстрый старт (5 шагов)](#быстрый-старт-5-шагов)
- [Секреты репозитория](#секреты-репозитория)
- [Добавление источников](#добавление-источников)
- [Формат config.json](#формат-configjson)
- [Локальный запуск](#локальный-запуск)
- [Как устроен workflow](#как-устроен-workflow)
- [Проверки и тесты](#проверки-и-тесты)
- [Частые проблемы](#частые-проблемы)
- [Безопасность](#безопасность)
- [Структура репозитория](#структура-репозитория)

---

## Что было сломано

Каждый прогон завершался за пару секунд ещё до старта задач: у workflow был статус
`startup_failure` (при `workflow_dispatch`) или `failure`, но с **нулём job'ов** — то есть
падал сам файл `.github/workflows/notifier.yml`, а не Python-код.

Причины и исправления:

| Было | Почему падало | Стало |
| --- | --- | --- |
| `TELEGRAM_BOT_TOKEN: ${{ AAFtDLZOBbv5qAYDnZc9E1A5RiQ_41gpsr0 }}` | Внутри `${{ }}` — не переменная и не контекст; GitHub не смог разобрать выражение | `${{ secrets.TELEGRAM_BOT_TOKEN }}` |
| `TELEGRAM_CHAT_ID: ${{ 9272262849 }}` | Число в выражении не влезает в 32-битный integer — ошибка разбора выражения | `${{ secrets.TELEGRAM_CHAT_ID }}` |
| Хвост шага «Сохранить seen.json»: лишние `git pull` / `sleep 5` / второй `done` | `bash` падал на непарном `done`, из-за чего шаг завершался ошибкой | Скрипт переписан, push с 3 попытками |
| Токен бота лежал в открытом виде в публичном репозитории | Любой мог писать от имени бота | Токен только в секретах, в репозитории — `.env.example` |

Проверить файл workflow перед пушем теперь можно так (то же самое делает CI-workflow):

```bash
docker run --rm -v "$PWD:/repo" -w /repo rhysd/actionlint:latest -no-color -shellcheck= -pyflakes=
```

Важно: токен, который был опубликован, нужно перевыпустить — см. раздел
[Безопасность](#безопасность).

---

## Быстрый старт (5 шагов)

### 1. Получить токен бота

В Telegram: [@BotFather](https://t.me/BotFather) → `/newbot` (или `/token`, если бот уже есть).
Токен выглядит как `123456789:AAH...` — это одна строка без кавычек и пробелов.

### 2. Узнать chat_id

1. Напишите своему боту любое сообщение (иначе он не сможет первым начать диалог).
2. Откройте `https://api.telegram.org/bot<ТОКЕН>/getUpdates`.
3. Возьмите `result[0].message.chat.id` — это и есть chat_id.
   Для групп и каналов он отрицательный (`-100...`); бота нужно добавить в чат.

### 3. Добавить секреты в GitHub

Репозиторий → **Settings** → **Secrets and variables** → **Actions** → **New repository secret**:

| Имя | Обязательно | Значение |
| --- | --- | --- |
| `TELEGRAM_BOT_TOKEN` | да | токен из шага 1 |
| `TELEGRAM_CHAT_ID` | да | chat_id из шага 2 |
| `TWITCH_CLIENT_ID` | нет | Client ID приложения Twitch |
| `TWITCH_CLIENT_SECRET` | нет | Client Secret приложения Twitch |

Без пары `TWITCH_*` приложение работает, но Twitch-источники пропускаются
(в логе будет предупреждение).

### 4. Включить Actions и проверить

1. Вкладка **Actions** → если workflow'ы отключены, нажмите **I understand my workflows, go ahead and enable them**.
2. Выберите **Content notifier** → **Run workflow** → поставьте `dry_run = true` → **Run workflow**.
3. В логе шага «Проверить источники (dry-run)» будут видны сообщения, которые бот отправил бы.
4. Повторите запуск с `dry_run = false` — теперь сообщения придут в Telegram.

Дальше всё идёт само: cron `*/10 * * * *` (каждые 10 минут).

### 5. (Необязательно) Добавить свои источники

Через файл `config.json` (см. ниже) или прямо в Telegram: `/start` → **➕ Добавить** →
прислать ссылку. Бот запишет источник в `config.json`, а workflow закоммитит изменение.

---

## Секреты репозитория

Код читает настройки из переменных окружения, а `notifier.py` дополнительно умеет
подхватывать `.env` (локально). Значения из окружения всегда важнее `.env`.

```bash
TELEGRAM_BOT_TOKEN=123456789:AAH...
TELEGRAM_CHAT_ID=123456789
TWITCH_CLIENT_ID=...          # необязательно
TWITCH_CLIENT_SECRET=...      # необязательно
```

Проверить, что всё на месте, ничего не отправляя:

```bash
python notifier.py --self-check
```

Команда печатает количество источников, проверяет формат токена и chat_id и возвращает
код `2`, если чего-то не хватает. В Actions она выполняется первым шагом — поэтому
вместо непонятного падения вы увидите конкретную красную строку с причиной.

---

## Добавление источников

| Платформа | Что нужно | Пример |
| --- | --- | --- |
| YouTube | `channel_id` вида `UC...` (22 символа) | `https://www.youtube.com/channel/UC_x5XG1OV2P6uZZ5FSM9Ttw` |
| Twitch | `login` (ник в нижнем регистре) | `https://twitch.tv/nix` |
| RSS | прямая ссылка на ленту | `https://lenta.ru/rss/news` |

Через Telegram-бота можно прислать и `@handle` — бот сам найдёт `channel_id` канала.

`channel_id` для YouTube — не `@handle`. Если не хочется искать: откройте канал, «Просмотр
исходного кода страницы» (Ctrl+U), поиск по `"channelId"`.

---

## Формат config.json

```json
{
  "telegram": {
    "chat_id": ""
  },
  "settings": {
    "interval_minutes": 10,
    "max_messages_per_run": 20,
    "first_run_silent": true,
    "max_age_days": 7,
    "request_timeout": 20,
    "notify_stream_end": true
  },
  "youtube": [
    { "name": "Название канала", "channel_id": "UCxxxxxxxxxxxxxxxxxxxxxx" }
  ],
  "twitch": [
    { "name": "Ник стримера", "login": "nickname" }
  ],
  "rss": [
    { "name": "Название сайта", "url": "https://example.com/rss.xml" }
  ]
}
```

Готовый шаблон — `config.example.json`.

| Поле | Смысл |
| --- | --- |
| `telegram.chat_id` | chat_id, если не хотите держать его в секретах (секрет важнее) |
| `settings.interval_minutes` | интервал проверки в режиме `--loop` (в Actions расписание задаёт cron) |
| `settings.max_messages_per_run` | максимум сообщений за один прогон, остальное придёт в следующий |
| `settings.first_run_silent` | `true` — при первом запуске источника только запомнить записи, не присылая их |
| `settings.max_age_days` | записи старше N дней игнорируются (`0` — без ограничения) |
| `settings.request_timeout` | таймаут HTTP-запроса, секунды |
| `settings.notify_stream_end` | присылать сообщение «Стрим закончился» |

---

## Локальный запуск

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux / macOS
source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env      # Windows: copy .env.example .env
# заполните .env

python notifier.py --self-check     # проверка настроек
python notifier.py --dry-run        # показать сообщения, ничего не отправляя
python notifier.py --test-telegram  # проверить связку с Telegram
python notifier.py                  # один прогон
python notifier.py --loop           # постоянно, с командами бота
```

Полезные флаги: `--config путь/к/config.json`, `--verbose`, `--version`, `--help`.

---

## Как устроен workflow

`.github/workflows/notifier.yml`:

1. `actions/checkout` с полной историей (нужна для `.keepalive`).
2. `actions/setup-python` 3.12 с кешем pip.
3. `pip install -r requirements.txt`.
4. `python notifier.py --self-check` — быстрая проверка секретов и `config.json`.
5. `python notifier.py` — проверка источников и отправка (или `--dry-run` при ручном запуске).
6. Коммит `seen.json` / `config.json` / `.keepalive` обратно в репозиторий.

Почему так:

- `permissions: contents: write` — иначе `git push` из Actions получит 403.
- `concurrency: content-notifier` — два прогона не будут одновременно писать состояние.
- Коммит состояния идёт с `[skip ci]`, чтобы не запускать CI на каждый служебный коммит.
- `.keepalive` обновляется раз в 45 дней: GitHub отключает cron после 60 дней без
  активности в репозитории.
- `timeout-minutes: 10` — зависший прогон не съест лимиты.

---

## Проверки и тесты

```bash
python -m compileall -q notifier.py tests
python -m unittest discover -s tests -v
```

Тесты не ходят в сеть: проверяются разбор конфига, дедупликация, восстановление
битого `seen.json`, формат сообщений, валидация секретов и CLI.

Workflow `.github/workflows/ci.yml` запускает это же плюс `actionlint` на push/PR —
именно он ловит ошибки в YAML до того, как они превратятся в `startup_failure`.

---

## Частые проблемы

| Симптом | Причина | Что делать |
| --- | --- | --- |
| Прогон падает за секунды, job'ов нет: `startup_failure` | Ошибка в YAML/выражениях workflow | `actionlint` (см. выше), не писать `${{ секрет }}` напрямую |
| Шаг «Проверить настройки» красный | Нет `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` или они неверного формата | Добавить секреты, перезапустить |
| `Telegram: ошибка 401` | Токен неверный или отозван | `/token` у @BotFather, обновить секрет |
| `Telegram: ошибка 400 ... chat not found` | Бот не начинал диалог или chat_id не тот | Написать боту, взять chat_id из `getUpdates` |
| `Telegram: ошибка 403 ... bot was blocked` | Бот заблокирован пользователем | Разблокировать бота |
| `Twitch пропущен: не заданы TWITCH_CLIENT_ID / TWITCH_CLIENT_SECRET` | Нет ключей Twitch | Добавить секреты или убрать Twitch-источники |
| `Не удалось отправить состояние в репозиторий` / 403 на push | Workflow без прав на запись | Settings → Actions → General → Workflow permissions → **Read and write permissions** |
| Первый прогон ничего не прислал | `first_run_silent: true` | Это нормально: записи запомнились, уведомления пойдут со следующего нового |
| Cron срабатывает не ровно каждые 10 минут | Очередь GitHub Actions | Нормально, задержка до 10–20 минут |
| `python notifier.py` локально: «Не заданы TELEGRAM_BOT_TOKEN...» | Нет `.env` или переменных окружения | `cp .env.example .env`, заполнить |

Отдельно про имя репозитория: оно заканчивается точкой
(`Telegram_bot_notifications_from_various_platforms.`). На Windows `git clone` такого
имени может ругаться, поэтому клонируйте с явным именем папки:

```bash
git clone https://github.com/Kwaerok/Telegram_bot_notifications_from_various_platforms..git notifier
```

---

## Безопасность

- Токен бота раньше был опубликован в открытом `notifier.yml`. Даже после исправления он
  остаётся в истории git, поэтому:
  1. В @BotFather выполните `/revoke` (или `/token` → **Revoke current token**).
  2. Новый токен добавьте только в **секреты** репозитория, не в файлы.
  3. Старые значения из истории уберите (`git filter-repo`) или пересоздайте репозиторий.
- `.env` и `seen.json.broken` в `.gitignore` — в репозиторий они не попадут.
- Секреты в логах Actions маскируются, но не печатайте их самостоятельно.

---

## Структура репозитория

```text
.github/workflows/notifier.yml   # основной workflow: cron + ручной запуск
.github/workflows/ci.yml         # линтер workflow'ов, компиляция и тесты
notifier.py                      # весь код: источники, Telegram, config, seen.json
tests/test_notifier.py           # unit-тесты без сети
config.json                      # ваши источники (коммитится)
config.example.json              # шаблон
.env.example                     # шаблон локальных переменных
requirements.txt                 # requests + feedparser
seen.json                        # что уже отправлено (обновляется workflow'ом)
```
