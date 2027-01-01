# SPDX-License-Identifier: GPL-3.0-or-later
"""Native Windows PnP support and one advertised USB debug action, on the USB NIC only."""
import http.client
from html.parser import HTMLParser
import ipaddress
import re
import socket
import struct
import time


def exchange(message):
    print(':'+message,flush=True)
    return input()

class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links=set()
        self.login=False
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='input' and (a.get('type') or '').lower()=='password':self.login=True
        if tag=='a' and a.get('href') and not any(k in a for k in ('disabled','onclick')):
            link=a['href'].strip()
            if re.fullmatch(r'(?:\./|/)?usb_?debug\.html',link):
                self.links.add('/'+link.split('/')[-1])

def advertised(html):
    parser=Page()
    parser.feed(html)
    if parser.login or len(parser.links)!=1:return None
    if not re.search(r'(?i)\b(?:UFI003(?:[ _-]MB[ _-]V02)?|UFI_ZX_HW03CTDD[\w.-]*)\b',html):return None
    if re.search(r'(?i)disable\s+(?:usb\s+debug|adb)|(?:adb|usb debug)\s*[:=]\s*(?:enabled|on)|отключить\s+adb',html):return None
    return next(iter(parser.links))

def network(info):
    try:
        tag,local,gw,index=info.split('|')
        host=ipaddress.IPv4Address(local)
        if tag!='NET' or gw not in ('192.168.0.1','192.168.100.1') or int(index)<=0:return None
        if host not in ipaddress.ip_network(gw+'/24',strict=False) or int(local.split('.')[-1]) not in range(2,255):return None
        return local,gw,int(index)
    except ValueError:return None

def request(net,path):
    local,gw,index=net
    # IP_UNICAST_IF on Windows takes the IPv4 interface index in network byte order.
    sock=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    try:
        sock.settimeout(3)
        sock.setsockopt(socket.IPPROTO_IP,31,struct.pack('!I',index))
        sock.bind((local,0))
        sock.connect((gw,80))
        client=http.client.HTTPConnection(gw,80,timeout=3)
        client.sock=sock
        client.request('GET',path,headers={'Accept':'text/html','Connection':'close','Accept-Encoding':'identity'})
        with client.getresponse() as r:
            return r.status,r.read(131072).decode('utf8','replace')
    finally:sock.close()

def home(net):
    path='/'
    # Never follow redirects, forward credentials, or query hidden debug URLs.
    try:
        status,text=request(net,path)
        return advertised(text) if status==200 else None
    except (OSError,http.client.HTTPException,ValueError):return None

class Setup:
    def __init__(self,progress,rpc=exchange):
        self.progress,self.rpc=progress,rpc
        self.repaired=set()
        self.sent=False
        self.nic=None
        self.notice=''
        self.started=time.monotonic()
    def step(self,edl=False):
        info=self.rpc('USB')
        if info=='AMBIGUOUS':raise RuntimeError('Подключено несколько USB-устройств модемного класса. Оставьте один модем.')
        if info.startswith('DRIVERERROR|'):
            _,kind,code=info.split('|')
            raise RuntimeError('Windows сообщает об ошибке '+kind+' (код '+code+'). Рабочие и заблокированные драйверы мастер не заменяет.')
        if info.startswith('MISSING|'):
            _,kind,hw=info.split('|')
            if edl and kind!='EDL':return
            if hw in self.repaired:return
            self.repaired.add(hw)
            self.progress(3,'Windows Update и каталог Microsoft • '+kind+' • при запросе Windows подтвердите права администратора.')
            code=self.rpc('INSTALL|'+kind+'|'+hw)
            if code not in ('0','21'):
                message={'1223':'Windows не получила согласие на установку.','3010':'Windows требует перезагрузки. После неё запустите мастер снова.',
                         '22':'Нет подходящего драйвера в Windows Update и резервном пакете.','23':'Не удалось загрузить пакет Windows Update.',
                         '24':'Windows отклонила установку драйвера.',
                         '27':'Драйвер требует интерактивного согласия в Windows Update.',
                         '30':'Не удалось скачать CAB Microsoft. Проверьте интернет и повторите.',
                         '31':'Контрольная сумма или размер пакета Microsoft не совпали.',
                         '32':'Ошибка распаковки CAB Microsoft.',
                         '33':'Windows отклонила драйвер каталога. Проверьте журнал SetupAPI.',
                         '25':'Windows Update недоступен. Проверьте подключение и политику обновлений.'}.get(code,'Код Windows '+code+'.')
                raise RuntimeError('Драйвер '+kind+' • '+message+' '+hw)
            self.notice='После установки не обнаружен интерфейс '+kind+'. Проверьте драйвер в диспетчере устройств.'
            return
        if edl or self.sent:return
        if info.startswith('PRESENT|'):
            self.notice='Интерфейс '+info.split('|')[1]+' уже включён. Закройте другие программы управления модемом.'
            return
        net=network(info)
        if not net:return
        if self.nic is None:self.nic=net
        if self.nic!=net:raise RuntimeError('Сеть USB изменилась во время настройки.')
        if time.monotonic()-self.started<8:return
        self.notice='Веб-интерфейс USB не подтвердил доступное включение ADB. Нужен штатный доступ или аппаратный EDL.'
        path=home(net)
        if not path:return
        # The URL may toggle both ways. Recheck PnP immediately and never repeat.
        if self.rpc('USB')!=info:return
        self.sent=True
        self.progress(3,'Веб-интерфейс UFI003 • включение USB-отладки')
        self.notice='После запроса к веб-интерфейсу ADB не появился. Повторный запрос не отправлен.'
        try:request(net,path)
        except (OSError,http.client.HTTPException):pass

