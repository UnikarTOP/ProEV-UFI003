# SPDX-License-Identifier: GPL-3.0-or-later
import sys, os, time, subprocess, tempfile
from pathlib import Path
import Flash as f
from modem_usb import port,connect
from personalize import create,profile
from struct import unpack_from

P=f.P
store=Path(os.environ['LOCALAPPDATA'])/'ProEV'/'UFI003'
require=f.require
def status(n,msg):
    print('@'+str(n)+'|'+msg,flush=True)
def ask(msg):
    print('?'+msg,flush=True)
    require(input()=='YES','Отменено пользователем.')
def test(report=True):
    f.verify()
    require(f.digest(P/'loader.bin')=='53f193500c03248f0d671ab57bfe9ca8a42967e97f28403294b4b3f854075aca','Загрузчик повреждён')
    require(f.digest(P/'ru.apk')=='482d8df69599011b70ede5ac2ccb72502301f8aeb404ab3cc3c45b2987988bbd','Ошибка пакета LuCI')
    r=subprocess.run([sys.executable,'-B','-X','utf8','edl.py','--help'],capture_output=True,timeout=40)
    require(r.returncode==0 and b'--portname' in r.stdout,'Не удалось запустить встроенный EDL')
    require(subprocess.run([str(P/'adb.exe'),'version'],capture_output=True,timeout=12).returncode==0,'Не удалось запустить ADB')
    require(f.digest(P/'4gb.bin')=='f2946e6af94aa8635fb71927af337f8a5d1d4089a3d552eeddbfcca9bfb1f154','Ошибка таблицы 4 ГБ')
    if report:status(100,'Прошивка, ADB и EDL проверены. Укажите параметры своей SIM.')
def geometry(count,stock):
    require(count in (7634944,14778368),'Неизвестная ёмкость eMMC. Запись заблокирована.')
    require('rootfs' not in stock and {'sbl1','aboot','boot','system'}<=stock.keys(),'Ожидалась заводская ОС UFI003_MB_V02. Повторная миграция OpenWrt не поддерживается.')
    for key,(_,size) in f.pf['RADIO'].items():
        require(key in stock and stock[key][1]==size,'Несовместимый раздел радиочасти '+key)
    gpt=(P/('4gb.bin' if count==7634944 else f.base+'-squashfs-gpt_both0.bin')).read_bytes()
    require(unpack_from('<II',gpt,454)==(1,count-1),'Размер защитной MBR не совпадает')
    # The original preflight is immutable. Bind its stock checks to the detected,
    # CRC-validated map so that factory partition offsets can differ by revision.
    shared=f.pf['check_gpt'].__globals__
    f.N=count
    for ns in [shared,f.pf]:
        ns.update(N=count,SIZE=count*512,RADIO={k:stock[k] for k in ns['RADIO']},STOCK_EXTRA={k:stock[k] for k in ns['STOCK_EXTRA']})
    parts=f.pf['check_gpt'](gpt[:512],gpt[512:1024],gpt[1024:17408],gpt[-512:],gpt[17408:-512],packed=True)
    require(parts['rootfs_data']==(610338*512,(count-33-610338)*512),'Неверная граница overlay')
    for k,(_,size) in f.pf['RADIO'].items():require(parts[k][1]==size,'Размер '+k)
    return gpt,parts

def prepare(parts,gpt,image):
    steps=list(f.plan(parts))
    require(len(steps)==18 and steps[16][0]=='rootfs','Неверный план')
    for i,data in enumerate((gpt[:17408],gpt[17408:-512],gpt[-512:])):
        steps[i]=(*steps[i][:2],data)
    need=len(image)+(-len(image)%512)
    require(need<=parts['rootfs'][1],'Система не помещается в раздел')
    steps[16]=('rootfs',parts['rootfs'][0]//512,image+bytes(need-len(image)))
    spans=sorted((lba,lba+len(data)//512) for _,lba,data in steps)
    require(spans[-1][1]==f.N and all(a[1]<=b[0] for a,b in zip(spans,spans[1:])),'Конфликт диапазонов записи')
    return steps

def flash(cfg):
    test(False)
    status(1,'Сборка персонального образа ProEV…')
    image=create((P/(f.base+'-squashfs-system.img')).read_bytes(),cfg)
    require(f.shutil.disk_usage(store.anchor).free>10*1024**3,'Освободите 10 ГБ на системном диске.')
    device,expected=connect(status)
    folder=store/time.strftime('stock-%Y%m%d-%H%M%S')
    folder.mkdir(parents=True)
    f.backup=folder
    f.stock=folder/'stock_full.bin'
    status(4,'Модем '+device[0]+'. Проверка заводской разметки')
    def edl(op,*args):
        require(port()==device,'COM-порт изменился. Остановка.')
        cmd=[sys.executable,'-B','-X','utf8','edl.py',op,*map(str,args),'--memory=emmc','--loader=loader.bin','--portname='+device[0]]
        if op=='reset':cmd[6]='--resetmode=reset'
        last=-1
        with tempfile.TemporaryFile() as log:
            proc=subprocess.Popen(cmd,stdout=log,stderr=log,stdin=subprocess.DEVNULL)
            start=time.monotonic()
            while proc.poll() is None:
                if op=='rf' and args[0].exists():
                    percent=min(100,args[0].stat().st_size*100//f.pf['SIZE'])
                    if percent!=last:
                        status(5+percent//2,'Полная копия eMMC • '+str(percent)+'%')
                        last=percent
                if time.monotonic()-start>(7200 if op=='rf' else 25 if op=='reset' else 600):
                    proc.kill()
                    proc.wait()
                    raise RuntimeError('Нет ответа EDL при чтении. Проверьте питание и порт.')
                time.sleep(.4)
            require(proc.returncode==0,'Ошибка EDL ('+op+'). Не отключайте питание. Проверьте тип платы и драйвер.')
    f.edl=edl
    f.pf['live_check'].__globals__['edl']=edl
    with tempfile.TemporaryDirectory(dir=folder) as td:
        tmp=Path(td)
        edl('rs',1,1,tmp/'header')
        h=f.pf['gpt_header']((tmp/'header').read_bytes())
        count=h[1]+1
        require(h[0]==1 and count in (7634944,14778368) and expected in (None,count),'Не совпадает ёмкость eMMC')
        require(2<=h[4]<h[2]<count and h[4]+(h[5]*h[6]+511)//512<=h[2],'Invalid GPT array')
        edl('rs',h[4],(h[5]*h[6]+511)//512,tmp/'entries')
        parts=f.pf['parse_parts']((tmp/'entries').read_bytes()[:h[5]*h[6]],h)
        gpt,target=geometry(count,parts)
        status(5,'Разметка проверена • '+str(count)+' секторов')
        print('#'+str(folder),flush=True)
        require(f.shutil.disk_usage(tmp).free>f.pf['SIZE']+1024**3,'Нужно 10 ГБ свободного места.')
        f.dump()
        status(55,'Проверка SHA-256, обеих GPT и семи разделов радиочасти')
        layout=f.pf['stock_info'](f.stock)
        f.pf['live_check'](f.stock,layout)
        ask('Копия проверена. Удалить заводскую ОС, заменить разметку и загрузчики? Не отключайте модем до завершения.')
        status(60,'Повторная сверка модема перед записью')
        f.pf['live_check'](f.stock,layout)
        steps=prepare(target,gpt,image)
        require(len(steps)==18,'Неверный план')
        def progress():
            for i,(name,start,data) in enumerate(steps):
                status(62+i*2,f'Запись и чтение • {i+1}/18 • {name}')
                yield name,start,data
        class Plan:
            def __len__(self):return len(steps)
            def __iter__(self):return progress()
        f.transfer(Plan(),tmp)
        f.writing=False
    status(99,'Запись проверена. Перезагрузка модема…')
    try:
        edl('reset')
        time.sleep(2)
        from modem_usb import ports
        if ports():raise RuntimeError()
    except Exception:
        status(100,'18 областей проверены. Переподключите питание в обычном режиме. Профиль уже в прошивке.')
        return
    status(100,'Готово. 18 областей проверены. Дождитесь загрузки модема. Настройка через Wi-Fi не требуется.')

if __name__=='__main__':
    try:
        action=sys.argv[1]
        if action=='offline':
            from downloads import FILES,validate
            for row in FILES:validate(row[2])
            require(len(FILES)==6 and not (P/'loader.bin').exists() and not (P/'adb.exe').exists(),'Ошибка комплекта')
            subprocess.run([sys.executable,'-B','edl.py','--help'],capture_output=True,check=True,timeout=40)
            sys.exit(0)
        if action in ('test','diagnostics','flash'):
            from downloads import prepare
            prepare(status)
        if action=='test':test()
        elif action=='diagnostics':
            test(False)
            sample=profile(['test.invalid','ipv4','any','none','','','','0','OfflineTest','examplewifi123','exampleroot123','1'])
            create((P/(f.base+'-squashfs-system.img')).read_bytes(),sample)
            status(100,'OK')
        elif action=='flash':flash(profile([input() for _ in range(12)]))
        else: raise ValueError()
    except Exception as e:
        msg=str(e) if isinstance(e,RuntimeError) else 'Ошибка '+type(e).__name__+'. Проверьте устройство, драйвер и свободное место.'
        if f.writing:msg='Не отключайте модем и не повторяйте прошивку. Нужна проверка специалистом. '+msg
        print('!'+msg,flush=True)
        sys.exit(1)

