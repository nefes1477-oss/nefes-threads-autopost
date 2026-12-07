# Настройка автопостинга в Threads (делается один раз, ~15–20 минут)

Токен никому не пересылайте, в том числе в чат. Он вставляется только в «Secrets» GitHub, где его не видно даже владельцу.

## Шаг 1. Приложение Meta for Developers
1. Откройте https://developers.facebook.com/apps и войдите (аккаунт Facebook/Instagram, связанный с Threads).
2. Нажмите **Create app** (Создать приложение). Название любое, например «nefes autopost».
3. В выборе сценария (Use case) выберите **Access the Threads API**. Дальше **Next** до конца, бизнес-портфолио можно пропустить или создать.
4. В панели приложения откройте **Use cases → Access the Threads API → Customize**.
5. В разделе **Permissions** включите `threads_basic` и `threads_content_publish`.

## Шаг 2. Добавить свой аккаунт Threads тестировщиком
1. В левом меню **App roles → Roles → Add People → Threads Tester**, введите свой ник в Threads.
2. Откройте threads.com → **Настройки → Аккаунт → Разрешения для сайтов (Website permissions) → Приглашения** и нажмите **Принять**. Если приглашения нет, подождите пару минут и обновите.

Проверка приложением (App Review) не нужна: публиковать в свой собственный аккаунт тестировщика можно сразу.

## Шаг 3. Получить токен
1. Откройте https://developers.facebook.com/tools/explorer (Graph API Explorer).
2. Вверху справа переключите **facebook** на **threads**, выберите своё приложение.
3. Нажмите **Generate Threads Access Token**, подтвердите доступ.
4. Скопируйте токен (не вставляйте его в чат), он нужен на шаге 4.

## Шаг 4. GitHub (где всё будет работать бесплатно, даже когда компьютер выключен)
1. Зарегистрируйтесь/войдите на github.com и подключите GitHub к Claude: https://claude.ai/connect-github
2. Создайте пустой **публичный** репозиторий `nefes-threads-autopost`: https://github.com/new (галочки README и прочие не ставьте). Публичный нужен, потому что Threads скачивает фото по открытой ссылке. Токены при этом остаются скрытыми. Код, очередь и фото туда загружу я.
3. В репозитории: **Settings → Secrets and variables → Actions → New repository secret**:
   - имя `THREADS_TOKEN`, значение: токен из шага 3.
   - имя `GH_PAT`, значение: ключ GitHub для автопродления токена Threads. Создать: https://github.com/settings/personal-access-tokens/new → доступ только к этому репозиторию → Permissions → **Secrets: Read and write** → срок 1 год.

Готово. Дальше: я раз в неделю готовлю пачку постов, вы смотрите (по желанию), скрипт сам выкладывает по расписанию, а токен продлевается автоматически каждый понедельник.
