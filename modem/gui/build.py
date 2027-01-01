from pathlib import Path
import json,re
import subprocess as sp,sys,hashlib,zipfile,os,shutil,tempfile
root=Path(__file__).resolve().parents[1]
os.chdir(root)
deps=Path('dist/deps')
edl=next((deps/'edlsrc').glob('edl-*'))
py=Path('../tools/python')
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def check(p,h):
    if sha(p)!=h: raise ValueError(str(p))
check(deps/'loader.bin','53f193500c03248f0d671ab57bfe9ca8a42967e97f28403294b4b3f854075aca')
check(deps/'ru.apk','482d8df69599011b70ede5ac2ccb72502301f8aeb404ab3cc3c45b2987988bbd')
def files():
    for pattern in ('*.dll','*.pyd','python312.zip','python.exe','LICENSE.txt'):
        for p in py.glob(pattern): yield p,p.name
    for p in (deps/'site').rglob('*'):
        if p.is_file() and not set(p.parts).intersection({'bin','__pycache__','SelfTest','tests','test'}) and p.suffix not in ('.pyc','.exe'):
            yield p,p.relative_to(deps/'site').as_posix()
    for p in (edl/'edlclient').rglob('*.py'):
        if p.name!='edl.py' and 'Tools' not in p.parts: yield p,p.relative_to(edl).as_posix()
    yield edl/'edl.py','edl.py'
    yield edl/'LICENSE','EDL-LICENSE.txt'
    yield deps/'stock-r9-gpt.bin','4gb.bin'
    for f in ('ru.apk','loader.bin'): yield deps/f,f
    for name in ('Flash.py','preflight.py','SHA256SUMS.local'):
        yield Path('edl')/name,name
    for line in Path('edl/SHA256SUMS.local').read_text().splitlines():
        h,name=line.split()
        p=Path('edl')/name
        if not p.exists(): p=Path('dist/source')/name
        check(p,h)
        if name!='preflight.py':yield p,name
    yield Path('ecm.sh'),'source/ecm.sh'
    yield Path('../tools/ufi003-ecm-mac-test.sh'),'source/ufi003-ecm-mac-test.sh'
    for p in Path('gui').glob('*'):
        if p.suffix in ('.py','.sh','.txt','.cs') and p.name not in ('profile.sh','verify.sh','tests.py'): yield p,p.name
def drivers():
    d=deps/'drivers/e4f17b1a-479b-4422-ba5f-7f46bfeac86a'
    check(d/'pkg.cab','e3c243aa922eadc3a690ce693c596d773802e7e76e8b767b7a58454114b8a6df')
    rows=[]
    with zipfile.ZipFile('dist/drivers.zip','w',zipfile.ZIP_DEFLATED) as z:
        for name,h in json.loads(Path('gui/drivers.json').read_text()).items():
            check(d/name,h)
            z.write(d/name,name)
    for name,kind,section in [('qcser.inf','EDL','QcomSerialPort'),('android_winusb.inf','ADB','MIFI'),('RNDIS_60.inf','NET','RndisDevices')]:
        chunk=(d/name).read_text('latin1').split('['+section+'.NTamd64]')[1].split('[')[0]
        ids=set(re.findall(r'USB\\VID_05C6&PID_[0-9A-F]{4}(?:&MI_[0-9A-F]{2})?',chunk.upper()))
        if kind=='EDL':ids&={r'USB\VID_05C6&PID_9008'}
        if not ids:raise ValueError(name)
        rows.extend(kind+'|'+i+'|'+name for i in sorted(ids))
    Path('dist/drivers.txt').write_text('\n'.join(rows)+'\n','ascii')
def package():
    bundle=Path('dist/portable.zip')
    with zipfile.ZipFile(bundle,'w',zipfile.ZIP_DEFLATED,compresslevel=3) as z:
        for path,name in files():
            if name.endswith('/seriallib.py'):
                # Windows serial transport fixes to EDL 2ce7cf2 (GPLv3).
                serial=path.read_text('utf8').replace('termios: ModuleType','from types import ModuleType\ntermios: ModuleType')
                serial=serial.replace('self.device.flushOutput()', 'self.device.flush()')
                serial=serial.replace('pos += pktsize','pos += ctr')
                serial=serial.replace('self.info(ctr)','raise IOError("Serial write stalled")')
                serial=serial.replace('self.device.timeout = timeout','self.device.timeout = min(30, timeout or 3)')
                serial=serial.replace('extend(epr(1))','chunk = epr(1)\n                    if not chunk or len(res) > 1024*1024: raise TimeoutError("Incomplete XML")\n                    extend(chunk)')
                serial=serial.replace('val = epr(bytestoread)','val = epr(bytestoread - len(res))')
                serial=serial.replace('if length is None:\n            length = self.device.in_waiting','if length is None:\n            if not self.device.in_waiting: time.sleep(0.02)\n            length = self.device.in_waiting')
                serial=serial.replace('if length > self.device.in_waiting:', 'if length and not self.device.in_waiting: time.sleep(0.05)\n            if length > self.device.in_waiting:')
                z.writestr(name,serial)
            else: z.write(path,name)
        check(deps/'platform-tools.zip','89d108360a3bf2924d3bea837239edaccc22fd6ff5befd3787c4348a9fe4f09d')
        with zipfile.ZipFile(deps/'platform-tools.zip') as tools:
            for filename in ['adb.exe','AdbWinApi.dll','AdbWinUsbApi.dll','NOTICE.txt','source.properties']:
                z.writestr(filename,tools.read('platform-tools/'+filename))
        z.writestr('python312._pth','python312.zip\n.\n')
        hook=Path('ecm.sh').read_text().split("<<'PROEV_INIT'\n")[1].split('\nPROEV_INIT')[0]
        body=Path('../tools/ufi003-ecm-mac-test.sh').read_text().replace('set -ex','set -e').replace('[ "$NEW" != "$DEV" ]','[ "$NEW" != "$OLD" ] || exit 0\n[ "$NEW" != "$DEV" ]')
        z.writestr('hook',hook.replace('#INSERT_ECM',body)+'\n')
    return bundle
if __name__=='__main__':
    drivers()
    bundle=package()
    with tempfile.TemporaryDirectory(dir='dist') as tmp:
        with zipfile.ZipFile(bundle) as z:z.extractall(tmp)
        shutil.copyfile('gui/tests.py',Path(tmp)/'tests.py')
        for args in (['edl.py','--help'],['-c','import paramiko,serial,usb; print(paramiko.__version__)'],['backend.py','test'],['tests.py']):
            if args[0]=='backend.py' and not Path('gui/backend.py').exists():continue
            r=sp.run(['./python.exe','-B','-X','utf8',*args],cwd=tmp,executable=str(Path(tmp,'python.exe').resolve()),capture_output=True)
            print(r.returncode,r.stdout[-180:],r.stderr[-1000:])
            r.check_returncode()
    if Path(str(root/'gui/Wizard.cs')).exists():
        exe=Path('dist/ProEV-UFI003-2.1.exe')
        sp.run([os.environ['WINDIR']+'/Microsoft.NET/Framework64/v4.0.30319/csc.exe','/nologo','/target:winexe','/optimize+','/platform:x64','/r:System.IO.Compression.dll','/r:System.IO.Compression.FileSystem.dll','/r:System.Management.dll','/r:Microsoft.CSharp.dll','/resource:'+str(Path('dist/drivers.zip'))+',drivers','/resource:'+str(Path('dist/drivers.txt'))+',driverMap','/resource:'+str(bundle)+',bundle','/out:'+str(exe),str(root/'gui/Wizard.cs'),str(root/'gui/DriverSupport.cs')],check=True)
        exe.with_suffix('.exe.sha256').write_text(sha(exe)+'  '+exe.name+'\n',encoding='ascii')
        print(exe.stat().st_size,sha(exe))


