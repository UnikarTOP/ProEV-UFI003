# SPDX-License-Identifier: GPL-3.0-or-later
"""Fixed upstream downloads. No modem data or credentials in requests."""
import hashlib
import os
from pathlib import Path
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
RELEASE = 'https://github.com/akbar-npj/msm8916-openwrt/releases/download/v25.12.6-r9/'
PREFIX = 'msm8916-openwrt-msm89xx-msm8916-generic-ufi003-mb-v02-'
ADB = ('adb.exe', 'AdbWinApi.dll', 'AdbWinUsbApi.dll', 'NOTICE.txt', 'source.properties')
HOSTS = {'github.com', 'release-assets.githubusercontent.com', 'objects.githubusercontent.com',
         'raw.githubusercontent.com', 'downloads.openwrt.org', 'dl.google.com'}
FILES = [
    ('platform-tools.zip', 'Android Platform Tools',
     'https://dl.google.com/android/repository/platform-tools-latest-windows.zip',
     '89d108360a3bf2924d3bea837239edaccc22fd6ff5befd3787c4348a9fe4f09d', 8188601),
    ('ru.apk', 'LuCI RU',
     'https://downloads.openwrt.org/releases/25.12.6/packages/aarch64_generic/luci/luci-i18n-base-ru-26.363.61380~1d5ca2b.apk',
     '482d8df69599011b70ede5ac2ccb72502301f8aeb404ab3cc3c45b2987988bbd', 83614),
    ('loader.bin', 'Firehose MSM8916',
     'https://raw.githubusercontent.com/bkerler/Loaders/f0cbefa9d77fd8bfa26b7ec015e1f42e2a0d6f2b/qualcomm/factory/msm8916/007050e100000000_394a2e47cf830150_fhprg_peek.bin',
     '53f193500c03248f0d671ab57bfe9ca8a42967e97f28403294b4b3f854075aca', 97972)]
for suffix, label, sha, size in [
        ('firmware.zip','MBN','6a38cc6bcf284113f6864036a38b84d277581431dc59ca655b2e5710af7ef716',634022),
        ('squashfs-boot.img','OpenWrt boot','83c9920e1629309f7ae4af1420b91f3d53f6cf0ce9b549b5f2e0b2461a510f59',6615324),
        ('squashfs-system.img','OpenWrt system','83e851ec060f6107c9e9620b74816650685a0bdb707a40e15fbfcfb94235ac33',28380067)]:
    FILES.append((PREFIX+suffix,label,RELEASE+PREFIX+suffix,sha,size))


def validate(url):
    u = urlsplit(url)
    if u.scheme != 'https' or u.netloc not in HOSTS:
        raise RuntimeError('Переход на неизвестный сервер заблокирован.')


class Redirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def valid(path, sha, size):
    return path.is_file() and path.stat().st_size == size and hashlib.sha256(path.read_bytes()).hexdigest() == sha


def get(item, cache, report):
    name, label, url, sha, size = item
    validate(url)
    target = cache / sha
    if valid(target, sha, size):
        return target
    for attempt in range(3):
        part = None
        try:
            start = time.monotonic()
            with tempfile.NamedTemporaryFile(dir=cache,delete=False) as out:
                part = Path(out.name)
                with build_opener(Redirect()).open(Request(url, headers={'User-Agent':'ProEV-UFI003/2.3'}), timeout=35) as response:
                    validate(response.geturl())
                    while True:
                        block = response.read(131072)
                        if not block:
                            break
                        if out.tell()+len(block)>size:
                            raise RuntimeError(label+' — размер изменился. Нужна проверка версии.')
                        out.write(block)
                        report(out.tell(),size)
                        if time.monotonic()-start>300:
                            raise TimeoutError()
            if part.stat().st_size < size:
                raise OSError()
            if not valid(part,sha,size):
                raise RuntimeError(label+' — SHA-256 не совпадает. Запись заблокирована.')
            os.replace(part,target)
            return target
        except OSError:
            if attempt==2:
                raise RuntimeError(label+' — загрузка не удалась. Проверьте сеть и место на диске. Повторите проверку.')
            time.sleep(1+attempt)
        finally:
            if part:
                part.unlink(missing_ok=True)


def prepare(status, folder=ROOT, cache=None):
    if cache is None:
        cache = Path(os.environ['LOCALAPPDATA'])/'ProEV'/'UFI003'/'cache-2.2'
    cache.mkdir(parents=True,exist_ok=True)
    total = sum(row[-1] for row in FILES)
    done = 0
    for item in FILES:
        name,label,_,sha,size = item
        def report(n,limit):
            status(int(95*(done+n)/total), 'Подготовка • '+label+' • '+str(n*100//limit)+'%')
        report(0,size)
        src = get(item,cache,report)
        data = src.read_bytes()
        if hashlib.sha256(data).hexdigest()!=sha:
            raise RuntimeError('Повреждён кэш '+label)
        if name=='platform-tools.zip':
            import io
            with ZipFile(io.BytesIO(data)) as archive:
                for file in ADB:
                    (folder/file).write_bytes(archive.read('platform-tools/'+file))
        else:
            (folder/name).write_bytes(data)
        done += size
    status(96,'Проверка комплекта перед подключением к модему…')
