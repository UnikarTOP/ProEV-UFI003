# Сборка и проверка

Рабочая платформа — Windows x64, PowerShell, Python 3.12.10 и компилятор .NET Framework 4.8 Framework64. Все пути указаны относительно корня репозитория. Сборка использует локальные зависимости. Клонирование само по себе их не скачивает.

## Карта проекта

| Путь | Задача |
|---|---|
| [Wizard.cs](modem/gui/Wizard.cs) | WinForms, ввод параметров, сохранение состояния интерфейса и связь с процессом Python |
| [DriverSupport.cs](modem/gui/DriverSupport.cs) | Поиск устройств PnP, подбор INF, установка и резервный поиск через Windows Update |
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

2. Из [msm8916-openwrt v25.12.6-r9](https://github.com/akbar-npj/msm8916-openwrt/releases/tag/v25.12.6-r9) поместите в `modem/dist/source` три файла профиля generic-ufi003-mb-v02 с исходными именами и окончаниями `-squashfs-boot.img`, `-squashfs-system.img`, `-firmware.zip`. GPT 4 ГБ из этого же выпуска сохраните в `modem/dist/deps/stock-r9-gpt.bin`. Сверьте [исходные хеши](modem/edl/sha256sums.upstream) и [локальную адаптацию](modem/edl/SHA256SUMS.local).
3. Следующие пути заданы относительно `modem/dist/deps`.

   - [EDL Client B. Kerler](https://github.com/bkerler/edl/tree/2ce7cf2d8e7767e0d7f1bba9b25905a5095f85c4) распакуйте в `edlsrc/edl-2ce7cf2d8e7767e0d7f1bba9b25905a5095f85c4`. Поправки последовательного порта приведены в [build.py](modem/gui/build.py). [Лицензия EDL](EDL-LICENSE.txt).
   - [Программатор MSM8916](https://github.com/bkerler/Loaders/blob/f0cbefa9d77fd8bfa26b7ec015e1f42e2a0d6f2b/qualcomm/factory/msm8916/007050e100000000_394a2e47cf830150_fhprg_peek.bin) сохраните как `loader.bin`.
   - [Пакет перевода LuCI](https://downloads.openwrt.org/releases/25.12.6/packages/aarch64_generic/luci/luci-i18n-base-ru-26.363.61380~1d5ca2b.apk) сохраните как `ru.apk`.
   - [Android Platform Tools](https://developer.android.com/tools/releases/platform-tools) 37.0.3 для Windows — `platform-tools.zip`. Сборка привязана к конкретному хешу. Новый latest может отличаться.
   - В [Microsoft Update Catalog](https://www.catalog.update.microsoft.com/ScopedViewInline.aspx?updateid=e4f17b1a-479b-4422-ba5f-7f46bfeac86a) найдите CAB для MIFI China. Сохраните как `drivers/e4f17b1a-479b-4422-ba5f-7f46bfeac86a/pkg.cab`. Распакуйте в ту же папку с сохранением путей. Перечень файлов и SHA-256 находятся в [drivers.json](modem/gui/drivers.json).

Версии зафиксированы для данного выпуска. При недоступности старого пакета или расхождении хешей сборку следует остановить и отдельно проверить новую зависимость. Лицензии сторонних компонентов сохраняют свои условия. Перед дальнейшим распространением проверьте условия для загрузчиков, прошивки, Platform Tools и драйверов. Единая лицензия на все компоненты не заявляется.

## Компиляция и тесты

В PowerShell из корня выполните

```powershell
python modem/gui/build.py
if ($LASTEXITCODE) { throw 'Build failed' }
$p = Start-Process .\modem\dist\ProEV-UFI003-2.1.exe -ArgumentList '--self-test' -Wait -PassThru
if ($p.ExitCode) { throw 'Self-test failed' }
```

Сборщик сверяет входные файлы, создаёт таблицу поддержанных идентификаторов, запускает тесты в изолированной временной папке и выдаёт EXE с SHA-256 в modem/dist. Не запускайте tests.py из каталога с реальными копиями устройств. Время упаковки, ZIP и компилятор могут изменить хеш при повторной сборке.

Автономный самотест не устанавливает драйверы и не обращается к USB. Перед стабильным выпуском нужны стендовые проверки двух размеров eMMC, подключения к чистым Windows 10/11, отказа UAC, резервного копирования и восстановления, первого запуска, LTE и Ethernet на магнитоле.
