# Offline tests. No USB, SSH, COM or hardware.
import sys,runpy,types,io,struct,tempfile,zlib,tarfile
from pathlib import Path
from unittest.mock import patch
import backend as b
import modem_usb as usb
from personalize import FS,profile,create
from edlclient.Library.Connection.seriallib import serial_class
from serial.tools.list_ports_common import ListPortInfo

for argv in (['rf','stock.bin'],['rs','1','1','hdr'],['ws','0','part']):
    sys.argv=['edl.py',*argv,'--memory=emmc','--loader=loader.bin','--portname=COM12']
    args=runpy.run_path('edl.py')['args']
    assert args[argv[0]] and args['--portname']=='COM12' and args['--loader']=='loader.bin'
class Bus:
    def __init__(self):self.rx=io.BytesIO(b'<?xml ?><data><response value="ACK" /></data>');self.tx=bytearray()
    def write(self,data):
        n=min(len(data),32)
        self.tx.extend(data[:n])
        return n
    def flush(self):pass
    def read(self,n):return self.rx.read(n)
    @property
    def in_waiting(self):return len(self.rx.getvalue())-self.rx.tell()
ser=serial_class()
ser.device=Bus()
assert ser.write(b'a'*1024)
assert ser.device.tx==b'a'*1024
assert ser.read().endswith(b'</data>')
sys.argv=['edl.py','reset','--resetmode=reset','--portname=COM12','--loader=loader.bin']
args=runpy.run_path('edl.py')['args']
assert args['reset'] and args['--resetmode']=='reset'
print('CLI parser, serial partial writes and XML response OK')
p=ListPortInfo('COM12')
p.vid,p.pid,p.location=0x5c6,0x9008,'1'
with patch.object(usb.list_ports,'comports',return_value=[p]):
    assert b.port()[0]=='COM12'
for ports in ([],[p,p]):
    with patch.object(usb.list_ports,'comports',return_value=ports):
        try:b.port()
        except RuntimeError:pass
        else:raise AssertionError
print('COM selection OK')
f=b.f
raw=(Path(f.base+'-squashfs-gpt_both0.bin')).read_bytes()
actions=[]
class Mock:
    def __init__(self,cmd,**kwargs):
        op=cmd[5]
        actions.append(op)
        assert op=='rs'
        offset,n=int(cmd[6]),int(cmd[7])
        Path(cmd[8]).write_bytes(raw[offset*512:(offset+n)*512])
        self.returncode=0
    def poll(self):return 0
fields=['sim.example','ipv4v6','any','pap|chap','usr','examplepass','12345','1','Test_AP','wifitest-pass','roottest-pass','1']
cfg=profile(fields)
source=Path(f.base+'-squashfs-system.img').read_bytes()
image=create(source,cfg)
fs=FS(image)
script=fs.get('etc/uci-defaults/99-msm89xx-firstboot')
assert b"apn='sim.example'" in script and b"jionet" not in script
assert b"iptype='ipv4v6'" in script and b"allowedauth='chap'" in script
assert b"allowedmode='any'" in script and b"allow_roaming='1'" in script and b"plmn='12345'" in script
assert b'roottest-pass' not in image and b'wifitest-pass' not in image
assert b'schedutil' in fs.get('etc/uci-defaults/zz-proev')
assert b'proev-ecm' in fs.get('etc/rc.d/S76proev-ecm')
assert b'option lang ru' in fs.get('etc/config/luci')
assert b'START=75' in fs.get('etc/init.d/usb-gadget')
assert 'etc/rc.d/S95qcom-carrier-autocfg' not in fs.paths
assert b'ip ttl set 64' in fs.get('etc/nftables.d/99-ttl-fix.nft')
assert len(fs.get('usr/lib/lua/luci/i18n/base.ru.lmo'))==275180
assert b'option enabled' in fs.get('etc/config/usbgadget')
assert b'root:$6$' in fs.get('etc/shadow')
assert 'etc/rc.d/S90tailscale' not in fs.paths
fields[0]='internet'
fields[3]='none'
fields[6]=''
fields[11]='0'
other=FS(create(source,profile(fields)))
assert b'examplepass' not in other.get('etc/uci-defaults/99-msm89xx-firstboot')
assert 'etc/rc.d/S90tailscale' in other.paths
for field,bad in [(0,''),(0,'x;echo'),(1,'unknown'),(6,'a'),(8,'x y'),(9,'abc')]:
    values=fields.copy()
    values[field]=bad
    try:profile(values)
    except RuntimeError:pass
    else:raise AssertionError
print('Image personalization OK')
with tempfile.TemporaryDirectory() as td, patch.object(b,'store',Path(td).resolve()), patch.object(b,'port',return_value=('COM12',)),patch.object(b,'connect',return_value=(('COM12',),None)),patch.object(b,'test'),patch.object(b.subprocess,'Popen',Mock):
    try:b.flash(cfg)
    except RuntimeError as err:assert 'UFI003_MB_V02' in str(err)
    else:raise AssertionError
assert actions==['rs','rs']
print('Non-stock GPT rejected without writes')
def simulate(device,ready=False):
    calls=[]
    def adb(*args):
        calls.append(args)
        if args[0]=='devices':return 'List of devices attached\n'+device
        return {'ro.board.platform':'msm8916','ro.product.device':'msm8916_32_512','/sys/block/mmcblk0/size':'7634944','edl':''}[args[-1]]
    def scan():return [('COM12',)] if ready or any(a[-1]=='edl' for a in calls) else []
    try:return usb.detect(adb,scan,lambda *a:None,lambda n:None)
    except RuntimeError:
        assert not any(a[-1]=='edl' for a in calls)
        return None
assert simulate('AB device')==(('COM12',),7634944)
assert simulate('',True)==(('COM12',),None)
for line in ('','X unauthorized','Y device\nZ device','emulator-5554 device','192.168.8.1:5555 device'):
    assert simulate(line) is None
print('ADB and EDL paths OK')
stock={**f.pf['RADIO'],**f.pf['STOCK_EXTRA']}
stock['fsc']=(stock['fsc'][0]+512,1024)
with tempfile.TemporaryDirectory() as td:
    f.stock=Path(td)/'mock'
    (f.P/'saved').mkdir()
    with f.stock.open('wb') as fp:
        for i,k in enumerate(f.pf['RADIO'],1):
            off,size=stock[k]
            data=bytes([i])*size
            fp.seek(off)
            fp.write(data)
            (f.P/'saved'/(k+'.bin')).write_bytes(data)
    for count in (7634944,14778368):
        table,parts=b.geometry(count,stock)
        steps=b.prepare(parts,table,image)
        assert steps[1][1]==count-33 and steps[2][1]==count-1
        assert steps[16][2][:len(image)]==image
        assert steps[8][2]==bytes([1])*1024
        mock={}
        def fake(cmd,lba,*args):
            if cmd=='ws':mock[lba]=args[0].read_bytes()
            else:args[1].write_bytes(mock[lba])
        f.edl=fake
        f.transfer(steps,Path(td))
        assert len(mock)==18
        print('PASS',count,'sectors, 18 operations')

# Factory detection and driver protocol. No real device, network or elevation.
import factory
from unittest.mock import Mock as Stub
link='<title>UFI003_MB_V02</title><a href="/usbdebug.html">ADB</a>'
nic='NET|192.168.100.4|192.168.100.1|9'
assert factory.advertised(link)=='/usbdebug.html'
assert factory.advertised(link.replace('usbdebug','usb_debug'))=='/usb_debug.html'
for invalid in [link.replace('UFI003_MB_V02','UZ801'),link.replace('/usbdebug','https://unrelated/usbdebug'),
                link+'<input type="password">',link+'<a href="/usb_debug.html">ADB</a>',link.replace('>ADB<','>Disable ADB<')]:
    assert not factory.advertised(invalid)
assert factory.network(nic)==('192.168.100.4','192.168.100.1',9)
for invalid in ['NET|192.168.0.2|192.168.100.1|9','NET|192.168.8.2|192.168.8.1|2','NET|127.0.0.1|127.0.0.1|1']:
    assert factory.network(invalid)==None
setup=factory.Setup(lambda *args:None,lambda cmd:nic)
setup.started-=30
with patch.object(factory,'request',side_effect=[(200,link),ConnectionResetError()]) as request:
    setup.step()
    setup.step()
    assert request.call_count==2 and request.call_args.args[1]=='/usbdebug.html'
with patch.object(factory,'request',return_value=(200,link)) as request:
    setup=factory.Setup(lambda *args:None,Stub(side_effect=[nic,'PRESENT|ADB']))
    setup.started-=30
    setup.step()
    assert request.call_count==1 and not setup.sent
for kind in ['EDL','ADB','NET']:
    info='MISSING|'+kind+'|fake'
    rpc=Stub(side_effect=[info,'0',info])
    setup=factory.Setup(lambda *args:None,rpc)
    setup.step(kind=='EDL')
    setup.step(kind=='EDL')
    assert rpc.call_count==3 and rpc.call_args_list[1].args[0]=='INSTALL|'+kind+'|fake'
for code in ['1223','3010','22','23','24','25','27','30','31','32','33']:
    setup=factory.Setup(lambda *args:None,Stub(side_effect=['MISSING|EDL|fake',code]))
    try:setup.step(True)
    except RuntimeError:pass
    else:raise AssertionError
print('PASS: driver requests, web link, network binding, no repeated toggle, UAC/reboot failures')
