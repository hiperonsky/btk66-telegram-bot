# Бот поиска запчастей БТК

Принимает артикул в личном чате, предлагает выбрать производителя и показывает минимальную цену и самый быстрый срок доставки из выдачи БТК. Проверьте сценарий с артикулом `90915YZZD2` и производителем Toyota.

Нужны Python 3.10 или новее, доступ к `api.telegram.org` и `www.btk66.ru`, а также токен бота от @BotFather. Библиотеки Python устанавливать не нужно. Для поиска нужен Chromium с Selenium WebDriver. Передайте токен через переменную окружения `TELEGRAM_BOT_TOKEN` и запустите `python3 bot.py`. Для systemd задайте токен в файле окружения службы.

Бот использует Telegram long polling. Один экземпляр на токен. Бот отправляет артикул через публичную форму БТК в Chromium, отключает аналоги и использует ответ сайта после загрузки предложений. Для выбранной детали он проверяет бренд и артикул на карточках. Бот показывает цену и срок, которые API возвращает для магазина по умолчанию.

## Запуск на Linux с systemd

Разместите `bot.py` и `btk_browser.py` в `/opt/btk66-telegram-bot/`, а файл службы в `/etc/systemd/system/`. Создайте от root файл `/etc/btk66-telegram-bot.env` с правами `0600` и строкой `TELEGRAM_BOT_TOKEN=ваш_токен`. Затем выполните `systemctl daemon-reload` и `systemctl enable --now btk66-telegram-bot`. Журнал службы доступен через `journalctl -u btk66-telegram-bot`.

## Chromium для поиска

Бот подключается к WebDriver по адресу `http://127.0.0.1:4444`. При необходимости измените его через `BTK_WEBDRIVER_URL`. На сервере с Docker браузер можно запустить так:

```bash
docker run -d --name btk66-chromium --restart unless-stopped \
  --memory=1100m --cpus=1 --shm-size=384m -p 127.0.0.1:4444:4444 \
  selenium/standalone-chromium@sha256:63b48b7cfab51ae3604bd11f83d62146961f707bebbce4f98ac542e0be29b645
```

WebDriver должен оставаться доступным только локально. Для каждого поиска бот открывает отдельный гостевой сеанс.


## Контекст для новой сессии

[Правила](AGENTS.md) · [Состояние](docs/STATUS.md) · [Задачи](docs/TASKS.md) · [Доступ](docs/ACCESS.md) · [Журнал](CHANGELOG.md)
