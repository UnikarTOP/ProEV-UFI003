# SPDX-License-Identifier: GPL-3.0-or-later
"""Only an authorised local USB ADB device or a single Qualcomm EDL port."""
import subprocess, socket, time, re
from pathlib import Path
from serial.tools import list_ports
from factory import Setup

def ports():
    found=[p for p in list_ports.comports() if (p.vid,p.pid)==(0x05c6,0x9008)]
    if len(found)>1:raise RuntimeError('Подключено несколько устройств 9008. Оставьте один модем.')
    return [(p.device,p.hwid,p.location) for p in found]

def port():
    found=ports()
    if not found: raise RuntimeError('Нет COM-порта Qualcomm 05C6:9008. Проверьте драйвер QDLoader и кабель.')
    return found[0]

def detect(adb,scan,progress,sleep=time.sleep,setup=None):
    for i in range(45):
        ready=scan()
        if ready:return ready[0],None
        lines=adb('devices','-l').splitlines()
        devices=[x.split() for x in lines if x.strip() and not x.startswith(('List of','*'))]
        if len(devices)>1:raise RuntimeError('Несколько устройств ADB. Отключите телефоны и эмуляторы.')
        if devices:
            fields=devices[0]
            if len(fields)<2 or fields[1]=='unauthorized':
                raise RuntimeError('ADB требует разрешения на устройстве. Подтвердите доступ штатным способом или используйте EDL.')
            if fields[1]=='device':
                serial=fields[0]
                if not re.fullmatch(r'[A-Za-z0-9._-]+',serial) or serial.startswith('emulator-'):
                    raise RuntimeError('Поддерживается только локальный USB-модем.')
                def read(*args):return adb('-s',serial,'shell',*args).strip()
                chip=read('getprop','ro.board.platform')
                product=read('getprop','ro.product.device')
                sectors=read('cat','/sys/block/mmcblk0/size')
                if chip!='msm8916' or not re.fullmatch(r'(?:msm8916_32_512(?:[._-][a-z0-9._-]+)?|ufi003(?:[ _-]mb[ _-]v02)?)',product,re.I):
                    raise RuntimeError('ADB-устройство не опознано как совместимый модем MSM8916. Перезагрузка отменена.')
                if sectors not in ('7634944','14778368'):
                    raise RuntimeError('Размер eMMC не подтверждён через ADB. Устройство не изменено.')
                if scan():raise RuntimeError('Во время проверки появился другой EDL-порт.')
                progress(3,'Модем найден. Перевод из ADB в EDL…')
                adb('-s',serial,'reboot','edl')
                for j in range(60):
                    ready=scan()
                    if ready:return ready[0],int(sectors)
                    if setup and j in (2,7,15,30,45):setup.step(True)
                    progress(4,'Ожидание COM-порта Qualcomm 9008 • '+str(60-j)+' с')
                    sleep(1)
                raise RuntimeError('Порт 9008 не появился. Проверьте драйвер QDLoader и поддержку adb reboot edl этой ревизией.')
        if not devices and setup and i in (0,4,9,16,24,34):setup.step()
        progress(2,'Подключите один модем. Поиск USB ADB или EDL • '+str(45-i)+' с')
        sleep(1)
    if setup and setup.notice:raise RuntimeError(setup.notice)
    raise RuntimeError('ADB и EDL не найдены. Проверьте кабель и драйверы. При закрытом ADB нужен штатный способ его включения или аппаратный EDL.')

def connect(progress):
    if ports():return port(),None
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        n=sock.getsockname()[1]
    def adb(*args):
        p=subprocess.run([str(Path('adb.exe').resolve()),'-P',str(n),*args],capture_output=True,timeout=18,stdin=subprocess.DEVNULL)
        if p.returncode:raise RuntimeError('Ошибка встроенного ADB. Проверьте драйвер и закройте другие программы управления Android.')
        return p.stdout.decode('utf8','replace')
    try:return detect(adb,ports,progress,setup=Setup(progress))
    finally:
        try:adb('kill-server')
        except (RuntimeError,subprocess.TimeoutExpired):pass
