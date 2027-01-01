# Сборка и проверка

Рабочая платформа — Windows x64, PowerShell, Python 3.12.10 и компилятор .NET Framework 4.8 Framework64. Все пути указаны относительно корня репозитория. Сборка использует локальные зависимости. Клонирование само по себе их не скачивает.

## Карта проекта

| Путь | Задача |
|---|---|
| [Wizard.cs](modem/gui/Wizard.cs) | WinForms, ввод параметров, сохранение состояния интерфейса и связь с процессом Python |
| [DriverSupport.cs](modem/gui/DriverSupport.cs) | Поиск устройств PnP, поиск и установка через Windows Update |
| [modem_usb.py](modem/gui/modem_usb.py), [factory.py](modem/gui/factory.py) | Доступный USB ADB, локальный интерфейс модема, переход в EDL |
| [backend.py](modem/gui/backend.py) | Определение разметки, копия, сверка, последовательность записи и чтения |
| [personalize.py](modem/gui/personalize.py), [squash.py](modem/gui/squash.py) | Персонализация фиксированного образа SquashFS и пересчёт метаданных |
| [defaults.sh](modem/gui/defaults.sh), [ecm.sh](modem/ecm.sh) | Первый запуск и шаблон службы USB Ethernet |
| [edl](modem/edl) | Контрольные суммы, адаптация GPT 8 ГБ и исходные модули проверки и переноса разделов |
| [tests.py](modem/gui/tests.py) | Имитация последовательного порта, PnP, веб-интерфейса, EDL и проверка образа |

Не запускайте внутренние сценарии напрямую на модеме. Мастер использует только отдельные функции из Flash.py. Исходный macOS-сценарий хранится для сверки контрольных сумм.

## Подготовка зависимостей

1. Распакуйте [встраиваемый Python 3.12.10 x64](https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip) в `tools/python`. Для установки пакетов используйте отдельное окружение с pip. Из него выполните

   ```powershell
   python -m pip install --only-binary=:all: --no-compile --target modem/dist/deps/site -r modem/gui/requirements.txt
   ```

2. Из [msm8916-openwrt v25.12.6-r9](https://github.com/akbar-npj/msm8916-openwrt/releases/tag/v25.12.6-r9) возьмите GPT 4 ГБ для generic-ufi003-mb-v02 и сохраните в `modem/dist/deps/stock-r9-gpt.bin`. Сверьте SHA-256 с [манифестом](modem/edl/sha256sums.upstream).
3. В modem/dist/deps подготовьте EDL.
   - [EDL Client B. Kerler](https://github.com/bkerler/edl/tree/2ce7cf2d8e7767e0d7f1bba9b25905a5095f85c4) распакуйте в `edlsrc/edl-2ce7cf2d8e7767e0d7f1bba9b25905a5095f85c4`. Поправки последовательного порта приведены в [build.py](modem/gui/build.py). [Лицензия EDL](EDL-LICENSE.txt).

Для первого запуска проверки или прошивки нужен интернет. Мастер загружает около 42 МиБ из Google, OpenWrt и двух проектов GitHub. Драйверы подбирает Windows Update. Если подходящего драйвера нет, мастер автоматически проверит совместимость с [резервным пакетом Microsoft](DRIVERS.md) и при совпадении загрузит ещё 12,1 МиБ. Используйте независимый от модема доступ в интернет. **Разрешение правообладателей Firehose и MBN не подтверждено.** Используйте эти компоненты только при наличии соответствующих прав. До запуска ознакомьтесь с [условиями Android SDK](https://developer.android.com/studio/terms) и [списком источников](modem/gui/downloads.py).

## Компиляция и тесты

В PowerShell из корня выполните

```powershell
python modem/gui/build.py
if ($LASTEXITCODE) { throw 'Build failed' }
$p = Start-Process .\modem\dist\ProEV-UFI003-2.3.exe -ArgumentList '--self-test' -Wait -PassThru
if ($p.ExitCode) { throw 'Self-test failed' }
```

Сборщик сверяет входные файлы, проверяет загрузчик файлов на имитации, запускает тесты в изолированной временной папке и выдаёт EXE с SHA-256 в modem/dist. Не запускайте tests.py из каталога с реальными копиями устройств. Время упаковки, ZIP и компилятор могут изменить хеш при повторной сборке.

Автономный самотест не устанавливает драйверы и не обращается к USB. Перед стабильным выпуском нужны стендовые проверки двух размеров eMMC, подключения к чистым Windows 10/11, отказа UAC, резервного копирования и восстановления, первого запуска, LTE и Ethernet на магнитоле.

Параметр `--check-downloads` запускает загрузку и тест создания образа без USB. Успех обозначает код выхода 0. Для имитации записи в отдельном временном каталоге распакуйте portable22.zip, скопируйте туда tests.py, запустите встроенным Python сначала `backend.py diagnostics`, затем `tests.py`.

## Проверка резервного пакета 2.3

Запустите `ProEV-UFI003-2.3.exe --check-catalog` через Start-Process с параметрами -Wait -PassThru. Проверка выполняет загрузку с Microsoft, распаковку и сверку файлов без установки, без UAC и без обращения к USB. Код 0 означает успех, 30 — ошибка сети, 31 — ошибка целостности, 32 — ошибка распаковки. Для обновления пакета перепроверьте [Catalog.cs](modem/gui/Catalog.cs), drivers.json, таблицу catalog-ids.txt и подписи CAT. Драйверы в EXE не включаются.
