# Компоненты ChessAnalyze 1.9.0

[Исходный код приложения](https://github.com/EnterNick/ChessAnalyze/tree/v1.9.0) · [Сборка](https://github.com/EnterNick/ChessAnalyze/blob/v1.9.0/docs/build.md) · [Файлы выпуска](https://github.com/EnterNick/ChessAnalyze/releases/tag/v1.9.0)

Для собственного кода ChessAnalyze действует [GNU GPL, только версия 3](https://github.com/EnterNick/ChessAnalyze/blob/v1.9.0/LICENSE) (`GPL-3.0-only`). Сторонние компоненты сохраняют собственные лицензии. Ниже указаны версии для готовых пакетов 1.9.0 и ссылки на исходники. В конце приведены контрольные суммы архивов поставщиков. Их можно скачать отдельно без учётной записи. Сведения о компонентах продублированы в каталогах `notices` и `chess_analyze/data` внутри приложения.

## Шахматы

- [python-chess 2.1.0](https://files.pythonhosted.org/packages/68/a9/5d6e9425b53f309629e19e88eed5ad8ec2eb640718ba21e17611f79ecb8f/chess-2.1.0.tar.gz) — Niklas Fiekas и участники проекта. Генерация легальных ходов, PGN и взаимодействие с движком. [GPL-3.0-or-later](https://python-chess.readthedocs.io/en/latest/#license).
- [Stockfish 19](https://github.com/official-stockfish/Stockfish/tree/sf_19) для Linux и macOS, [Stockfish 17.1](https://github.com/official-stockfish/Stockfish/tree/sf_17.1) для Windows. Отдельный процесс UCI. Официальные исполняемые файлы без изменений. Рядом с ними находятся `stockfish/src`, `scripts`, `AUTHORS`, `README.md` и `Copying.txt` с GNU GPL v3. Для сборки смотрите Makefile и скрипты получения соответствующих сетей NNUE.
- [Справочник дебютов Lichess](https://github.com/lichess-org/chess-openings/tree/48a8c0e733facfdc9a3723fe882e51ec28014074) распространяется под CC0. Для поиска по позиции данные преобразованы сценарием `tools/build_openings.py`.
- Шрифты Noto Sans, Noto Sans Math и Noto Sans Symbols 2 распространяются по SIL Open Font License 1.1. Атрибуция и текст лицензии находятся в `chess_analyze/data/fonts/NOTICE.txt`.

## Qt и Python

| Сборка | Qt | PySide6 Essentials и Shiboken6 | CPython |
|---|---|---|---|
| Linux | [6.12.1](https://download.qt.io/archive/qt/6.12/6.12.1/single/qt-everywhere-src-6.12.1.tar.xz) | [6.12.1](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.1-src/pyside-setup-everywhere-src-6.12.1.tar.xz) | [3.12.3 из Ubuntu](https://launchpad.net/ubuntu/+source/python3.12/3.12.3-1ubuntu0.19) |
| Windows | [6.9.3](https://download.qt.io/archive/qt/6.9/6.9.3/single/qt-everywhere-src-6.9.3.tar.xz) | [6.9.3](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.9.3-src/pyside-setup-everywhere-src-6.9.3.tar.xz) | [3.12.10](https://www.python.org/downloads/release/python-31210/) |
| macOS | [6.9.3](https://download.qt.io/archive/qt/6.9/6.9.3/single/qt-everywhere-src-6.9.3.tar.xz) | [6.9.3](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.9.3-src/pyside-setup-everywhere-src-6.9.3.tar.xz) | [3.12.16](https://www.python.org/downloads/release/python-31216/) из [python-build-standalone 20261215](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215) |

Используются динамические библиотеки из открытой поставки Qt. Условия зависят от модуля. См. [лицензирование Qt](https://doc.qt.io/qt-6/licensing.html), [сторонние компоненты Qt](https://doc.qt.io/qt-6/licenses-used-in-qt.html), [Qt for Python](https://doc.qt.io/qtforpython-6/licenses.html) и файлы лицензий в архивах соответствующих версий. В комплект включены тексты GNU GPL v3 и GNU LGPL v3. Библиотеки Qt, PySide6 и Shiboken6 в пакетах можно заменить совместимыми сборками. Разрешены их изменение и обратная разработка для отладки таких изменений в пределах применимых лицензий.

Для подмены библиотек работайте с копией распакованного архива. Каталоги модулей находятся в `_internal` на Linux, `py/packages` в Windows и `ChessAnalyze.app/Contents/Resources/app` в macOS. Сохраните имена и структуру файлов для своей архитектуры. Для сборки приложения со своими зависимостями следуйте инструкции в `docs/build.md`. Ключ издателя для локальной сборки и запуска не требуется.

Условия [CPython](https://docs.python.org/3.12/license.html) приведены также в `notices/CPython.txt`. Сборка для Linux включает [загрузчик PyInstaller 6.22.3](https://pyinstaller.org/en/stable/license.html) с исключением для собранных приложений. Файлы `_internal/notices` содержат лицензии Python-пакетов. В Windows и macOS см. также каталоги `*.dist-info/licenses`.

## Обновления и системные компоненты

- [Velopack 1.2.161](https://github.com/velopack/velopack/tree/1.2.161) — MIT. См. `chess_analyze/data/Velopack-LICENSE.txt`. Происхождение утилит описано в `notices/Velopack-vendor.md`. Для [AppImage Type 2](https://github.com/AppImage/type2-runtime) включено `notices/AppImage-runtime-LICENSE.txt`.
- [PyNaCl 1.6.2](https://files.pythonhosted.org/packages/d9/9a/4019b524b03a13438637b11538c82781a5eda427394380381af8f04f467a/pynacl-1.6.2.tar.gz) — Apache-2.0. Для встроенной libsodium см. `LICENSE.libsodium.txt` в поставке PyNaCl. [CFFI 2.1.1](https://files.pythonhosted.org/packages/9e/ef/008a1939e372c06329a3fce4279c02f328488f3526744906eeec3da7ad5f/cffi-2.1.1.tar.gz) — MIT-0 с оговорками из LICENSE. [pycparser 3.12](https://files.pythonhosted.org/packages/cb/27/eeb9f307bf07060f3d9f9aa0fb8c15b01bdfded0a941e4b2719c7f94cacd/pycparser-3.12.tar.gz) — BSD-3-Clause.
- [certifi 2026.11.20](https://files.pythonhosted.org/packages/51/33/4cd27639502f010084bcef7a2036391dd637439901341ce1a530f36f6e51/certifi-2026.11.20.tar.gz) для macOS содержит набор сертификатов Mozilla под MPL-2.0. См. [исходные данные Mozilla](https://github.com/mozilla-firefox/firefox/blob/main/security/nss/lib/ckfw/builtins/certdata.txt).
- Для Linux в `notices/ubuntu/sources.tsv` собраны фактически включённые системные библиотеки, номера версий и ссылки на их исходные пакеты. Рядом находятся уведомления Ubuntu и тексты общих лицензий. Дополнительно поставляется [xcb-util-cursor 0.1.4-1build1](https://launchpad.net/ubuntu/+source/xcb-util-cursor/0.1.4-1build1), условия в `_internal/notices/xcb/copyright`. Уведомления ICU и libffi находятся в `notices/ICU.txt` и `notices/Libffi.txt`.

## Контрольные суммы исходников поставщиков

SHA-256 получены из описаний соответствующих версий в PyPI и файлов `.sha256` на download.qt.io. Для готовых программ ChessAnalyze используйте отдельный файл [SHA256SUMS выпуска](https://github.com/EnterNick/ChessAnalyze/releases/download/v1.9.0/ChessAnalyze-1.9.0-SHA256SUMS).

| Архив | SHA-256 |
|---|---|
| [certifi-2026.11.20.tar.gz](https://files.pythonhosted.org/packages/51/33/4cd27639502f010084bcef7a2036391dd637439901341ce1a530f36f6e51/certifi-2026.11.20.tar.gz) | `af1cb240a8133f105aa52684a3a3258339d7f2fd0bd4e2812698ff5cf5588c4e` |
| [cffi-2.1.1.tar.gz](https://files.pythonhosted.org/packages/9e/ef/008a1939e372c06329a3fce4279c02f328488f3526744906eeec3da7ad5f/cffi-2.1.1.tar.gz) | `dd31f52ea1086513bb9df30f8fcee9b8918323ae067a3d5b78bc826a000712be` |
| [chess-2.1.0.tar.gz](https://files.pythonhosted.org/packages/68/a9/5d6e9425b53f309629e19e88eed5ad8ec2eb640718ba21e17611f79ecb8f/chess-2.1.0.tar.gz) | `6ab7bbe593fd7a7462b51d2e929f40bc166727204875b3fcd02cbb4d7cd0e8ea` |
| [pycparser-3.12.tar.gz](https://files.pythonhosted.org/packages/cb/27/eeb9f307bf07060f3d9f9aa0fb8c15b01bdfded0a941e4b2719c7f94cacd/pycparser-3.12.tar.gz) | `f03387877eab82ce01bbdfd0ba7252ee55a90b1c708d5129e2ce915475cf1db6` |
| [pyinstaller-6.22.3.tar.gz](https://files.pythonhosted.org/packages/63/41/f90302845945abd4ed647933ff5ee7c6ac93983187be67f897b6cb613331/pyinstaller-6.22.3.tar.gz) | `05eb2f5615503e72939a7224d68b4aff572c6b0438ee4a17d0a4b481f399362d` |
| [pynacl-1.6.2.tar.gz](https://files.pythonhosted.org/packages/d9/9a/4019b524b03a13438637b11538c82781a5eda427394380381af8f04f467a/pynacl-1.6.2.tar.gz) | `018494d6d696ae03c7e656e5e74cdfd8ea1326962cc401bcf018f1ed8436811c` |
| [pyside-setup-everywhere-src-6.12.1.tar.xz](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.1-src/pyside-setup-everywhere-src-6.12.1.tar.xz) | `0aa1cc6fccad1a3d326c01a793597d2c7cc9c81a9da2c2dd37e5d0bab04f2300` |
| [pyside-setup-everywhere-src-6.9.3.tar.xz](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.9.3-src/pyside-setup-everywhere-src-6.9.3.tar.xz) | `7cd2d5abb98f2e6f442b0e41f5fcf930e7312ae4b17f681316b1adc7b63bb172` |
| [qt-everywhere-src-6.12.1.tar.xz](https://download.qt.io/archive/qt/6.12/6.12.1/single/qt-everywhere-src-6.12.1.tar.xz) | `cedb7a6dd4aec5d1c9d03df46028a523c9a274869528a6f3041667f47d14966f` |
| [qt-everywhere-src-6.9.3.tar.xz](https://download.qt.io/archive/qt/6.9/6.9.3/single/qt-everywhere-src-6.9.3.tar.xz) | `59d4fbf50d2524a9082f85d565f0197316cde89c26e97cfc6c157cb255b7ea18` |
| [velopack-1.2.161.tar.gz](https://files.pythonhosted.org/packages/0f/aa/bf2bcea59cc586c9fdd079640f8534d78f36d59e5bfb6395fb5746d0d786/velopack-1.2.161.tar.gz) | `beb7655e1ad42f1fe3d9dcbf2694fb255b13d0131ea03579bbe55ba3accd9b85` |
