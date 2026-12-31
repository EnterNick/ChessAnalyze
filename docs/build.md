# Запуск и сборка

[К проекту](../README.md) · [Руководство](desktop.md) · [Консольные примеры](../examples/README.md)

## Готовые комплекты

Готовые файлы публикуются в [GitHub Releases](https://github.com/EnterNick/ChessAnalyze/releases). В локальном комплекте можно открыть `dist/index.html`. Каталоги `dist`, `build` и `.runtime` не входят в репозиторий. Встроенный Stockfish и библиотеки уже в комплекте. Архив исходников содержит код, документацию и тесты. Данные пользователя, закрытый ключ и `.runtime` туда не входят.

| Назначение | Файлы 1.9.0 | Комплект |
|---|---|---|
| Windows x64 | `ChessAnalyze-1.9.0-Windows-x64-Setup.exe`, `ChessAnalyze-1.9.0-Windows-x64.zip` | CPython 3.12.10, Qt 6.9.3, Stockfish 17.1. Установщик и переносимый архив испытаны в Wine |
| Linux x86-64 | `ChessAnalyze-1.9.0-Linux-x86_64.AppImage`, `ChessAnalyze-1.9.0-Linux-x86_64.tar.gz` | Ubuntu 24.04, PyInstaller, Qt 6.12.1, Stockfish 19. Для старых версий glibc предпочтительна сборка на целевой машине |
| Ubuntu 24.04 amd64 | `ChessAnalyze-1.9.0-Ubuntu-amd64.deb` | Та же программа в `/opt/chessanalyze` с ярлыком и ссылкой для запуска из `/usr/bin` |
| macOS 12+ | `ChessAnalyze-1.9.0-macOS-test.dmg`, `ChessAnalyze-1.9.0-macOS-test.tar.gz` | Тестовая .app для Apple Silicon и Intel, Qt 6.9.3, Stockfish 19. Проверены файлы и архитектуры. Требуется запуск на Mac |
| Исходники | `ChessAnalyze-1.9.0-source.zip` | Пример запуска и установка зависимостей приведены ниже |

В архивах есть `Start.txt`. Архивы открывайте после полной распаковки. При обновлении с локального выпуска старую папку можно сохранить для возврата. [Подробности испытаний](release-1.9.md).

У AppImage должно быть право на запуск. В Ubuntu 24.04 библиотека для FUSE 2 называется `libfuse2t64`. Если FUSE недоступен, можно использовать пакет .deb, обычный архив или [режим извлечения](https://docs.appimage.org/user-guide/troubleshooting/fuse.html).

```sh
APPIMAGE_EXTRACT_AND_RUN=1 ./dist/ChessAnalyze-1.9.0-Linux-x86_64.AppImage
```

[Подпись метаданных обновления](updates.md) проверяется самим ChessAnalyze. В текущих сборках нет Authenticode, Developer ID и нотариализации. При блокировке установки используйте проверенные исходники.

## Запуск из исходников

Нужны [CPython 3.12](https://www.python.org/downloads/), SQLite с поддержкой `RETURNING` (3.35 или новее) и графическая сессия. Выполняйте команды в корне проекта. Для первой установки пакетов требуется сеть.

### Linux и macOS

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
./run.sh
```

Если архиватор не сохранил атрибут запуска, выполните `sh run.sh`. В Linux могут понадобиться системные [библиотеки платформы Qt](https://doc.qt.io/qt-6/linux-requirements.html). В частности, для X11 в Ubuntu проверьте наличие `libxcb-cursor0`. В этой рабочей папке локальная копия библиотеки лежит в `.runtime` и включена в готовую Linux-сборку. В архив исходников эта папка не входит.

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\run.cmd
```

Для повторного запуска достаточно `run.cmd`. Доступен и прямой запуск `.\.venv\Scripts\python.exe main.py`.

### Подключение движка

Скачайте и распакуйте официальный [Stockfish](https://stockfishchess.org/download/) для своей ОС и процессора. В приложении откройте шестерёнку, укажите файл программы, нажмите «Проверить и выбрать», затем «Применить». Для Linux и macOS файлу нужно право на исполнение. Проверка запускает выбранный файл. Программа не принимает путь к движку из записи партии.

В готовых архивах есть комплектный движок. Для исходников можно распаковать подходящую сборку в `.runtime/stockfish` или выбрать программу в настройках. Доска, просмотр готовых отчётов и демопартия работают без движка.

### Указать игру и отдельную библиотеку

```sh
.venv/bin/python main.py --data-dir "./Проверка" examples/fools-mate.pgn
```

```powershell
.\.venv\Scripts\python.exe main.py --data-dir ".\Проверка" examples\fools-mate.pgn
```

Оба аргумента необязательны. Файл передаётся как позиционный аргумент. У готового приложения те же параметры.

## Собрать на своей ОС

Для сборки используется [PyInstaller](https://pyinstaller.org/en/stable/). Он включает QML, векторные ресурсы, демопартию, отчёт и справочник дебютов. На Linux и macOS можно запустить `sh Build.command`, на Windows — `build.cmd`. Сценарий подготавливает `.venv`, устанавливает зависимости и собирает приложение. То же вручную в созданном выше окружении выполняется так.

```sh
.venv/bin/python -m pip install -r requirements-build.txt
.venv/bin/python tools/build.py
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe tools\build.py
```

Результат находится в `dist/ChessAnalyze` или `dist/ChessAnalyze.app`. Ключ `--distpath <каталог>` позволяет собрать комплект в отдельном каталоге. Версия берётся из [chess_analyze/__init__.py](../chess_analyze/__init__.py). Перед повторной сборкой перенесите предыдущий результат, если хотите его сохранить. По умолчанию в этой сборке пользователь выбирает Stockfish в настройках. В Linux x86-64, macOS и Windows x64 можно указать полную распакованную папку одного из проверенных движков с `--stockfish`. Например, `.venv/bin/python tools/build.py --stockfish .runtime/stockfish`.

## Как подготовлены локальные комплекты

### Linux

Сборка выполнена через [tools/build.py](../tools/build.py) на Ubuntu 24.04. В `.runtime/stockfish` распакован [релиз Stockfish 19](https://github.com/official-stockfish/Stockfish/releases/tag/sf_19) для Linux x86-64. Сборка проверяет SHA-256 исполняемого файла. В этой среде PyInstaller предупреждает о необязательном плагине `Qt.labs.assetdownloader` и о поиске `libxcb-cursor` через ctypes. Первый плагин приложению не нужен. Вторую библиотеку сценарий включает явным аргументом. Проверочный запуск выполнялся без добавления каталогов в `LD_LIBRARY_PATH` самого приложения.

### Windows с машины Linux

Для воспроизведения переносимого варианта нужны MinGW-w64 с `gcc` и `windres`, официальный [Windows embeddable package x64 для Python 3.12.10](https://www.python.org/downloads/release/python-31210/) и [Stockfish 17.1 для Windows x86-64](https://github.com/official-stockfish/Stockfish/releases/tag/sf_17.1) без суффикса AVX. Распакуйте Python в `.runtime/win/py`, а Stockfish в `.runtime/win/stockfish`. Из Linux выполните

```sh
.venv/bin/python -m pip install --only-binary=:all: --platform win_amd64 --python-version 3.12 --no-compile --target .runtime/win/py/packages chess==2.1.0 PySide6-Essentials==6.9.3 PyNaCl==1.6.2 cffi==2.1.1 pycparser==3.12 velopack==1.2.161
.venv/bin/python tools/build.py --portable-windows .runtime/win/py --stockfish .runtime/win/stockfish
```

[Лаунчер](../tools/launcher.c) запускает комплектный `pythonw.exe`, передаёт путь к основной программе и аргументы без командной оболочки. Для теста под Wine выбраны Qt 6.9.3 и Stockfish 17.1. В этой среде Qt 6.12.1 требовал отсутствующую `icuuc.dll`, а Windows-версии Stockfish 18 и 19 завершались до ответа на `uci`. Это результат проверки в Wine. В настройках можно выбрать актуальную сборку движка для своего компьютера.

### Пробная .app с машины Linux

Для нативной сборки на Mac используйте `Build.command`. Отдельный сценарий [tools/build_macos.py](../tools/build_macos.py) готовит локальную папку приложения из проверенных архивов. Комплект рассчитан на macOS 12 или новее по метаданным библиотек. Фактическую совместимость нужно подтвердить на устройстве.

В `.runtime/apple` подготовьте следующие каталоги.

- `aarch64/python` и `x86_64/python` из [CPython 3.12.16, выпуск 20261215](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215). Использованы варианты `apple-darwin-install_only.tar.gz`. Сверьте архивы с `SHA256SUMS` того же выпуска.
- `stockfish` из универсального [Stockfish 19 для macOS](https://github.com/official-stockfish/Stockfish/releases/tag/sf_19).
- `packages` с универсальными колёсами Qt и сертификатами для HTTPS. Для этого и сборки выполните

```sh
.venv/bin/python -m pip install --only-binary=:all: --platform macosx_14_0_universal2 --python-version 3.12 --no-compile --target .runtime/apple/packages chess==2.1.0 PySide6-Essentials==6.9.3 certifi==2026.11.20 pycparser==3.12
.venv/bin/python -m pip install --no-deps --only-binary=:all: --platform macosx_14_0_universal2 --python-version 3.12 --no-compile --target .runtime/apple/packages PyNaCl==1.6.2
.venv/bin/python -m pip install --no-deps --only-binary=:all: --platform macosx_12_0_arm64 --python-version 3.12 --no-compile --target .runtime/apple/aarch64/python/lib/python3.12/site-packages velopack==1.2.161 cffi==2.1.1
.venv/bin/python -m pip install --no-deps --only-binary=:all: --platform macosx_12_0_x86_64 --python-version 3.12 --no-compile --target .runtime/apple/x86_64/python/lib/python3.12/site-packages velopack==1.2.161 cffi==2.1.1
.venv/bin/python tools/build_macos.py .runtime/apple
```

Сценарий выбирает интерпретатор по архитектуре при запуске. Qt, ресурсы, движок и модули расположены в `Contents/Resources`. При проверке Mach-O просмотрены обе архитектуры Qt и Stockfish и библиотеки каждой поставки Python. Наличие файлов не заменяет проверку Finder, диалогов, доступа к сети и запуска дочернего процесса на Mac.

## Подготовить все пакеты

Для тестовой версии 1.10.0-beta.1 ресурс Windows использует четыре числа `1,10,0,1`. В [параметрах пакета macOS](https://developer.apple.com/library/archive/documentation/General/Reference/InfoPlistKeyReference/Articles/CoreFoundationKeys.html#//apple_ref/doc/uid/TP40009249-SW1) номер версии — `1.10.0`, номер сборки — `1.10.0b1`. В приложении, именах архивов и метаданных обновлений сохраняется полное имя бета-версии.

[tools/prepare_release.py](../tools/prepare_release.py) выполняет полную кросс-сборку в Ubuntu 24.04 x86-64. Понадобятся подготовленные ниже каталоги `.runtime/stockfish`, `.runtime/win` и `.runtime/apple`, окружение из `requirements-build.txt` и следующие программы.

- MinGW-w64, `desktop-file-validate`, `dpkg-deb`, `mksquashfs` и `xorriso`.
- [Velopack CLI 1.2.161](https://github.com/velopack/velopack/releases/tag/1.2.161). При наличии .NET SDK используйте [установку в каталог](https://learn.microsoft.com/en-us/dotnet/core/tools/dotnet-tool-install) командой `dotnet tool install vpk --version 1.2.161 --tool-path .runtime/packaging/bin`. Для этого выпуска в рабочей папке подготовлен локальный запускатель `vpk` с .NET runtime 10.0.16. Для клиента .NET SDK не требуется.
- Для тестового DMG на Linux нужны `dmg2img` и программа `dmg` из [libdmg-hfsplus](https://github.com/planetbeing/libdmg-hfsplus/tree/7ac55ec64c96f7800d9818ce64c79670e7f02b67). Применена цель CMake `dmg-bin` с отключённой необязательной зависимостью OpenSSL. [Сценарий](../tools/mac_image.py) создаёт HFS+ с приложением и ссылкой на «Программы», выделяет раздел, упаковывает его и сверяет SHA-256 исходного раздела с результатом обратного преобразования. На самом Mac команда `tools/installers.py dmg` использует `hdiutil`.

Поиск начинается в `.runtime/packaging/bin`, затем используется PATH. Все команды ниже выполняются в корне проекта. Для нового выпуска измените версию в [модуле приложения](../chess_analyze/__init__.py) и первую строку [Start.txt](start.txt). Укажите ещё не существующий каталог.

```sh
.venv/bin/python tools/prepare_release.py --check
.venv/bin/python tools/prepare_release.py --distpath build/releases/v1.10.0-beta.1
```

Сценарий собирает три каталога программ, установщики, два полных пакета для обновлений, архивы и исходники. На Ubuntu [сборщик уведомлений](../tools/ubuntu_notices.py) читает фактический состав PyInstaller, запрашивает владельцев библиотек через [dpkg-query](https://manpages.ubuntu.com/manpages/noble/man1/dpkg-query.1.html) и записывает их версии, ссылки на исходники и тексты уведомлений в `notices/ubuntu`. Закрытый ключ на этом этапе не используется. Контрольные суммы до подписания покрывают архивы. [Подпись, генерация страницы, полная проверка и выпуск](updates.md#подготовка-выпуска).

Для диагностики можно собрать тестовый комплект без отчёта по библиотекам Ubuntu. Для распространения используйте полную команду выше. При необходимости подставьте полный путь к `vpk` через параметр `--vpk`.

```sh
export PATH="$PWD/.runtime/packaging/bin:$PATH"
out=build/pilot
.venv/bin/python tools/build.py --distpath "$out" --stockfish .runtime/stockfish
.venv/bin/python tools/build.py --distpath "$out" --portable-windows .runtime/win/py --stockfish .runtime/win/stockfish
.venv/bin/python tools/build_macos.py .runtime/apple --distpath "$out"
.venv/bin/python tools/installers.py --distpath "$out" linux win deb dmg
.venv/bin/python tools/package.py --distpath "$out"
```

[Velopack](https://docs.velopack.io/packaging/cross-compiling) упаковывает Windows и Linux. Для Ubuntu [dpkg-deb](https://manpages.debian.org/stable/dpkg/dpkg-deb.1.en.html) получает отдельное дерево с маркером `.deb-install`. Нативный режим `tools/installers.py osx` для предварительно подготовленного `ChessAnalyze.app` требует Mac. Он экспериментальный и в готовый комплект обновлений 1.9.0 не входит.

## Справочник дебютов и архивы

Файл `chess_analyze/data/openings.tsv` входит в исходники и во все сборки. Обращение к интернету для распознавания названий не требуется. Чтобы воспроизвести файл из локальной копии [lichess-org/chess-openings](https://github.com/lichess-org/chess-openings/tree/48a8c0e733facfdc9a3723fe882e51ec28014074) (CC0, ревизия `48a8c0e733facfdc9a3723fe882e51ec28014074`), выполните следующую команду. Укажите каталог, содержащий `a.tsv`…`e.tsv`.

```sh
.venv/bin/python tools/build_openings.py /path/to/chess-openings
```

[Сценарий упаковки](../tools/package.py) создаёт архивы всех трёх собранных комплектов и исходников. Укажите каталог с подготовленными папками `ChessAnalyze`, `ChessAnalyze-Windows-x64` и `ChessAnalyze-macOS`. Сценарий сверяет движки и ресурсы, добавляет контрольные суммы в `SHA256SUMS` и отказывается перезаписывать существующие архивы. Исходники можно упаковать отдельно.

```sh
.venv/bin/python tools/package.py --distpath dist
(cd dist && sha256sum --check SHA256SUMS)
.venv/bin/python tools/package.py --source-only --distpath build/source-only
```

Для проверки отдельного архива на Windows используйте `Get-FileHash -Algorithm SHA256` с путём к файлу, на macOS — `shasum -a 256` с тем же аргументом. Сравните результат со строкой этого файла в `SHA256SUMS`.

## Автоматические проверки

Для [1.10](release-1.10.md) команда `.venv/bin/python -B -m tools.verify_grading` сверяет две версии правил на сохранённых позициях. Параметр `--stockfish` добавляет подбор лучшего хода и повторное сравнение из одной позиции. Для этого опыта требуется исходная сборка Stockfish из [контрольного набора](../tests/data/grading-1.7.json). На других сборках можно пользоваться приложением и создавать свои отчёты.

Команды выполняются из корня проекта в подготовленном окружении. Для Windows вместо `.venv/bin/python` используйте `.\.venv\Scripts\python.exe`.

```sh
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m unittest discover -s examples -v
.venv/bin/pyside6-qmllint -i chess_analyze/ui/qmldir chess_analyze/ui/*.qml
```

Для 1.9 отдельно проверяются [библиотеки и первый запуск](../tests/test_libraries.py), [подпись, прерывание загрузки и граница очереди](../tests/test_updates.py), [состав выпуска и страница загрузок](../tests/test_publishing.py). Тесты генерируют одноразовые ключи. Реальные публикации не создаются.

[Проверки 1.8](release-1.8.md) включают [границы и матовые ситуации](../tests/test_grading.py), [интерфейс и личную статистику](../tests/test_categories.py), [120 сохранённых позиций с двумя лимитами поиска](../tests/test_calibration.py). Также проверяются [новые факты](../tests/test_facts.py), [сводка](../tests/test_repeats.py), [переходы по примерам](../tests/test_repeat_ui.py) и [сравнение отчётов](../tests/test_report_comparison.py). Для повторения этой части без установленного Stockfish выполните из корня проекта

```sh
.venv/bin/python -m unittest discover -s tests -p test_grading.py -v
.venv/bin/python -m unittest discover -s tests -p test_categories.py -v
.venv/bin/python -m unittest discover -s tests -p test_calibration.py -v
.venv/bin/python -m unittest discover -s tests -p test_facts.py -v
.venv/bin/python -m unittest discover -s tests -p 'test_repeat*.py' -v
.venv/bin/python -m unittest discover -s tests -p test_report_comparison.py -v
```

Тесты Qt используют невидимое окно, программный рендеринг и отдельную временную папку. Для запросов к Chess.com и Lichess тесты подставляют локальные ответы. Проверки [клиента Lichess](../tests/test_lichess.py), [интерфейса и аккаунтов](../tests/test_platforms.py) входят в первый набор. [Протокол выпуска 1.6](release-1.6.md) содержит результаты переноса и отдельных сетевых проверок. Для полноценной проверки UCI задайте переменную `STOCKFISH_PATH` или установите движок в одно из обнаруживаемых мест. Без него тесты реального процесса пропускаются. Для проверки переходов по вариантам, статистики и совместимости с базой 1.4 см. [протокол 1.5](release-1.5.md). Сценарии обновления с 1.0, повторной синхронизации, возобновления очереди и проверки дерева остались в [протоколе 1.4](release-1.4.md). При завершении тестов на Linux PySide6 может вывести предупреждение `ResourceWarning` о дескрипторах `QtCore.Property` во время выгрузки интерпретатора. Проверка между тестами не выявила неосвобождённых объектов.

Для ручной проверки откройте [fools-mate.pgn](../examples/fools-mate.pgn). После разбора должно быть пять позиций. После `2. g4` ожидаются `#-1` и «Мат допущен», после `2... Qh4#` — `0–1` и «Мат». Для проверки сети на Lichess вставьте `https://lichess.org/k5TxuPeu/black#54` и откройте результат. Должен быть выбран ход `27... Kh6` из партии длиной 77 полуходов. Для Chess.com найдите `erik`, октябрь 2009, соперника `Mainline_Novelty`. После перезапуска без сети должны быть доступны выбранный ход, ориентация и сохранённый отчёт.

## Компоненты

Шрифты Noto Sans Regular, Bold, Noto Sans Math и Noto Sans Symbols2 включены в [папку шрифтов](../chess_analyze/data/fonts/NOTICE.txt) с уведомлением об авторских правах и текстом SIL Open Font License 1.1. Приложение регистрирует их для своего процесса, без установки на устройстве. Это обеспечивает отображение кириллицы и специальных знаков в том числе в тестовых средах без системных шрифтов.

См. [версии компонентов, исходники и лицензии](third-party.md). В пакетах с движком сохранены исходники и файл лицензии Stockfish. См. [условия Stockfish](https://github.com/official-stockfish/Stockfish#terms-of-use), [проект python-chess](https://github.com/niklasf/python-chess), [Qt for Python](https://doc.qt.io/qtforpython-6/), [CPython](https://docs.python.org/3/license.html) и [PyInstaller](https://pyinstaller.org/en/stable/license.html). Для обновлений используются [Velopack](../chess_analyze/data/Velopack-LICENSE.txt), [PyNaCl](https://github.com/pyca/pynacl) и CFFI. Собственный код ChessAnalyze распространяется по [GPL-3.0-only](../LICENSE). Сборка включает полный текст лицензии в архив исходников и в каждый комплект. Перед публикацией сверьте состав, условия поставки, результаты испытаний и статус подписей для целевых ОС.
