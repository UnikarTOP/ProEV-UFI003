#!/usr/bin/env python3
"""Read-only hardware preflight for UFI003 r9, 8GB. Never writes to eMMC."""
import argparse, hashlib, pathlib, struct, subprocess, tempfile, zipfile, zlib, shutil, sys
P=pathlib.Path(__file__).resolve().parent
PREFIX='msm8916-openwrt-msm89xx-msm8916-generic-ufi003-mb-v02'
N=14778368; S=512; SIZE=N*S
RADIO={'fsc':(0x8b00000,1024),'fsg':(0xc008000,1572864),'modemst1':(0x8700000,1572864),'modemst2':(0x8880000,1572864),'modem':(0x4000000,67108864),'persist':(0x3f18c000,33554432),'sec':(0xc188000,16384)}
STOCK_EXTRA={'sbl1':(0x8000000,524288),'aboot':(0x8100000,1048576),'boot':(0xc18c000,16777216),'system':(0xd18c000,838860800)}
BOOT_NAMES=('aboot','hyp','rpm','sbl1','tz')
def require(c,msg):
    if not c: raise RuntimeError(msg)
def digest(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(4*1024*1024),b''): h.update(b)
    return h.hexdigest()
def read_at(f,off,n):
    f.seek(off); b=f.read(n); require(len(b)==n,'Short read at '+str(off)); return b
def crc(b): return zlib.crc32(b)&0xffffffff
def gpt_header(b):
    require(len(b)==512 and b[:8]==b'EFI PART','GPT signature not found')
    sz,stored=struct.unpack_from('<II',b,12)
    require(92<=sz<=512,'Invalid GPT header size')
    require(crc(b[:16]+b'\0'*4+b[20:sz])==stored,'GPT header CRC mismatch')
    cur,alt,first,last=struct.unpack_from('<QQQQ',b,24)
    lba,count,esize,ecrc=struct.unpack_from('<QIII',b,72)
    require(1<=count<=128 and esize==128,'Unsupported GPT entry format')
    return cur,alt,first,last,lba,count,esize,ecrc

def parse_parts(entries,h):
    _,_,first,last,_,count,esize,ecrc=h
    require(len(entries)==count*esize and crc(entries)==ecrc,'GPT entries CRC mismatch')
    out={}; ranges=[]
    for i in range(count):
        e=entries[i*esize:(i+1)*esize]
        if not any(e[:16]): continue
        start,end=struct.unpack_from('<QQ',e,32)
        name=e[56:128].decode('utf-16le').split('\0',1)[0]
        require(name and name not in out and first<=start<=end<=last,'Invalid partition '+name)
        out[name]=(start*S,(end-start+1)*S); ranges.append((start,end,name))
    ranges.sort()
    for a,b in zip(ranges,ranges[1:]): require(a[1]<b[0],'Overlapping partitions')
    return out

def check_gpt(mbr,h1,e1,h2,e2,*,packed=False):
    a,b=gpt_header(h1),gpt_header(h2)
    require(a[0]==1 and a[1]==N-1 and b[0]==N-1 and b[1]==1,'GPT physical size mismatch')
    require(a[2:4]==b[2:4] and a[5:]==b[5:] and h1[56:72]==h2[56:72],'Primary/backup GPT disagree')
    nsectors=(a[5]*a[6]+S-1)//S
    if not packed:
        print(f'[*] Stock GPT: first={a[2]}, last={a[3]}, entries={a[5]}, entry_size={a[6]}, array_sectors={nsectors}',flush=True)
        print(f'[*] Stock GPT: primary_array_LBA={a[4]}, backup_array_LBA={b[4]}, backup_header_LBA={b[0]}',flush=True)
    # The stock GPT may reserve more space than its declared array occupies.
    # Check containment of the actual arrays, not adjacency to the headers.
    require(2<=a[4] and a[4]+nsectors<=a[2]<=a[3]<b[4] and b[4]+nsectors<=b[0],
            f'GPT entries misplaced: primary={a[4]}, first={a[2]}, last={a[3]}, backup={b[4]}, array_sectors={nsectors}, backup_header={b[0]}')
    if packed:
        require((a[2],a[3],a[4],b[4],a[5],a[6])==(34,N-34,2,N-33,128,128),
                'Unexpected packed OpenWrt GPT layout')
    require(mbr[510:512]==b'\x55\xaa','Invalid protective MBR signature')
    require(e1==e2,'Primary/backup partition arrays differ')
    return parse_parts(e1,a)

def check_images():
    sums={line.split()[1]:line.split()[0] for line in (P/'SHA256SUMS.local').read_text().splitlines() if len(line.split())==2}
    for name,want in sums.items():
        require(digest(P/name)==want,'SHA256 mismatch: '+name)
    raw=(P/(PREFIX+'-squashfs-gpt_both0.bin')).read_bytes()
    require(len(raw)==67*S,'Bad packed GPT length')
    require(raw[450]==0xee and struct.unpack_from('<II',raw,454)==(1,N-1),'Incorrect protective MBR range')
    parts=check_gpt(raw[:S],raw[S:2*S],raw[2*S:34*S],raw[66*S:],raw[34*S:66*S],packed=True)
    require(parts['rootfs_data']==(610338*S,(N-34-610338+1)*S),'Unexpected overlay extent')
    require(len(parts)==15 and 'recovery' not in parts,'Unexpected target layout')
    for name,(off,size) in RADIO.items(): require(parts[name][1]==size,'Radio partition size mismatch: '+name)
    for part,suffix in [('boot','-squashfs-boot.img'),('rootfs','-squashfs-system.img')]:
        size=(P/(PREFIX+suffix)).stat().st_size
        require(size>0 and ((size+511)//512)*512<=parts[part][1],'Image does not fit '+part)
    with zipfile.ZipFile(P/(PREFIX+'-firmware.zip')) as z:
        require(z.testzip() is None,'Corrupted firmware ZIP')
        for name in BOOT_NAMES:
            size=z.getinfo(name+'.mbn').file_size
            require(0<size and ((size+511)//512)*512<=parts[name][1],'Firmware does not fit '+name)
    print('[OK] Release files, modified GPT CRCs, image sizes, radio partition sizes',flush=True)
    return parts

def stock_info(p):
    require(p.stat().st_size==SIZE,'Unexpected stock_full.bin size')
    sums=(p.parent/'stock_full.sha256').read_text().split()
    require(len(sums)>=2 and len(sums[0])==64,'Missing stock SHA256')
    print('[*] Checking complete stock dump SHA256...',flush=True)
    require(digest(p)==sums[0].lower(),'Stock dump SHA256 mismatch')
    with p.open('rb') as f:
        m=read_at(f,0,S); h1=read_at(f,S,S); h2=read_at(f,(N-1)*S,S)
        a,b=gpt_header(h1),gpt_header(h2)
        e1=read_at(f,a[4]*S,a[5]*a[6]); e2=read_at(f,b[4]*S,b[5]*b[6]); parts=check_gpt(m,h1,e1,h2,e2)
        for name,expected in {**RADIO,**STOCK_EXTRA}.items(): require(parts.get(name)==expected,'Stock GPT differs: '+name)
    print('[OK] Stock dump size, SHA256, both GPTs, original offsets',flush=True)
    return parts

def edl(*args):
    cmd=['edl',*map(str,args),'--memory=emmc']
    print('[*] '+' '.join(cmd),flush=True)
    subprocess.run(cmd,check=True)

def live_check(stock,parts):
    # Compare exact read-back, not EDL's exit status or rounded progress alone.
    with tempfile.TemporaryDirectory(prefix='ufi-check-') as td,stock.open('rb') as f:
        temp=pathlib.Path(td)
        # Compare the standard reserved areas plus any actual GPT array
        # outside them, following the validated stock header addresses.
        a=gpt_header(read_at(f,S,S)); b=gpt_header(read_at(f,(N-1)*S,S))
        nsectors=(a[5]*a[6]+S-1)//S
        ranges=[('primary',0,34),('backup',N-33,33)]
        if a[4]+nsectors>34:
            ranges.append(('primary_array',a[4],nsectors))
        if b[4]<N-33:
            ranges.append(('backup_array',b[4],nsectors))
        for label,lba,count in ranges:
            target=temp/(label+'.bin'); edl('rs',lba,count,target)
            require(target.read_bytes()==read_at(f,lba*S,count*S),'Live '+label+' GPT differs from saved dump')
        for name,(off,size) in RADIO.items():
            target=temp/(name+'.bin'); edl('rs',off//S,size//S,target)
            require(target.stat().st_size==size,'Live size mismatch: '+name)
            require(target.read_bytes()==read_at(f,off,size),'Live data mismatch: '+name)
            print('[OK] '+name,flush=True)
        saved=P/'saved'
        if saved.exists():
            for name in RADIO:
                require((saved/(name+'.bin')).is_file() and digest(saved/(name+'.bin'))==digest(temp/(name+'.bin')),'Existing saved/ is different; move it aside')
        else:
            # Create only after all seven readbacks have matched.
            staging=P/'saved.new'; require(not staging.exists(),'Move saved.new aside first'); staging.mkdir()
            for name in RADIO: shutil.copyfile(temp/(name+'.bin'),staging/(name+'.bin'))
            staging.rename(saved)
    print('[OK] Live GPT and all 7 radio partitions match the verified full dump',flush=True)

def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('--stock',type=pathlib.Path,default=pathlib.Path.home()/'ufi003_backup/stock_full.bin'); ap.add_argument('--offline',action='store_true',help='Only check local files; no EDL and no flash'); a=ap.parse_args()
    check_images(); stock=a.stock.expanduser().resolve(); parts=stock_info(stock)
    if not a.offline: live_check(stock,parts)
    print('PREFLIGHT '+('OFFLINE' if a.offline else 'LIVE')+' OK. No eMMC writes performed.',flush=True)
if __name__=='__main__':
    try: main()
    except (OSError,ValueError,RuntimeError,subprocess.CalledProcessError,zipfile.BadZipFile) as e:
        print('PREFLIGHT FAILED: '+str(e),file=sys.stderr); sys.exit(1)
