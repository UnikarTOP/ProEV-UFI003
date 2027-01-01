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

    for name in ('Flash.py','preflight.py','SHA256SUMS.local'):
        yield Path('edl')/name,name
    for line in Path('edl/SHA256SUMS.local').read_text().splitlines():
        h,name=line.split()
        if name.endswith(('.img','-firmware.zip')): continue
        p=Path('edl')/name
        if not p.exists(): p=Path('dist/source')/name
        check(p,h)
        if name!='preflight.py':yield p,name
    yield Path('ecm.sh'),'source/ecm.sh'
    yield Path('../tools/ufi003-ecm-mac-test.sh'),'source/ufi003-ecm-mac-test.sh'
    for p in Path('gui').glob('*'):
        if p.suffix in ('.py','.sh','.txt','.cs') and p.name not in ('profile.sh','verify.sh','tests.py','test_downloads.py'): yield p,p.name
def package():
    bundle=Path('dist/portable23.zip')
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
        z.writestr('python312._pth','python312.zip\n.\n')
        hook=Path('ecm.sh').read_text().split("<<'PROEV_INIT'\n")[1].split('\nPROEV_INIT')[0]
        body=Path('../tools/ufi003-ecm-mac-test.sh').read_text().replace('set -ex','set -e').replace('[ "$NEW" != "$DEV" ]','[ "$NEW" != "$OLD" ] || exit 0\n[ "$NEW" != "$DEV" ]')
        z.writestr('hook',hook.replace('#INSERT_ECM',body)+'\n')
    return bundle
if __name__=='__main__':
    entries=json.loads(Path('gui/drivers.json').read_text('utf8'))
    assert len(entries)==9 and all(re.fullmatch('[a-f0-9]{64}',v) for v in entries.values())
    Path('dist/driverHashes.txt').write_text('\n'.join(k+'|'+v for k,v in entries.items()),'ascii')
    bundle=package()
    with tempfile.TemporaryDirectory(dir='dist') as tmp:
        with zipfile.ZipFile(bundle) as z:z.extractall(tmp)
        shutil.copyfile('gui/test_downloads.py',Path(tmp)/'test_downloads.py')
        for args in (['edl.py','--help'],['-c','import paramiko,serial,usb; print(paramiko.__version__)'],['backend.py','offline'],['test_downloads.py']):
            if args[0]=='backend.py' and not Path('gui/backend.py').exists():continue
            r=sp.run(['./python.exe','-B','-X','utf8',*args],cwd=tmp,executable=str(Path(tmp,'python.exe').resolve()),capture_output=True)
            print(r.returncode,r.stdout[-180:],r.stderr[-1000:])
            r.check_returncode()
    if Path(str(root/'gui/Wizard.cs')).exists():
        exe=Path('dist/ProEV-UFI003-2.3.exe')
        sp.run([os.environ['WINDIR']+'/Microsoft.NET/Framework64/v4.0.30319/csc.exe','/nologo','/target:winexe','/optimize+','/platform:x64','/r:System.IO.Compression.dll','/r:System.IO.Compression.FileSystem.dll','/r:System.Management.dll','/r:Microsoft.CSharp.dll','/resource:gui/catalog-ids.txt,driverMap','/resource:dist/driverHashes.txt,driverHashes','/resource:'+str(bundle)+',bundle','/out:'+str(exe),str(root/'gui/Wizard.cs'),str(root/'gui/DriverSupport.cs'),str(root/'gui/Catalog.cs')],check=True)
        exe.with_suffix('.exe.sha256').write_text(sha(exe)+'  '+exe.name+'\n',encoding='ascii')
        print(exe.stat().st_size,sha(exe))


