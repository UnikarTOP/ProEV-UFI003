"""ProEV UFI003_MB_V02 r9. Offline checks, EDL backup and stock migration."""
import os, sys, shutil, tempfile, subprocess, zipfile, runpy
from pathlib import Path

P = Path(__file__).resolve().parent
os.chdir(P)
pf = runpy.run_path(str(P/'preflight.py'))
require, digest, N = (pf[k] for k in ('require','digest','N'))
base = pf['PREFIX']
backup = Path.home()/'ufi003_backup'
stock = backup/'stock_full.bin'
writing = False

def verify():
    require(digest(P/'SHA256SUMS.local') == '33a6949f338941faf55bf9b7eedab0d8f7cf1044c3ff1b2491ba106b214905bf', 'Изменён список контрольных сумм')
    return pf['check_images']()

def edl(*args):
    exe = shutil.which('edl',path=str(Path(sys.executable).parent)) or shutil.which('edl')
    if exe and Path(exe).resolve().parent==P:
        raise RuntimeError('Install EDL Client outside the firmware folder')
    if exe:
        cmd = [exe]
    else:
        script = Path.home()/'edl'/'edl'
        require(script.is_file(), 'Не найден bkerler/edl. См. START.txt')
        cmd = [sys.executable,str(script)]
    subprocess.run([*cmd,*map(str,args),'--memory=emmc'],check=True)

def confirm(word):
    require(input('Введите '+word+' для подтверждения > ').strip()==word,'Отменено')

def dump():
    backup.mkdir(mode=0o700,parents=True,exist_ok=True)
    partial = stock.with_suffix('.partial')
    checksum = stock.with_suffix('.sha256')
    require(not any(x.exists() for x in (stock,partial,checksum)), 'Копия уже существует. Перезапись запрещена.')
    require(shutil.disk_usage(backup).free > pf['SIZE']+512*1024**2,'Недостаточно места для копии')
    edl('rf',partial)
    require(partial.stat().st_size==pf['SIZE'],'Размер eMMC не совпадает. Запись запрещена.')
    sha = digest(partial)
    partial.rename(stock)
    with checksum.open('x') as out:
        out.write(sha+'  stock_full.bin\n')
    print('Копия сохранена',stock)

def plan(parts):
    raw = (P/(base+'-squashfs-gpt_both0.bin')).read_bytes()
    yield 'GPT',0,raw[:34*512]
    yield 'GPT entries',N-33,raw[34*512:66*512]
    yield 'GPT backup',N-1,raw[66*512:]
    def partition(name,data):
        off,limit = parts[name]
        data += bytes(-len(data)%512)
        require(off%512==0 and 0<len(data)<=limit,'Не помещается '+name)
        return name,off//512,data
    with zipfile.ZipFile(base+'-firmware.zip') as archive:
        for name in pf['BOOT_NAMES']:
            yield partition(name,archive.read(name+'.mbn'))
    with stock.open('rb') as f:
        for name,(offset,size) in pf['RADIO'].items():
            data = pf['read_at'](f,offset,size)
            require(data==(P/'saved'/(name+'.bin')).read_bytes(),'Копия не совпадает '+name)
            yield partition(name,data)
    for name,suffix in [('boot','boot'),('rootfs','system')]:
        yield partition(name,(P/(base+'-squashfs-'+suffix+'.img')).read_bytes())
    yield partition('rootfs_data',bytes(4096*512))

def transfer(steps,folder):
    global writing
    for i,(name,start,data) in enumerate(steps,1):
        print(f'[{i}/{len(steps)}] {name}',flush=True)
        src,dst = folder/'part.bin',folder/'read.bin'
        src.write_bytes(data)
        writing=True
        edl('ws',start,src)
        edl('rs',start,len(data)//512,dst)
        require(dst.read_bytes()==data,'Ошибка сравнения '+name)
        dst.unlink()
        src.unlink()
        print('OK',name)

def main():
    print('ProEV  /  UFI003_MB_V02  /  8 GB  /  OpenWrt 25.12.6-r9')
    parts = verify()
    if sys.argv[1:]==['--verify']: return
    print('1  Только проверка комплекта (уже выполнена)\n2  Снять полную копию заводской eMMC и сверить с модемом\n3  Установить OpenWrt вместо заводской ОС из режима EDL\n0  Выход')
    op = input('> ').strip()
    if op in ('0','1'): return
    require(op in ('2','3'),'Нет такого пункта')
    print('Только один модем в EDL 05c6:9008. Сверьте маркировку на плате.')
    confirm('UFI003_MB_V02')
    edl('printgpt')
    if op=='2': dump()
    layout = pf['stock_info'](stock)
    pf['live_check'].__globals__['edl'] = edl
    pf['live_check'](stock,layout)
    if op=='2':
        print('Копия и 7 разделов проверены. Сохраните их отдельно. Записи в модем не было.')
        return
    print('Будут заменены GPT и загрузчики, удалена заводская ОС и данные.\nПродолжайте только при наличии проверенного способа возврата в EDL. Не меняйте устройство!')
    confirm('FLASH')
    steps = list(plan(verify()))
    require(len(steps)==18,'Неверный план')
    with tempfile.TemporaryDirectory(prefix='proev-') as td:
        require(shutil.disk_usage(td).free>256*1024**2,'Недостаточно места')
        transfer(steps,Path(td))
    print('Все 18 операций проверены чтением. Модем оставлен в EDL. См. START.txt.')

if __name__=='__main__':
    try: main()
    except (Exception,KeyboardInterrupt) as e:
        print('ОСТАНОВКА:',str(e))
        if writing: print('Запись началась. Не перезагружайте и не отключайте модем. Нужна проверка специалистом в EDL.')
        sys.exit(1)
