# SPDX-License-Identifier: GPL-3.0-or-later
import re,shlex,zlib,hashlib
from pathlib import Path
from passlib.hash import sha512_crypt
from squash import FS,BASE,need

def profile(fields):
    apn,ip,mode,auth,user,password,plmn,roam,ssid,wifi,admin,clean=fields
    def guard(ok,message):
        if not ok: raise RuntimeError(message)
    guard(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.-]{0,62}',apn),'Введите APN вашего оператора.')
    guard(ip in ('ipv4','ipv6','ipv4v6') and mode in ('any','4g','3g','2g') and auth in ('none','pap','chap','pap|chap'),'Проверьте параметры сети.')
    guard(not plmn or re.fullmatch('[0-9]{5,6}',plmn),'PLMN состоит из 5 или 6 цифр. Для автоматического выбора оставьте пустым.')
    guard(roam in ('0','1') and clean in ('0','1'),'Проверьте флажки профиля.')
    if auth=='none':user=password=''
    else:
        guard(user and password and all(re.fullmatch(r'[A-Za-z0-9_.@+%:/!#$&*=?-]{1,63}',v) for v in (user,password)),'Для PAP/CHAP укажите логин и пароль оператора без пробелов, запятых и кавычек.')
    guard(re.fullmatch('[A-Za-z0-9_-]{1,32}',ssid),'Имя Wi-Fi должно содержать 1–32 латинские буквы, цифры, дефис или подчёркивание.')
    guard(all(re.fullmatch('[!-~]{12,63}',x) for x in (wifi,admin)) and wifi!=admin,'Нужны разные пароли Wi-Fi и root по 12–63 символа ASCII без пробелов.')
    return dict(apn=apn,iptype=ip,allowedmode=mode,auth=auth,username=user,password=password,plmn=plmn,allow_roaming=roam,ssid=ssid,
                psk=hashlib.pbkdf2_hmac('sha1',wifi.encode(),ssid.encode(),4096,32).hex(),
                shadow=sha512_crypt.using(rounds=30000).hash(admin),clean=clean=='1')

def create(source,cfg):
    need(hashlib.sha256(source).hexdigest()==BASE)
    fs=FS(source)
    changed={}
    def write(path,data,mode=None):
        if isinstance(data,str): data=data.encode()
        fs.put(path,data,mode)
        changed[path]=data
    def read(path):return fs.get(path).decode()
    def edit(path,changes,mode=None):
        text=read(path)
        for a,b in changes:
            need(text.count(a)==1,path+' / '+a)
            text=text.replace(a,b)
        write(path,text,mode)
    shadow=read('etc/shadow')
    need(shadow.startswith('root:'))
    write('etc/shadow','root:'+cfg['shadow']+':'+shadow.split(':',2)[2],0o600)
    edit('lib/wifi/mac80211.uc',[
        ('${defaults?.ssid || "OpenWrt"}',cfg['ssid']),
        ('${defaults?.encryption || encryption}','psk2'),
        ('${defaults?.key || ""}',cfg['psk']),
        ('${defaults ? 0 : 1}','0')],0o600)
    usb='etc/config/usbgadget'
    text=read(usb)
    for name in ('ncm','acm','ecm'):
        text,count=re.subn("(config function '"+name+"'\\s+option enabled ')[01]",lambda m:m[1]+('1' if name=='ecm' else '0'),text)
        need(count==1,name)
    write(usb,text.replace("option shell '1'","option shell '0'"))
    init='etc/uci-defaults/99-msm89xx-firstboot'
    values=['set network.modem.'+k+"='"+cfg[k]+"'" for k in ('apn','allowedmode','iptype','allow_roaming','plmn','username','password') if cfg[k]]
    values+=["add_list network.modem.allowedauth='"+a+"'" for a in cfg['auth'].split('|')]
    edit(init,[("set network.modem.auth='none'\nset network.modem.apn='jionet'\nset network.modem.allowedmode='4g'",'\n'.join(values)),
        ("set usbgadget.ncm.enabled='1'","set usbgadget.ncm.enabled='0'\nset usbgadget.ecm.enabled='1'"),
        ("set usbgadget.acm.enabled='1'","set usbgadget.acm.enabled='0'"),
        ("set usbgadget.acm.shell='1'","set usbgadget.acm.shell='0'")],0o700)
    for name,old,new in [('qrtrns',60,17),('dbus',60,18),('modemmanager',70,30),('usb-gadget',99,75)]:
        edit('etc/init.d/'+name,[('START='+str(old),'START='+str(new))])
        fs.rename('etc/rc.d','S'+str(old)+name,'S'+str(new)+name)
    off=['S95qcom-carrier-autocfg']
    if cfg['clean']:off+=['S62bluetoothd','S90btagent','S90tailscale','S90tailscale.luci','S90zerotier','S96bt-ssp-guard','S97bt-spp','S99update-notify']
    for name in off:fs.rename('etc/rc.d',name,'disabled-'+name)
    hook=Path('hook').read_text('utf8').replace('START=99','START=76')
    write('etc/init.d/proev-ecm',hook,0o755)
    fs.put('etc/rc.d/S76proev-ecm','../init.d/proev-ecm',0o777,True)
    write('etc/nftables.d/99-ttl-fix.nft',"""chain ttl_fix {
    type filter hook postrouting priority mangle + 5; policy accept;
    oifname "wwan0" counter ip ttl set 64
    oifname "wwan0" counter ip6 hoplimit set 64
}
""")
    # Extract the translation from the fixed APKv3 archive, preserving its internal digest.
    apk=Path('ru.apk').read_bytes()
    need(hashlib.sha256(apk).hexdigest()=='482d8df69599011b70ede5ac2ccb72502301f8aeb404ab3cc3c45b2987988bbd')
    raw=zlib.decompress(apk[4:],-15)
    lmo=raw[1852:]
    need(len(lmo)==275180 and hashlib.sha256(lmo).digest() in raw[:1664])
    fs.mkdir('usr/lib/lua/luci/i18n')
    write('usr/lib/lua/luci/i18n/base.ru.lmo',lmo)
    edit('etc/config/luci',[('option lang auto','option lang ru'),('config internal languages',"config internal languages\n\toption ru 'Русский (Russian)'")])
    write('etc/uci-defaults/zz-proev',Path('defaults.sh').read_text('utf8').replace('@CLEAN@',str(int(cfg['clean']))),0o755)
    image=fs.finish()
    rebuilt=FS(image)
    need(rebuilt.paths==fs.paths and rebuilt.get('etc/rc.d/S76proev-ecm')==b'../init.d/proev-ecm')
    for path,data in changed.items():need(rebuilt.get(path)==data,path)
    return image
