**Первый публичный выпуск ChessAnalyze.** Разберите завершённую партию по нику на Chess.com или Lichess либо откройте PGN. Stockfish считает на вашем компьютере. Архив, отчёты и собственные варианты доступны без сети.

## Установка

Выберите один файл для своей системы. Python, Qt и Stockfish уже в комплекте.

| Система | Скачать | Запуск |
|---|---|---|
| Windows x64 | [Установщик](https://github.com/EnterNick/ChessAnalyze/releases/download/v1.9.0/ChessAnalyze-1.9.0-Windows-x64-Setup.exe) · [ZIP](https://github.com/EnterNick/ChessAnalyze/releases/download/v1.9.0/ChessAnalyze-1.9.0-Windows-x64.zip) | Запустите Setup и откройте ChessAnalyze из меню «Пуск». Проверено через Wine. Подписи Authenticode нет. |
| Linux x86-64 | [AppImage](https://github.com/EnterNick/ChessAnalyze/releases/download/v1.9.0/ChessAnalyze-1.9.0-Linux-x86_64.AppImage) · [TAR.GZ](https://github.com/EnterNick/ChessAnalyze/releases/download/v1.9.0/ChessAnalyze-1.9.0-Linux-x86_64.tar.gz) | Разрешите запуск в свойствах AppImage. Для монтирования нужен FUSE. Если он недоступен, распакуйте архив. Проверено на Ubuntu 24.04. |
| Ubuntu 24.04 amd64 | [Пакет DEB](https://github.com/EnterNick/ChessAnalyze/releases/download/v1.9.0/ChessAnalyze-1.9.0-Ubuntu-amd64.deb) | Откройте в центре приложений. Обновляется установкой нового пакета. |
| macOS 12+ · Intel и Apple Silicon | [Тестовый DMG](https://github.com/EnterNick/ChessAnalyze/releases/download/v1.9.0/ChessAnalyze-1.9.0-macOS-test.dmg) · [TAR.GZ](https://github.com/EnterNick/ChessAnalyze/releases/download/v1.9.0/ChessAnalyze-1.9.0-macOS-test.tar.gz) | Перенесите ChessAnalyze в «Программы». На Mac запуск пока не проверен. Без Developer ID и нотариализации система может заблокировать приложение. |

## Что попробовать

1. На стартовом экране нажмите **«Посмотреть разбор»**. После `5... Bxd1` выберите «Ответ» и трижды нажмите →. Будет виден мат в два хода. Esc вернёт к сыгранной партии.
2. Найдите свою партию, нажмите **«Разобрать»** и выберите ошибку на графике. «Вместо» показывает альтернативу до хода, «Ответ» — продолжение после него.
3. Откройте **«Статистика → Повторения»**, чтобы найти похожие ошибки в архиве. Сохраните разбор с вариантами в PGN.

![Пример разбора мата Легаля в ChessAnalyze](https://raw.githubusercontent.com/EnterNick/ChessAnalyze/v1.9.0/docs/review-1.9.png)

## Если вы уже пользовались ChessAnalyze

В прежней версии создайте копию библиотеки и закройте приложение. Установите 1.9.0 вручную. Для нестандартной папки нажмите «У меня уже есть библиотека». Библиотеки версий 1.6–1.8 совместимы.

**Следующие версии** можно проверять в «Настройки → Обновления». Windows Setup и AppImage поддерживают установку после подтверждения с проверкой подписи выпуска и резервным копированием. Файлы `.nupkg`, `updates.json` и `updates.json.sig` предназначены для обновлений. Для первого запуска достаточно одного установщика или архива из таблицы.

[Руководство](https://github.com/EnterNick/ChessAnalyze/blob/v1.9.0/docs/desktop.md) · [Условия испытаний](https://github.com/EnterNick/ChessAnalyze/blob/v1.9.0/docs/release-1.9.md) · [Исходники](https://github.com/EnterNick/ChessAnalyze/releases/download/v1.9.0/ChessAnalyze-1.9.0-source.zip) · [GPL-3.0-only](https://github.com/EnterNick/ChessAnalyze/blob/v1.9.0/LICENSE) · [Компоненты и лицензии](https://github.com/EnterNick/ChessAnalyze/blob/v1.9.0/docs/third-party.md) · [SHA-256](https://github.com/EnterNick/ChessAnalyze/releases/download/v1.9.0/ChessAnalyze-1.9.0-SHA256SUMS) · [Сообщить об ошибке](https://github.com/EnterNick/ChessAnalyze/issues/new)
