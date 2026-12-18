#!/usr/bin/env python3
"""Парсер бинарных DFM (TPF0) из .rsrc netsw.exe + экстрактор ресурсов.

Бинарный DFM Delphi: 'TPF0', класс (shortstring), имя, свойства
(имя shortstring + 1 байт типа значения), 0x00 — конец свойств,
дети-компоненты рекурсивно, 0x00 — конец детей.
Типы значений (эмпирически подтверждено на netsw.exe):
 0 Null, 1 List, 2 Int8, 3 Int16, 4 Int32, 5 Extended(f80),
 6 String(shortstr), 7 Ident(shortstr), 8 False, 9 True,
 10 Binary(i32+bytes), 11 Set(idents до пустого), 12 LString(i32+bytes),
 13 NString(shortstr), 14 Nil, 15 Collection(i32 count+items),
 16 Single, 17 Currency, 18 WString(i32 число символов + UTF16LE),
 19/20/21 BinString/UTF8String(i32+bytes UTF-8).
Использование:
  python parse_dfm.py <netsw.exe> [--dump-dir DIR] [--ui-spec FILE]
"""
import struct, sys, os, json, hashlib

class P:
    def __init__(self, d, pos=0): self.d=d; self.i=pos
    def u8(self): v=self.d[self.i]; self.i+=1; return v
    def bytes(self,n): v=self.d[self.i:self.i+n]; self.i+=n; return v
    def i8(self):
        v=self.u8(); return v-256 if v>127 else v
    def i16(self): v=struct.unpack_from('<h',self.d,self.i)[0]; self.i+=2; return v
    def i32(self): v=struct.unpack_from('<i',self.d,self.i)[0]; self.i+=4; return v
    def shortstr(self): ln=self.u8(); return self.bytes(ln)
    def dec(self,b):
        try: return b.decode('utf-8')
        except UnicodeDecodeError: return b.decode('cp1251',errors='replace')
    def value(self):
        t=self.u8()
        if t==0: return None
        if t==1:
            out=[]
            while True:
                v=self.value()
                if v is None and self._lt==0: break
                out.append(v)
            return out
        return self._typed(t)
    _lt=-1
    def _typed(self,t):
        self._lt=t
        if t==2: return self.i8()
        if t==3: return self.i16()
        if t==4: return self.i32()
        if t==5: self.bytes(10); return '<extended>'
        if t==6: return self.dec(self.shortstr())
        if t==7: return '<'+self.dec(self.shortstr())+'>'
        if t==8: return False
        if t==9: return True
        if t==10:
            ln=self.i32(); self.bytes(ln); return f'<binary:{ln}B>'
        if t==11:
            out=[]
            while True:
                s=self.shortstr()
                if len(s)==0: break
                out.append(self.dec(s))
            return out
        if t==12:
            ln=self.i32(); return self.dec(self.bytes(ln))
        if t==13: return self.dec(self.shortstr())
        if t==14: return '<nil>'
        if t==15:
            cnt=self.i32(); items=[]
            for _ in range(cnt):
                it={}
                while True:
                    nm=self.shortstr()
                    if len(nm)==0: break
                    it[self.dec(nm)]=self.value()
                items.append(it)
            return items
        if t==16: self.bytes(4); return '<single>'
        if t==17: self.bytes(8); return '<currency>'
        if t==18:
            ln=self.i32(); return self.bytes(ln*2).decode('utf-16le',errors='replace')
        if t in (19,20,21):
            ln=self.i32(); return self.dec(self.bytes(ln))
        raise ValueError(f'unknown DFM value type {t} at offset {hex(self.i-1)}')
    def component(self):
        cls=self.dec(self.shortstr()); nm=self.dec(self.shortstr())
        props={}
        while True:
            raw=self.shortstr()
            if len(raw)==0: break
            self._lt=-1
            props[self.dec(raw)]=self.value()
        children=[]
        while self.i < len(self.d):
            if self.d[self.i]==0: self.i+=1; break
            self._lt=-1
            children.append(self.component())
        return {'class':cls,'name':nm,'props':props,'children':children}

def parse_form(d,pos):
    assert d[pos:pos+4]==b'TPF0', 'not TPF0'
    p=P(d,pos+4); root=p.component(); return root, p.i-pos

def all_forms(d):
    out=[]; i=0
    while True:
        j=d.find(b'TPF0',i)
        if j<0: break
        i=j+4
        try:
            root,n=parse_form(d,j)
            if root['name']: out.append((root,n,j))
        except Exception: pass
    return out

# --- PE resources -----------------------------------------------------------
def pe_sections(d):
    e=struct.unpack_from('<I',d,0x3c)[0]
    nsec=struct.unpack_from('<H',d,e+6)[0]; optsz=struct.unpack_from('<H',d,e+20)[0]
    secs=[]
    for i in range(nsec):
        off=e+24+optsz+i*40
        name=d[off:off+8].rstrip(b'\x00').decode('ascii',errors='replace')
        vs,va,rs,ro=struct.unpack_from('<IIII',d,off+8)
        secs.append((name,va,vs,ro,rs))
    return secs

def list_resources(d):
    secs=pe_sections(d); rsrc=[s for s in secs if s[0]=='.rsrc'][0]
    base_foff=rsrc[3]; rva0=rsrc[1]; out=[]
    def walk(rel, names):
        off=base_foff+rel
        nnamed,nid=struct.unpack_from('<HH',d,off+12)
        for i in range(nnamed+nid):
            name_,data_=struct.unpack_from('<II',d,off+16+i*8)
            if name_>>31:
                soff=base_foff+(name_&0x7fffffff); ln=struct.unpack_from('<H',d,soff)[0]
                nm=d[soff+2:soff+2+ln*2].decode('utf-16le',errors='ignore')
            else: nm=name_
            if data_>>31: walk(data_&0x7fffffff, names+[str(nm)])
            else:
                doff=base_foff+(data_&0x7fffffff)
                rva,size,cp,res=struct.unpack_from('<IIII',d,doff)
                foff=base_foff+(rva-rva0)
                out.append(('/'.join(names+[str(nm)]), size, foff, d[foff:foff+size]))
    walk(0,[]); return out

def extract_main_icon(d, out_ico):
    """Собрать .ico из RT_GROUP_ICON(14/MAINICON) + RT_ICON(1/*)."""
    res={n:(s,o,data) for n,s,o,data in list_resources(d)}
    grp=None
    for n,(s,o,data) in res.items():
        if n.startswith('14/'): grp=data; break
    icons={n.split('/')[1]:data for n,(s,o,data) in res.items() if n.startswith('1/')}
    if grp is None: return False
    reserved,typ,count=struct.unpack_from('<HHH',grp,0)
    entries=b''
    for i in range(count):
        w,h,cc,resv,planes,bc,size,idx=struct.unpack_from('<BBBBHHIH',grp,6+i*14)
        img=icons.get(str(idx))
        if img is None: continue
        entries+=struct.pack('<BBBBHHII',w,h,cc,resv,planes,bc,len(img),6+14*count+sum(len(x) for x in entries_images(grp,icons)))
    # проще: пересобрать корректно
    imgs=[]; ents=b''
    off=6+14*count
    for i in range(count):
        w,h,cc,resv,planes,bc,size,idx=struct.unpack_from('<BBBBHHIH',grp,6+i*14)
        img=icons.get(str(idx))
        if img is None: continue
        imgs.append(img)
        ents+=struct.pack('<BBBBHHII',w,h,cc,resv,planes,bc,len(img),off)
        off+=len(img)
    with open(out_ico,'wb') as f:
        f.write(struct.pack('<HHH',reserved,typ,len(imgs))); f.write(ents)
        for im in imgs: f.write(im)
    return True

def entries_images(grp,icons): return []

def fmt_val(v):
    if isinstance(v,list): return '['+', '.join(fmt_val(x) for x in v)+']'
    if isinstance(v,dict): return '{...}'
    return repr(v)

def walk_lines(c, ind=0, path=''):
    p=f'{path}/{c["class"]}:{c["name"]}'
    pr=c['props']
    geo=', '.join(f'{k}={pr[k]}' for k in ('Left','Top','Width','Height','ClientWidth','ClientHeight') if k in pr)
    cap=pr.get('Caption') or pr.get('Text') or ''
    line=' '*ind+f"- **{c['class']} `{c['name']}`**"
    if geo: line+=f' ({geo})'
    if cap: line+=f' — «{cap}»'
    extras=[]
    for k in ('Visible','Enabled','Checked','TabOrder','Font.Name','Font.Height','Color','Hint'):
        if k in pr: extras.append(f'{k}={fmt_val(pr[k])}')
    for k,v in pr.items():
        if k.startswith('On') and isinstance(v,str): extras.append(f'{k}={v}')
    if 'Items.Strings' in pr: extras.append(f'Items={fmt_val(pr["Items.Strings"])}')
    if extras: line+=' · '+' · '.join(extras)
    yield line
    for ch in c['children']: yield from walk_lines(ch,ind+2,p)

def main():
    exe=sys.argv[1] if len(sys.argv)>1 else 'ЛР-1/Netsw/netsw.exe'
    d=open(exe,'rb').read()
    out_md=[]
    out_md.append(f'# UI_SPEC — формы netsw.exe (извлечены из бинарных DFM)\n')
    out_md.append(f'Источник: `{exe}` · MD5 `{hashlib.md5(d).hexdigest()}` · размер {len(d)} B\n')
    out_md.append('Координаты — Left/Top/Width/Height/ClientWidth/ClientHeight из DFM (пиксели Delphi, шрифт 96 DPI). '
                  'Свойства On* — обработчики событий. Пустое значение = свойство не задано (значение по умолчанию VCL).\n')
    forms={}
    for root,n,off in all_forms(d):
        forms[root['name']]=(root,n)
    for name in sorted(forms, key=lambda x:(len(x),x)):
        root,n=forms[name]; pr=root['props']
        out_md.append(f"\n## {root['class']} {name} — «{pr.get('Caption','')}»\n")
        keys=('Left','Top','Width','Height','ClientWidth','ClientHeight','Color','Font.Name','Font.Height','Font.Style','Font.Color','PixelsPerInch','TextHeight','BorderStyle','Position','FormStyle')
        out_md.append('Свойства формы: '+', '.join(f'{k}={fmt_val(pr[k])}' for k in keys if k in pr)+'\n')
        out_md.append(f'Размер бинарной DFM-формы: {n} B\n')
        for line in walk_lines(root): out_md.append(line)
    text='\n'.join(out_md)
    if '--ui-spec' in sys.argv:
        path=sys.argv[sys.argv.index('--ui-spec')+1]
        open(path,'w',encoding='utf-8').write(text); print(f'UI_SPEC -> {path} ({len(text)} chars)')
    else: print(text[:4000])
    if '--dump-dir' in sys.argv:
        dd=sys.argv[sys.argv.index('--dump-dir')+1]; os.makedirs(dd,exist_ok=True)
        for name,(root,n) in forms.items():
            json.dump(root,open(os.path.join(dd,name+'.json'),'w'),ensure_ascii=False,indent=1,default=str)
        print(f'DFM JSON -> {dd}/')

if __name__=='__main__': main()
