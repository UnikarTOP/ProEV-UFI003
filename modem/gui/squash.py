"""SquashFS 4 editor for the pinned OpenWrt r9 image. Keep every original data extent."""
from struct import pack,unpack_from,pack_into,iter_unpack
import zlib,lzma
from pathlib import Path
from hashlib import sha256
BASE='83e851ec060f6107c9e9620b74816650685a0bdb707a40e15fbfcfb94235ac33'
def need(ok,msg='SquashFS r9'):
    if not ok: raise ValueError(msg)
def meta(buf):
    return b''.join(pack('<H',0x8000|len(buf[i:i+8192]))+buf[i:i+8192] for i in range(0,len(buf),8192))
def ref(pos):
    return (pos//8192*8194<<16)|(pos%8192)
def split(pos):
    return (pos//8192*8194,pos%8192)
class FS:
    def __init__(self,img):
        self.raw=img
        self.sb=list(unpack_from('<5I6H8Q',img))
        magic,count,self.ts,size,nfrag,comp,log,flags,ids,major,minor,root,used,uid,xattr,inodes,dirs,ft,lookup=self.sb
        need((magic,size,comp,ids,major,minor,xattr)==(0x73717368,262144,4,1,4,0,2**64-1))
        need(used==len(img)-284 and img[-16:-12]==b'FWx0')
        need((zlib.crc32(img[:-16])^0xffffffff)==unpack_from('>I',img,len(img)-12)[0])
        def block(i):
            n,=unpack_from('<H',img,i)
            data=img[i+2:i+2+(n&32767)]
            return (data if n&32768 else lzma.decompress(data)),i+2+len(data)
        def table(i,end):
            out=bytearray()
            starts={}
            base=i
            while i<end:
                starts[i-base]=len(out)
                chunk,i=block(i)
                out+=chunk
            need(i==end)
            return out,starts
        def indexed(i,size):
            a=b''.join(block(unpack_from('<Q',img,i+8*n)[0])[0] for n in range((size+8191)//8192))
            need(len(a)==size)
            return bytearray(a)
        self.ids=indexed(uid,4)
        self.fragments=indexed(ft,nfrag*16)
        self.ino,imap=table(inodes,dirs)
        self.data=bytearray(img[:inodes])
        dr,dmap=table(dirs,unpack_from('<Q',img,ft)[0])
        refs=[r for r, in iter_unpack('<Q',indexed(lookup,8*count))]
        self.pos=[None]+[imap[r>>16]+(r&65535) for r in refs]
        self.root=refs.index(root)+1
        self.dirs={}
        self.paths={'':self.root}
        self.extra=bytearray()
        for i,p in enumerate(self.pos[1:],1):
            t=unpack_from('<H',self.ino,p)[0]
            need(unpack_from('<I',self.ino,p+12)[0]==i)
            if t not in (1,8):continue
            if t==1:
                b,_,n,start=unpack_from('<IIHH',self.ino,p+16)
            else:
                _,n,b,_,_,start=unpack_from('<IIIIHH',self.ino,p+16)
            entries=self.dirs[i]={}
            if n==3:continue
            a=dmap[b]+start
            end=a+n-3
            while a<end:
                num,ib,base=unpack_from('<III',dr,a)
                a+=12
                for _ in range(num+1):
                    off,delta,kind,k=unpack_from('<HhHH',dr,a)
                    a+=8
                    name=dr[a:a+k+1].decode()
                    a+=k+1
                    need(refs[base+delta-1]==(ib<<16)+off)
                    entries[name]=(base+delta,kind)
            need(a==end)
        def walk(parent):
            for name,(i,kind) in self.dirs[self.paths[parent]].items():
                path=(parent+'/'+name).lstrip('/')
                self.paths[path]=i
                if kind==1:walk(path)
        walk('')
    def get(self,path):
        p=self.pos[self.paths[path]]
        t=unpack_from('<H',self.ino,p)[0]
        if t==3:
            n=unpack_from('<I',self.ino,p+20)[0]
            return bytes(self.ino[p+24:p+24+n])
        need(t==2,path)
        start,frag,offset,n=unpack_from('<IIII',self.ino,p+16)
        head=b''
        if n>=262144:
            need(n<524288 and unpack_from('<I',self.ino,p+32)[0]==0x1040000,path)
            head=bytes(self.data[start:start+262144])
            n-=262144
        if not n:return b''
        if frag==0xffffffff:
            sz,=unpack_from('<I',self.ino,p+32)
            offset=0
        else:start,sz,_=unpack_from('<QII',self.fragments,16*frag)
        data=self.data[start:start+(sz&0xffffff)]
        if not sz&0x1000000:data=lzma.decompress(data)
        need(len(data)>=offset+n,path)
        return head+bytes(data[offset:offset+n])
    def mkdir(self,path):
        if path in self.paths:return
        folder,name=path.rsplit('/',1)
        parent=self.paths[folder]
        i=len(self.pos)
        self.pos.append(len(self.ino))
        self.ino+=pack('<HHHHII',1,0o755,0,0,self.ts,i)+pack('<IIHHI',0,2,3,0,parent)
        self.paths[path]=i
        self.dirs[parent][name]=(i,1)
        self.dirs[i]={}
        off=self.pos[parent]+20
        pack_into('<I',self.ino,off,unpack_from('<I',self.ino,off)[0]+1)
    def put(self,path,data,mode=None,link=False):
        if isinstance(data,str):data=data.encode()
        typ=3 if link else 2
        new=path not in self.paths
        if new:
            folder,name=path.rsplit('/',1)
            i=len(self.pos)
            self.pos.append(len(self.ino))
            self.paths[path]=i
            self.dirs[self.paths[folder]][name]=(i,typ)
            self.ino+=pack('<HHHHII',typ,mode or 420,0,0,self.ts,i)
            if link:
                self.ino+=pack('<II',1,len(data))+data
                return
            self.ino+=bytes(16)
        p=self.pos[self.paths[path]]
        need(not link and unpack_from('<H',self.ino,p)[0]==2)
        size=len(data)
        start=0
        if size>=262144:
            need(new and size<524288)
            start=len(self.data)
            self.data+=data[:262144]
            self.ino+=pack('<I',0x1040000)
            data=data[262144:]
        need(len(data)+len(self.extra)<=262144)
        if mode:pack_into('<H',self.ino,p+2,mode)
        pack_into('<IIII',self.ino,p+16,start,self.sb[4],len(self.extra),size)
        self.extra+=data
    def rename(self,folder,old,new):
        nodes=self.dirs[self.paths[folder]]
        need(new not in nodes)
        nodes[new]=nodes.pop(old)
        self.paths[folder+'/'+new]=self.paths.pop(folder+'/'+old)
    def finish(self):
        buf=self.data
        sb=self.sb
        sb[1]=len(self.pos)-1
        sb[11]=ref(self.pos[self.root])
        pack_into('<I',self.ino,self.pos[self.root]+28,sb[1]+1)
        # Remove index records from the one extended directory in r9.
        cut=self.pos[self.paths['lib/apk/packages']]+40
        need(min(x for x in self.pos[1:] if x>=cut)==cut+36)
        del self.ino[cut:cut+36]
        self.pos=[None]+[x-36 if x>=cut else x for x in self.pos[1:]]
        sb[11]=ref(self.pos[self.root])
        directory=bytearray()
        for i,entries in self.dirs.items():
            pos=len(directory)
            last=-1
            for name,(idx,t) in sorted(entries.items()):
                b,off=split(self.pos[idx])
                if b!=last or n>=256 or abs(idx-base)>32767:
                    group=len(directory)
                    directory+=pack('<III',0,b,idx)
                    last,n,base=b,0,idx
                name=name.encode()
                directory+=pack('<HhHH',off,idx-base,t,len(name)-1)+name
                pack_into('<I',directory,group,n)
                n+=1
            b,off=split(pos)
            p=self.pos[i]
            length=len(directory)-pos+3
            if unpack_from('<H',self.ino,p)[0]==1:
                pack_into('<I',self.ino,p+16,b)
                pack_into('<HH',self.ino,p+24,length,off)
            else:
                pack_into('<II',self.ino,p+20,length,b)
                pack_into('<HH',self.ino,p+32,0,off)
        sb[4]+=1
        self.fragments+=pack('<QII',len(buf),len(self.extra)|0x1000000,0)
        buf+=self.extra
        sb[15]=len(buf)
        buf+=meta(self.ino)
        sb[16]=len(buf)
        buf+=meta(directory)
        def indexed(content):
            start=len(buf)
            buf.extend(meta(content))
            pointer=len(buf)
            for i in range((len(content)+8191)//8192):buf.extend(pack('<Q',start+8194*i))
            return pointer
        sb[17]=indexed(self.fragments)
        sb[18]=indexed(b''.join(pack('<Q',ref(p)) for p in self.pos[1:]))
        sb[13]=indexed(self.ids)
        sb[12]=len(buf)
        pack_into('<5I6H8Q',buf,0,*sb)
        buf+=self.raw[-284:-16]
        buf+=b'FWx0'+pack('>I',zlib.crc32(buf)^0xffffffff)+self.raw[-8:]
        return bytes(buf)
