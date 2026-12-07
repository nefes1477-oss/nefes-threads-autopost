# Nefes Noir: автопостинг в Threads

- `queue.json`: очередь постов (время по Варшаве, текст, фото)
- `photos/`: фото для постов
- `published.json`: что уже опубликовано
- Публикация: GitHub Actions каждый час (`.github/workflows/publish.yml`)
- Продление токена: каждый понедельник (`.github/workflows/refresh-token.yml`)
- Настройка: `SETUP_RU.md`

Токены хранятся только в Settings → Secrets (`THREADS_TOKEN`, `GH_PAT`), в файлах их нет.
