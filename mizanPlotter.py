"""mizanPlotter 0.4.7: local notebook layout and G-code export."""
from __future__ import annotations
from language import EN,tr,choose,about
import json, math, re, statistics, struct, zipfile
from pathlib import Path
from dataclasses import dataclass, asdict
from xml.etree import ElementTree as ET
import os, tempfile, queue, threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

BASE = Path(__file__).resolve().parent
PROFILE = BASE / "profile.json"
DRAFT=BASE/"draft.txt"

def atomic(path,text,encoding="utf8"):
    path=Path(path)
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix=".tommy-")
    try:
        with os.fdopen(fd,"w",encoding=encoding) as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        Path(tmp).unlink(missing_ok=True)

class Page:
    """Keep shared glyphs and offsets until the sheet is requested."""
    def __init__(self): self.items=[]
    def __iter__(self):
        for x,y,glyph in self.items:
            for stroke in glyph:
                yield [(x+px,y+py) for px,py in stroke]
    def __getitem__(self,k): return list(self)[k]
    def __len__(self): return sum(len(g) for _,_,g in self.items)

REF = "аоеинсшмпкыхч"
@dataclass
class Settings:
    width: float = 148
    height: float = 210
    pitch: float = 5
    left: float = 5
    right: float = 5
    top: float = 5
    bottom: float = 5
    inner: float = 7
    gap: float = 0
    letter: float = 3.2
    tracking: float = .35
    word: float = 1.5
    rotation: int = 90
    mode: str = "Начать справа"
    feed: float = 3000
    z_up: float = 0
    z_down: float = 4
    z_feed: float = 5000
    max_x: float = 0
    max_y: float = 0
    skip: int = 0

def font_from_file(path):
    path=Path(path)
    if path.stat().st_size>64*1024**2: raise ValueError(tr("Шрифт больше 64 МБ."))
    if path.suffix.lower()==".json":
        v=json.loads(path.read_text(encoding="utf-8-sig"))
        raw=v.get("data",v)
        glyphs={c:[[(float(x),float(y)-285) for x,y in stroke] for stroke in strokes if len(stroke)>1] for c,strokes in raw.items() if isinstance(c,str) and len(c)==1 and isinstance(strokes,list)}
    else:
        glyphs={}
        with zipfile.ZipFile(path) as z:
            if sum(i.file_size for i in z.infolist())>64*1024**2: raise ValueError(tr("Слишком большой архив шрифта."))
            for n in z.namelist():
                if not n.isdecimal(): continue
                try:
                    code=int(n); b=z.read(n)
                    cp,variant,count=struct.unpack_from(">HHH",b)
                    if cp!=code or count%2 or count==0 or len(b)<10+4*count: continue
                    coords=struct.unpack_from(">"+str(count)+"f",b,6)
                    num=struct.unpack_from(">I",b,6+4*count)[0]
                    if num!=count//2 or len(b)<10+4*count+num: continue
                    flags=b[10+4*count:10+4*count+num]
                    strokes=[]
                    for i,f in enumerate(flags):
                        if not strokes or f==0: strokes.append([])
                        strokes[-1].append((coords[i*2],coords[i*2+1]))
                    glyphs[chr(cp)]=[s for s in strokes if len(s)>1]
                except (ValueError,struct.error,OverflowError): continue
    glyphs={c:s for c,s in glyphs.items() if s and all(math.isfinite(x) and math.isfinite(y) for p in s for x,y in p)}
    if not glyphs: raise ValueError(tr("Не удалось прочитать траектории из шрифта."))
    return glyphs

def bounds(strokes):
    pts=[p for s in strokes for p in s]
    return min(x for x,y in pts),min(y for x,y in pts),max(x for x,y in pts),max(y for x,y in pts)

class Font:
    def __init__(self,glyphs):
        self.glyphs=glyphs
        self.box={c:bounds(s) for c,s in glyphs.items()}
        ref=[self.box[c] for c in REF if c in self.box and self.box[c][3]>self.box[c][1]]
        if not ref: ref=[b for b in self.box.values() if b[3]>b[1]]
        self.em=statistics.median(b[3]-b[1] for b in ref) if ref else 1
        self.baseline=statistics.median(b[3] for b in ref) if ref else 0
    def glyph(self,c,height):
        if c not in self.glyphs: raise ValueError(tr("Нет символа: ")+c)
        b=self.box[c]; k=height/self.em
        return [[((x-b[0])*k,(y-self.baseline)*k) for x,y in st] for st in self.glyphs[c]],max(.3,(b[2]-b[0])*k)
    def missing(self,t): return sorted(set(t)-set(self.glyphs)-set(" \n\t\r"))

def normalize(t): return t.replace("\r\n","\n").replace("\r","\n").replace("\xa0"," ").replace("\t"," ")

def valid(s):
    vals=[s.width,s.height,s.pitch,s.left,s.right,s.top,s.bottom,s.inner,s.gap,s.letter,s.tracking,s.word,s.feed,s.z_feed,s.max_x,s.max_y]
    if not all(math.isfinite(x) and x>=0 for x in vals): raise ValueError(tr("Размеры и скорости должны быть неотрицательными числами."))
    if not (s.width>0 and s.height>0 and s.pitch>0 and s.letter>0 and s.feed>0 and s.z_feed>0): raise ValueError(tr("Размеры и скорости должны быть больше нуля."))
    if s.left+s.right>=s.width or s.inner+max(s.left,s.right)>=s.width or s.top+s.bottom+s.pitch>s.height: raise ValueError(tr("Поля слишком большие."))
    if not (1<=s.pitch<=100 and s.width<=2000 and s.height<=2000 and 1<=s.feed<=8000 and s.z_up==0 and s.z_down==4 and s.z_feed==5000): raise ValueError(tr("Проверь шаг, габариты, скорость XY (1–8000) и настройки Z."))
    if type(s.skip)!=int or not 0<=s.skip<int((s.height-s.top-s.bottom+1e-8)//s.pitch): raise ValueError(tr("На первой странице не осталось строк. Уменьши пропуск."))
    if s.mode not in MODES or type(s.rotation) is not int or s.gap>2000: raise ValueError(tr("Проверь режим, поворот и расстояние между страницами."))
    if s.rotation not in (0,90,180,270): raise ValueError(tr("Неверный поворот."))

STYLE=re.compile(r"^\[(ЗАГОЛОВОК|АБЗАЦ|СПИСОК|НОМЕРА)\] *")
def formatted(text,style):
    result=[]
    for line in text.split("\n"):
        if line.strip() and line.strip()!="[СТРАНИЦА]":
            line=(f"[{style}] " if style else "")+STYLE.sub("",line)
        result.append(line)
    return "\n".join(result)

def page_lines(t,font,s,available):
    pars=[]
    number=0
    for raw in t.split("\n"):
        m=STYLE.match(raw)
        style=m[1] if m else ""
        body=raw[m.end():] if m else raw
        number=number+1 if style=="НОМЕРА" else 0
        prefix=""
        if body.strip():
            if number:prefix=str(number)+(". " if "." in font.glyphs else " ")
            if style=="СПИСОК":
                prefix=next((v+" " for v in ("-","–","•","—") if v in font.glyphs),"- ")
        pars.append((style,prefix,body))
    t="\n".join(prefix+body for _,prefix,body in pars)
    missing=font.missing(t)
    if missing: raise ValueError(tr("В почерке нет символов: ")+" ".join(missing[:70]))
    cache={}
    def char(c):
        if c not in cache: cache[c]=font.glyph(c,s.letter)
        return cache[c]
    def width(word):
        return sum(char(c)[1]+s.tracking for c in word)-s.tracking
    lines=[]
    for style,prefix,paragraph in pars:
        indent=width(prefix.rstrip())+s.tracking+s.word if prefix else 0
        x=10 if style=="АБЗАЦ" else indent
        if x>=available:raise ValueError(tr("Для отступа не хватает ширины страницы."))
        start=len(lines)
        line=[]
        for word in paragraph.split():
            w=width(word)
            if line and x+s.word+w>available: lines.append(line); line=[]; x=indent
            elif line: x+=s.word
            for c in word:
                st,cw=char(c)
                if cw+(indent if line else x)>available: raise ValueError((f"Character {c} exceeds line width." if EN else f"Символ «{c}» шире рабочей строки."))
                if line and x+cw>available: lines.append(line); line=[]; x=indent
                line.append((c,x,st)); x+=cw+s.tracking
        lines.append(line)
        if prefix:
            mark=[]
            pos=0
            for c in prefix.rstrip():
                st,cw=char(c)
                mark.append((c,pos,st))
                pos+=cw+s.tracking
            lines[start]=mark+lines[start]
        if style=="ЗАГОЛОВОК":
            for j in range(start,len(lines)):
                if lines[j]:
                    last,pos,_=lines[j][-1]
                    dx=(available-pos-char(last)[1])/2
                    lines[j]=[(c,x+dx,g) for c,x,g in lines[j]]
    return lines

def layout(t,font,s):
    valid(s); t=normalize(t)
    if not t.strip(): return [],[]
    # Same capacity for both physical leaf sides: no different pagination on alternating pages.
    spread=s.mode!="Одна страница"
    avail=s.width-(max(s.left,s.right)+s.inner if spread else s.left+s.right)
    capacity=int((s.height-s.top-s.bottom+1e-8)//s.pitch)
    lines=[]
    for block in re.sub(r"(?m)^[ \t]*\[СТРАНИЦА\][ \t]*$","\f",t).split("\f"):
        if not block.strip():continue
        if lines:lines.extend([[]]*((-len(lines))%capacity))
        else:lines.extend([[]]*s.skip)
        lines.extend(page_lines(block.strip("\n") if "\f" in t or "[СТРАНИЦА]" in t else block,font,s,avail))
    pages=[]; warnings=[]; boxes={}
    while lines and not lines[-1]: lines.pop()
    for start in range(0,len(lines),capacity):
        strokes=Page()
        count=0
        for row,line in enumerate(lines[start:start+capacity]):
            y=s.top+(row+1)*s.pitch
            for c,x,glyph in line:
                if c not in boxes:
                    boxes[c]=(bounds(glyph),sum(map(len,glyph)))
                (_,lo,_,hi),size=boxes[c]
                count+=size
                if count>300000: raise ValueError(tr("Слишком много точек на странице. Увеличь шаг строк или упрости почерк."))
                if not warnings and (y+lo<s.top-1e-6 or y+hi>s.height-s.bottom+1e-6):
                    warnings.append(tr("Штрихи заходят на поля. Проверь верх и низ листа."))
                if y+lo<0 or y+hi>s.height: raise ValueError(tr("Буквы выходят за физическую страницу. Уменьши их размер."))
                strokes.items.append((x,y,glyph))
        pages.append(strokes)
    if s.letter>=s.pitch: warnings.append(tr("Высота строчных букв не меньше шага строк: возможно наложение."))
    return pages,list(dict.fromkeys(warnings))

def jobs(pages,s,first=1,last=None):
    if last is None:last=len(pages)
    if not pages:return []
    if not 1<=first<=last<=len(pages):raise ValueError((f"Document has {len(pages)} pages. Check range." if EN else f"Документ содержит {len(pages)} стр. Проверь диапазон."))
    return [[(side,i+first-1) for side,i in job] for job in group_pages(range(last-first+1),s)]

def group_pages(pages,s):
    if s.mode=="Одна страница": return [[(0,i)] for i in range(len(pages))]
    if s.mode=="Только левая": return [[(0,i)] for i in range(len(pages))]
    if s.mode=="Только правая": return [[(1,i)] for i in range(len(pages))]
    result=[]; idx=0
    if s.mode in ("Начать справа","Начать слева") and pages: result.append([(int(s.mode=="Начать справа"),0)]); idx=1
    while idx<len(pages):
        pair=[(0,idx)]
        if idx+1<len(pages): pair.append((1,idx+1))
        result.append(pair); idx+=2
    return result

def extent(s):
    w=s.width if s.mode=="Одна страница" else 2*s.width+s.gap
    return w,s.height

def rotate(p,w,h,r):
    x,y=p
    return {0:(x,y),90:(h-y,x),180:(w-x,h-y),270:(y,w-x)}[r]

def job_strokes(pages,job,s):
    w,h=extent(s); out=[]
    for side,i in job:
        off=s.left if s.mode=="Одна страница" or side==0 else s.inner
        for stroke in pages[i]:
            q=[(x+off+side*(s.width+s.gap),y) for x,y in stroke]
            if any(not (0<=x<=w+1e-5 and 0<=y<=h+1e-5) for x,y in q): raise ValueError(tr("Штрих вне разворота."))
            out.append([rotate(p,w,h,s.rotation) for p in q])
    return out

def rows_for(pages,job,s):
    rows=[]
    for side,i in job:
        for _,y,glyph in pages[i].items:
            key=(i+1,round((y-s.top)/s.pitch))
            if not rows or rows[-1][:2]!=key:
                rows.append((*key,0))
            rows[-1]=(*key,rows[-1][2]+len(glyph))
    return rows

class Journal:
    def __init__(self,base,text,font,s,pages,jobs):
        import hashlib
        geometry={k:v for k,v in asdict(s).items() if k not in ("feed","max_x","max_y","z_feed","z_up","z_down")}
        data=json.dumps([normalize(text),font.glyphs,geometry,jobs],sort_keys=True)
        self.path=base/"progress"/(hashlib.sha256(data.encode()).hexdigest()+".json")
        self.rows=[rows_for(pages,j,s) for j in jobs]
        self.done=[0]*len(jobs)
        if self.path.exists():
            counts=json.loads(self.path.read_text("utf8"))
            if not isinstance(counts,list) or len(counts)!=len(jobs) or any(type(n)!=int or not 0<=n<=len(r) for n,r in zip(counts,self.rows)):
                raise ValueError(tr("Повреждён журнал ")+str(self.path))
            self.done=counts
    def mark(self,i,n):
        if not 0<=n<=len(self.rows[i]):raise ValueError(tr("Неверная строка"))
        new=self.done.copy()
        new[i]=n
        self.path.parent.mkdir(exist_ok=True)
        atomic(self.path,json.dumps(new))
        self.done=new
    def remaining(self,i):
        return self.rows[i][self.done[i]:]
    def offset(self,i):
        return sum(n for _,_,n in self.rows[i][:self.done[i]])
    def next_job(self):
        return next((i for i in range(len(self.rows)) if self.remaining(i)),None)
    def label(self,i):
        rows=self.remaining(i)
        if not rows:return tr("Готово") if self.rows[i] else tr("Пусто")
        page,row,_=rows[0]
        return (f"Page {page}, row {row}" if EN else f"Со стр. {page}, строка {row}")

def make_gcode(strokes,s,checkpoints=None):
    valid(s)
    if not strokes: raise ValueError(tr("На развороте нет текста."))
    w,h=extent(s)
    if s.rotation in (90,270): w,h=h,w
    if s.max_x<=0 or s.max_y<=0: raise ValueError((f"Set travel from red origin under Plotter. Required {w:g} × {h:g} mm." if EN else f"Вкладка «Плоттер» → укажи доступный ход X и Y от красной точки. Для этого разворота нужно {w:g} × {h:g} мм."))
    if w>s.max_x+1e-6 or h>s.max_y+1e-6: raise ValueError((f"Spread {w:g} × {h:g} mm exceeds work area." if EN else f"Разворот {w:g} × {h:g} мм не помещается в рабочую область."))
    up=f"G1G90 Z{s.z_up:g}F{s.z_feed:g}"
    down=f"G1G90 Z{s.z_down:g}F{s.z_feed:g}"
    g=["G21","G90",f"F{s.feed:g}",up]
    for number,stroke in enumerate(strokes,1):
        if len(stroke)<2:
            if checkpoints is not None:raise ValueError(tr("Неполный штрих"))
            continue
        if any(not(0<=x<=s.max_x+1e-6 and 0<=y<=s.max_y+1e-6) for x,y in stroke): raise ValueError(tr("Траектория за границами рабочей области."))
        x,y=stroke[0]
        g.extend([f"G0 X{x:.3f}Y{-y:.3f}F{s.feed:g}",down])
        g.extend(f"G1 X{x:.3f}Y{-y:.3f}F{s.feed:g}" for x,y in stroke[1:])
        g.append(up)
        if checkpoints is not None and number in checkpoints: checkpoints[number]=len(g)-1
    g.extend([up,"G90G0 X0Y0"])
    return "\n".join(g)+"\n"

def export_bundle(path,pages,queue,s):
    fd,tmp=tempfile.mkstemp(dir=Path(path).parent)
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp,"w",zipfile.ZIP_DEFLATED) as z:
            for i,job in enumerate(queue,1):
                strokes=job_strokes(pages,job,s)
                if not strokes:raise ValueError((f"Spread {i} empty. Check blank lines." if EN else f"Разворот {i} пуст. Проверь пустые строки."))
                label="-".join(str(n+1) for _,n in job)
                z.writestr(f"{i:04d}_pages_{label}.gcode",make_gcode(strokes,s))
        os.replace(tmp,path)
    finally:Path(tmp).unlink(missing_ok=True)

def document(path):
    p=Path(path); ext=p.suffix.lower()
    if ext==".docx":
        with zipfile.ZipFile(p) as z:
            if z.getinfo("word/document.xml").file_size>32*1024**2: raise ValueError(tr("Слишком большой документ DOCX."))
            root=ET.fromstring(z.read("word/document.xml"))
        w="{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        def paragraph(node):
            parts=[]
            for n in node.iter():
                if n.tag==w+"t":parts.append(n.text or "")
                elif n.tag==w+"tab":parts.append(" ")
                elif n.tag in (w+"br",w+"cr"):parts.append("\f" if n.get(w+"type")=="page" else "\n")
            return "".join(parts)
        body=root.find(w+"body")
        if body is None:raise ValueError(tr("Нет содержимого DOCX"))
        out=[]
        for node in body:
            if node.tag==w+"p":
                value=paragraph(node)
                prop=node.find(w+"pPr")
                if prop is not None and value.strip():
                    style=prop.find(w+"pStyle")
                    name=style.get(w+"val","").lower() if style is not None else ""
                    align=prop.find(w+"jc")
                    if name.startswith(("heading","title","заголовок")) or (align is not None and align.get(w+"val")=="center"):
                        value=formatted(value,"ЗАГОЛОВОК")
                out.append(value)
            elif node.tag==w+"tbl":
                for row in node.findall(w+"tr"):
                    out.append("   ".join(" ".join(paragraph(n) for n in cell.iter(w+"p")) for cell in row.findall(w+"tc")))
            else:out.extend(paragraph(n) for n in node.iter(w+"p"))
        return "\n".join(out).replace("\f","\n[СТРАНИЦА]\n")
    if ext==".rtf":
        try:from striprtf.striprtf import rtf_to_text
        except ImportError:raise ValueError(tr("Запусти InstallDocs.cmd для поддержки RTF."))
        return rtf_to_text(p.read_bytes().decode("latin1"),encoding="cp1251")
    if ext==".pdf":
        try: import fitz
        except ImportError: raise ValueError(tr("Для PDF установи PyMuPDF: python -m pip install pymupdf"))
        with fitz.open(p) as d:
            if d.needs_pass:raise ValueError(tr("PDF защищён паролем."))
            blocks=[page.get_text(sort=True).strip() for page in d]
            empty=[str(i+1) for i,x in enumerate(blocks) if not x]
            if empty and not messagebox.askyesno("PDF",tr("Нет текста на страницах ")+", ".join(empty[:20])+tr(". Пропустить их?")):return ""
            t="\n".join(x for x in blocks if x)
        if not t.strip(): raise ValueError(tr("В PDF не найден текст. Для сканов требуется OCR."))
        return t
    if ext!=".txt": raise ValueError(tr("Выбери TXT, DOCX или PDF."))
    if p.stat().st_size>16*1024**2: raise ValueError(tr("Текст больше 16 МБ."))
    raw=p.read_bytes()
    for enc in (("utf-16",) if raw.startswith((b"\xff\xfe",b"\xfe\xff")) else ("utf-8-sig","cp1251")):
        try: return raw.decode(enc)
        except UnicodeError: pass
    raise ValueError(tr("Не удалось распознать кодировку файла."))

FIELDS=[("width",tr("Ширина страницы, мм")),("height",tr("Высота страницы, мм")),("pitch",tr("Шаг строк, мм")),("left",tr("Левое поле, мм")),("right",tr("Правое поле, мм")),("top",tr("Верхнее поле, мм")),("bottom",tr("Нижнее поле, мм")),("inner",tr("Поле у корешка, мм")),("gap",tr("Промежуток страниц, мм")),("letter",tr("Высота строчных, мм")),("tracking",tr("Между буквами, мм")),("word",tr("Между словами, мм")),("feed",tr("Скорость XY, мм/мин")),("max_x",tr("Доступный ход X, мм")),("max_y",tr("Доступный ход Y, мм"))]
MODES=["Одна страница","Полный разворот","Начать справа","Начать слева","Только левая","Только правая"]
DISPLAY=dict(zip(MODES,["Single page","Full spread","Start right","Start left","Left only","Right only"] if EN else MODES))
class App:
    def __init__(self,root):
        self.rev=0; self.save_timer=None; self.resize_timer=None; self.running=False; self.changed=False
        self.root=root; root.title(tr("mizanPlotter - Write Easy 0.4.7")); root.geometry("1160x760"); root.minsize(890,600)
        p={}
        self.s=Settings(); self.font=None; self.fontpath=""; self.pages=[]; self.queue=[]; self.i=0; self.ready=False
        try:
            p=json.loads(PROFILE.read_text(encoding="utf8")); candidate=Settings(**p["settings"]); valid(candidate); self.s=candidate; self.fontpath=p.get("font","")
        except Exception: pass
        self.first=tk.StringVar(value="1"); self.last=tk.StringVar(value="")
        self.skip=tk.StringVar(value=str(self.s.skip))
        self.resume=0
        if not isinstance(p,dict):p={}
        self.presets=p.get("presets",{})
        if not isinstance(self.presets,dict):self.presets={}
        self.single=self.s.mode==MODES[0]
        menu=tk.Menu(root)
        file=tk.Menu(menu,tearoff=False);menu.add_cascade(label=tr("Документ"),menu=file)
        for label,action in [(tr("Открыть текст…"),self.open_doc),(tr("Добавить документ в конец…"),lambda:self.open_doc(True)),(tr("Сохранить TXT…"),self.save_txt),(tr("Открыть проект…"),self.load_project),(tr("Сохранить проект…"),self.save_project),(tr("Экспорт всех разворотов в ZIP…"),self.export_all)]:
            file.add_command(label=label,command=action)
        edit=tk.Menu(menu,tearoff=False);menu.add_cascade(label=tr("Правка"),menu=edit)
        edit.add_command(label=tr("Новая страница"),command=lambda:self.text.insert("insert","\n[СТРАНИЦА]\n"))
        edit.add_command(label=tr("Убрать пустые строки"),command=self.compact)
        styles=tk.Menu(menu,tearoff=False)
        menu.add_cascade(label=tr("Формат"),menu=styles)
        for label,key in [(tr("Заголовок по центру"),"ЗАГОЛОВОК"),(tr("Красная строка · 2 клетки"),"АБЗАЦ"),(tr("Маркированный список"),"СПИСОК"),(tr("Нумерованный список"),"НОМЕРА"),(tr("Обычный текст"),"")]:
            styles.add_command(label=label,command=lambda k=key:self.apply_style(k))
        lang=tk.Menu(menu,tearoff=False)
        menu.add_cascade(label="Language / Язык",menu=lang)
        for key,label in (("ru","Русский"),("en","English")):
            lang.add_command(label=label,command=lambda k=key:choose(self,k))
        menu.add_command(label="About" if EN else "О программе",command=lambda:about(root))
        root.config(menu=menu)
        top=ttk.Frame(root,padding=12); top.pack(fill="x")
        ttk.Label(top,text="mizanPlotter - Write Easy",font=("Segoe UI",16,"bold")).pack(side="left")
        ttk.Button(top,text=tr("Открыть документ"),command=self.open_doc).pack(side="right",padx=4)
        ttk.Button(top,text=tr("Загрузить почерк"),command=self.open_font).pack(side="right",padx=4)
        ttk.Button(top,text=tr("Демо симуляции"),command=self.demo).pack(side="right",padx=4)
        body=ttk.Panedwindow(root,orient="horizontal"); body.pack(fill="both",expand=True,padx=12,pady=4)
        left=ttk.Frame(body,padding=6); right=ttk.Frame(body,padding=6); body.add(left,weight=1); body.add(right,weight=2)
        editbar=ttk.Frame(left);editbar.pack(fill="x")
        ttk.Label(editbar,text=tr("Текст"),font=("Segoe UI",12,"bold")).pack(side="left")
        self.paste_btn=ttk.Button(editbar,text=tr("Вставить"),command=self.paste)
        self.paste_btn.pack(side="left",padx=6)
        self.counter=ttk.Label(editbar,text=tr("0 знаков"));self.counter.pack(side="right")
        editor=ttk.Frame(left); editor.pack(fill="both",expand=True,pady=5)
        self.text=tk.Text(editor,wrap="word",font=("Segoe UI",12),height=8,width=36,undo=True,exportselection=False)
        scroll=ttk.Scrollbar(editor,command=self.text.yview)
        scroll.pack(side="right",fill="y");self.text.pack(fill="both",expand=True)
        self.text.configure(yscrollcommand=scroll.set)
        self.text.bind("<<Modified>>",self.dirty)
        self.text.bind("<<Paste>>",self.paste)
        self.text.bind("<Shift-Insert>",self.paste)
        self.text.bind("<Control-KeyPress>",self.edit_key)
        self.menu=tk.Menu(self.text,tearoff=False)
        self.menu.add_command(label=tr("Вставить"),accelerator="Ctrl+V",command=self.paste)
        self.menu.add_command(label=tr("Выделить всё"),accelerator="Ctrl+A",command=self.select_all)
        for label,action in ((tr("Копировать"),"Copy"),(tr("Вырезать"),"Cut"),(tr("Отменить"),"Undo")):
            self.menu.add_command(label=label,command=lambda a=action:self.text.event_generate("<<"+a+">>"))
        self.text.bind("<Button-3>",self.context)
        root.after_idle(self.text.focus_set)
        self.fontlabel=ttk.Label(left,text=tr("Почерк не выбран"),wraplength=310); self.fontlabel.pack(anchor="w")
        notebook=ttk.Notebook(left); notebook.pack(fill="x",pady=6)
        a=ttk.Frame(notebook,padding=6); b=ttk.Frame(notebook,padding=6); notebook.add(a,text=tr("Тетрадь")); notebook.add(b,text=tr("Плоттер"))
        self.vars={}
        for i,(key,label) in enumerate(FIELDS):
            frame=a if i<12 else b; j=i if i<12 else i-12
            var=tk.StringVar(value=str(getattr(self.s,key))); self.vars[key]=var
            ttk.Label(frame,text=label).grid(row=j//2*2,column=j%2,sticky="w",padx=3)
            ttk.Entry(frame,textvariable=var,width=16).grid(row=j//2*2+1,column=j%2,sticky="ew",pady=(0,4),padx=3)
            var.trace_add("write",self.invalidate)
        self.mode=tk.StringVar(value=DISPLAY[self.s.mode]); self.rotation=tk.StringVar(value=str(self.s.rotation))
        row=ttk.Frame(left); row.pack(fill="x")
        ttk.Combobox(row,textvariable=self.mode,values=list(DISPLAY.values()),state="readonly",width=18).pack(side="left",fill="x",expand=True)
        ttk.Combobox(row,textvariable=self.rotation,values=["0","90","180","270"],state="readonly",width=5).pack(side="right")
        self.mode.trace_add("write",self.swap_sheet)
        self.mode.trace_add("write",self.invalidate); self.rotation.trace_add("write",self.invalidate)
        ttk.Button(left,text=tr("Сохранить профиль"),command=self.save_profile).pack(fill="x",pady=4)
        toolbar=ttk.Frame(right); toolbar.pack(fill="x")
        ttk.Button(toolbar,text=tr("Разместить текст"),command=self.generate).pack(side="left")
        ttk.Button(toolbar,text="←",command=lambda:self.step(-1)).pack(side="left",padx=4)
        self.pg=ttk.Label(toolbar,text=tr("Нет страниц")); self.pg.pack(side="left")
        ttk.Button(toolbar,text="→",command=lambda:self.step(1)).pack(side="left",padx=4)
        self.export_btn=ttk.Button(toolbar,text=tr("Экспорт G-code"),command=self.export,state="disabled"); self.export_btn.pack(side="right")
        self.sim_btn=ttk.Button(toolbar,text=tr("▶ Симуляция"),command=self.simulate,state="disabled")
        self.sim_btn.pack(side="right",padx=4)
        self.info=ttk.Label(right,text="",wraplength=550); self.info.pack(fill="x",pady=4)
        picks=ttk.Frame(right); picks.pack(fill="x")
        ttk.Label(picks,text=tr("Первый разворот")).pack(side="left")
        for label,mode in [(tr("Левая"),"Начать слева"),(tr("Обе"),"Полный разворот"),(tr("Правая"),"Начать справа")]:
            ttk.Button(picks,text=label,width=8,command=lambda m=mode:self.quick(m)).pack(side="left")
        ttk.Button(picks,text=tr("Поворот 90°"),command=self.turn).pack(side="left",padx=4)
        limits=ttk.Frame(right);limits.pack(fill="x",pady=4)
        for title,var in [(tr("Стр. с"),self.first),(tr("по"),self.last),(tr("Пропустить строк в начале"),self.skip)]:
            ttk.Label(limits,text=title).pack(side="left",padx=3)
            ttk.Entry(limits,textvariable=var,width=5).pack(side="left")
            var.trace_add("write",self.invalidate)
        ttk.Button(limits,text=tr("Все страницы"),command=self.all_pages).pack(side="left",padx=4)
        self.queue_btn=ttk.Button(right,text=tr("Очередь и продолжение"),command=self.show_queue)
        self.queue_btn.pack(side="bottom",fill="x")
        self.usb_btn=ttk.Button(right,text=tr("Написать через USB  •  проверка границ и запуск"),state="disabled",command=self.usb)
        self.usb_btn.pack(side="bottom",fill="x",pady=4)
        self.canvas=tk.Canvas(right,bg="#dfe5ec",highlightthickness=0); self.canvas.pack(fill="both",expand=True,pady=8); self.canvas.bind("<Configure>",self.resize); self.canvas.bind("<Button-1>",self.pick)
        self.status=ttk.Label(right,text=tr("Загрузи свой почерк GFont или JSON и вставь текст."),wraplength=650); self.status.pack(fill="x")
        if self.fontpath:
            try: self.set_font(self.fontpath)
            except Exception: self.fontpath=""
        self.draw()
        root.protocol("WM_DELETE_WINDOW",self.close)
        if DRAFT.exists():
            try:
                content=DRAFT.read_text(encoding="utf8")
                if content:
                    import hashlib
                    span=p.get("range")
                    if p.get("draft_key")==hashlib.sha256(content.encode()).hexdigest() and isinstance(span,list) and len(span)==3 and type(span[2]) is int:
                        self.first.set(span[0]);self.last.set(span[1]);self.resume=max(0,span[2])
                    self.text.insert("1.0",content)
                    self.text.edit_reset()
                    self.text.edit_modified(False)
                    self.counter.configure(text=(f"{len(content)} characters" if EN else f"{len(content)} знаков"))
                    self.status.configure(text=tr("Черновик восстановлен. Проверь поворот и выбери нужный разворот."))
            except (OSError,UnicodeError):
                self.status.configure(text=tr("Не удалось прочитать черновик."))
    def resize(self,event):
        if self.resize_timer:self.root.after_cancel(self.resize_timer)
        self.resize_timer=self.root.after(120,self.redraw)
    def redraw(self):
        self.resize_timer=None
        self.draw()
    def save_draft(self):
        self.save_timer=None
        if not self.changed:return True
        try:
            content=self.text.get("1.0","end-1c")
            if content:atomic(DRAFT,content)
            else:DRAFT.unlink(missing_ok=True)
            self.changed=False
            return True
        except (OSError,UnicodeError):
            self.status.configure(text=tr("Не удалось сохранить черновик. Скопируй текст перед выходом."))
            return False
    def close(self):
        if getattr(self,"usb_window",None) and self.usb_window.winfo_exists():
            self.usb_window.lift()
            return
        if self.root.grab_current() is not None:return
        self.dirty()
        if self.save_timer:self.root.after_cancel(self.save_timer)
        if not self.save_draft() and not messagebox.askyesno(tr("Черновик"),tr("Не удалось сохранить текст. Закрыть без сохранения?")):return
        try:
            self.read_settings()
            self.persist()
        except Exception as exc:
            if not messagebox.askyesno("Settings" if EN else "Настройки",str(exc)+("\nClose without saving settings?" if EN else "\nЗакрыть без сохранения настроек?")):return
        self.root.destroy()
    def invalidate(self,*_):
        self.rev+=1
        self.ready=False
        if hasattr(self,"queue_btn"):self.queue_btn.configure(text=tr("Очередь и продолжение"))
        if hasattr(self,"sim_btn"): self.sim_btn.configure(state="disabled")
        if hasattr(self,"usb_btn"): self.usb_btn.configure(state="disabled")
        if hasattr(self,"export_btn"): self.export_btn.configure(state="disabled")
        if hasattr(self,"status"): self.status.configure(text=tr("Настройки или текст изменены. Нажми «Разместить текст»."))
    def context(self,event):
        self.text.focus_set()
        if not self.text.tag_ranges("sel"):
            self.text.mark_set("insert",f"@{event.x},{event.y}")
        try:self.menu.tk_popup(event.x_root,event.y_root)
        finally:self.menu.grab_release()
        return "break"
    def select_all(self):
        self.text.tag_add("sel","1.0","end-1c")
        self.text.mark_set("insert","end-1c")
        return "break"
    def edit_key(self,e):
        if e.state & 8:return
        key=chr(e.keycode).lower() if self.root.tk.call("tk","windowingsystem")=="win32" and 65<=e.keycode<=90 else e.keysym.lower()
        if key in ("v","cyrillic_em","м"):return self.paste()
        if key in ("a","cyrillic_ef","ф"):return self.select_all()
        action={"c":"Copy","x":"Cut","z":"Undo","y":"Redo"}.get(key)
        if action:
            self.text.event_generate("<<"+action+">>")
            return "break"
    def paste(self,event=None):
        self.text.focus_set()
        try:value=self.root.clipboard_get()
        except tk.TclError:value=""
        if not value:
            self.status.configure(text=tr("В буфере нет текста. Выдели текст в документе и нажми Ctrl+C."))
            return "break"
        value=value.replace("\r\n","\n").replace("\r","\n").replace("\x00","")
        if not value:return "break"
        w=self.text
        sel=w.tag_ranges("sel")
        start,end=sel if sel else (w.index("insert"),w.index("insert"))
        w.edit_separator()
        w.mark_set("insert",start)
        w.replace(start,end,value)
        w.tag_remove("sel","1.0","end")
        w.edit_separator();w.see("insert")
        self.dirty()
        self.status.configure(text=(f"Characters pasted — {len(value)}. " if EN else f"Вставлено знаков — {len(value)}. ")+(tr("Нажми «Разместить текст».") if self.font else tr("Загрузи почерк и нажми «Разместить текст».")))
        return "break"
    def dirty(self,e=None):
        if self.text.edit_modified():
            self.invalidate()
            self.changed=True
            if self.save_timer:self.root.after_cancel(self.save_timer)
            self.save_timer=self.root.after(700,self.save_draft)
            n=self.text.count("1.0","end-1c","chars")
            self.counter.configure(text=(f"{n[0] if n else 0} characters" if EN else f"{n[0] if n else 0} знаков"))
            self.text.edit_modified(False)
    def all_pages(self):
        self.first.set("1");self.last.set("");self.skip.set("0")
        self.quick(self.mode.get())
    def turn(self):
        self.rotation.set(str((int(self.rotation.get())+90)%360))
        self.quick(self.mode.get())
    def quick(self,mode):
        self.mode.set(DISPLAY.get(mode,mode))
        try:
            self.read_settings()
            if self.font and self.text.get("1.0","end-1c").strip(): self.generate()
            else: self.draw()
        except Exception as e: messagebox.showerror(tr("Разворот"),str(e))
    def pick(self,e):
        if self.s.mode=="Одна страница":return
        for side,x1,y1,x2,y2 in getattr(self,"rects",[]):
            if x1<=e.x<=x2 and y1<=e.y<=y2:
                if self.i>0 and self.ready: return
                self.quick("Начать слева" if side==0 else "Начать справа")
                return
    def swap_sheet(self,*args):
        single=self.mode.get()==DISPLAY[MODES[0]]
        if self.single==single:return
        self.presets[str(self.single)]=[self.rotation.get(),self.vars["max_x"].get(),self.vars["max_y"].get()]
        self.single=single
        saved=self.presets.get(str(single))
        if isinstance(saved,list) and len(saved)==3 and saved[0] in ("0","90","180","270"):
            self.rotation.set(saved[0])
            self.vars["max_x"].set(saved[1])
            self.vars["max_y"].set(saved[2])
    def persist(self):
        import hashlib
        digest=hashlib.sha256(self.text.get("1.0","end-1c").encode()).hexdigest()
        atomic(PROFILE,json.dumps({"settings":asdict(self.s),"font":self.fontpath,"presets":self.presets,"draft_key":digest,"range":[self.first.get(),self.last.get(),self.i if self.ready else self.resume]},ensure_ascii=False,indent=2),encoding="utf8")
    def demo(self):
        try:
            from simulation import Playback,Simulator
            s=Settings(max_x=210,max_y=296,mode="Полный разворот",rotation=90)
            font=Font(font_from_file(BASE/"demo.json"))
            pages,_=layout("АБаб АБаб\nАБаб"+"\n"*39+"Баба АБаб\nАБаб",font,s)
            job=jobs(pages,s)[0]
            code=make_gcode(job_strokes(pages,job,s),s)
            self.viewer=Simulator(self.root,Playback(code),210,296,s,job,tr("Демо • обе страницы"))
            self.viewer.speed.set("2")
            self.viewer.toggle()
        except Exception as e:messagebox.showerror(tr("Демо"),str(e))
    def simulate(self):
        if not self.ready:return
        try:
            from simulation import Playback,Simulator
            from dataclasses import replace
            s=self.s; job=self.queue[self.i]
            w,h=extent(s)
            if s.rotation in (90,270):w,h=h,w
            points=self.active_points()
            if not points:raise ValueError(tr("На выбранном развороте нет штрихов."))
            code=make_gcode(points,replace(s,max_x=w,max_y=h))
            check=tr("Ход не задан") if not s.max_x or not s.max_y else tr("Вне рабочего поля") if w>s.max_x or h>s.max_y else tr("В пределах хода")
            self.viewer=Simulator(self.root,Playback(code),w,h,s,job,(f"{self.i+1} of {len(self.queue)} • {check}" if EN else f"{self.i+1} из {len(self.queue)}  •  {check}"))
        except Exception as e:messagebox.showerror(tr("Симуляция"),str(e))
    def active_points(self):
        if not self.logbook.remaining(self.i):
            raise ValueError(tr("Нет оставшихся строк. Открой очередь для выбора другой позиции."))
        return job_strokes(self.pages,self.queue[self.i],self.s)[self.logbook.offset(self.i):]

    def show_queue(self):
        if not self.ready:return messagebox.showinfo(tr("Очередь"),tr("Сначала размести текст."))
        book=self.logbook
        win=tk.Toplevel(self.root)
        win.title(tr("Очередь разворотов"))
        win.transient(self.root)
        win.grab_set()
        box=ttk.Frame(win,padding=16)
        box.pack(fill="both",expand=True)
        ttk.Label(box,text=tr("Выбери разворот и первую строку для письма"),font=("Segoe UI",12,"bold")).pack(anchor="w")
        tree=ttk.Treeview(box,columns=("job","pages","count","start"),show="headings",height=9,selectmode="browse")
        for col,title,w in zip(tree["columns"],["№",tr("Страницы документа"),tr("Строк готово"),tr("Продолжение")],[45,180,105,185]):
            tree.heading(col,text=title)
            tree.column(col,width=w)
        scroll=ttk.Scrollbar(box,command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(fill="both",expand=True,pady=8)
        scroll.place(in_=tree,relx=1,rely=0,relheight=1,anchor="ne")
        for i,j in enumerate(self.queue):
            names="  /  ".join(str(p+1)+(tr(" справа") if side else tr(" слева") if self.s.mode!="Одна страница" else "") for side,p in j)
            tree.insert("","end",iid=str(i),values=(i+1,names,f"{book.done[i]} / {len(book.rows[i])}",book.label(i)))
        pick=ttk.Combobox(box,state="readonly")
        pick.pack(fill="x")
        def select(event=None):
            if not tree.selection():return
            i=int(tree.selection()[0])
            pick["values"]=[(f"Page {p} · row {r}" if EN else f"Страница {p} · строка {r}") for p,r,_ in book.rows[i]]+[tr("Всё написано")]
            pick.current(book.done[i])
        tree.bind("<<TreeviewSelect>>",select)
        tree.selection_set(str(self.i))
        tree.see(str(self.i))
        select()
        ttk.Label(box,wraplength=500,text=tr("Строки считаются от верхнего поля. После остановки проверь последнюю строку на бумаге. Выбранная строка будет написана целиком. Серым показаны уже пройденные строки.")).pack(pady=12)
        def apply(next_one=False):
            if next_one:
                i=book.next_job()
                if i is None:return messagebox.showinfo(tr("Очередь"),tr("Всё написано."),parent=win)
            else:
                i=int(tree.selection()[0])
                n=pick.current()
                if n!=book.done[i]:
                    if not messagebox.askyesno(tr("Смена позиции"),(f"Spread {i+1}. Mark first {n} nonempty rows done? Remaining rows will be available for writing." if EN else f"Разворот {i+1}. Отметить первые {n} непустых строк как готовые? Остальные будут доступны для повторного письма."),parent=win):return
                    try: book.mark(i,n)
                    except OSError as e:return messagebox.showerror(tr("Журнал"),str(e),parent=win)
            self.i=i
            win.destroy()
            self.draw()
        ttk.Button(box,text=tr("Первый незавершённый"),command=lambda:apply(True)).pack(side="left")
        ttk.Button(box,text=tr("Применить и показать"),command=apply).pack(side="right")

    def usb(self):
        if not self.ready:return
        try:
            from usb import control
            points=self.active_points()
            book,i=self.logbook,self.i
            start=book.done[i]
            ends={}
            total=0
            for _,_,count in book.remaining(i):
                total+=count
                ends[total]=None
            if total!=len(points):raise ValueError(tr("Ошибка разбиения на строки"))
            code=make_gcode(points,self.s,ends)
            book.mark(i,start)
            marks={line:n for n,line in enumerate(ends.values(),start+1)}
            self.usb_window=control(self.root,code,points,self.info.cget("text")+" · "+book.label(i),marks,lambda n:book.mark(i,n),self.draw)
        except Exception as e: messagebox.showerror("USB",str(e))
    def read_settings(self):
        candidate=Settings(**asdict(self.s))
        for k,v in self.vars.items(): setattr(candidate,k,float(v.get().replace(",",".")))
        candidate.skip=int(self.skip.get() or 0); candidate.mode=MODES[list(DISPLAY.values()).index(self.mode.get())]; candidate.rotation=int(self.rotation.get()); valid(candidate); self.s=candidate
    def save_profile(self):
        try:
            self.read_settings(); self.persist(); self.status.configure(text=tr("Профиль сохранён."))
        except Exception as e: messagebox.showerror(tr("Ошибка"),str(e))
    def set_font(self,p):
        self.font=Font(font_from_file(p)); self.fontpath=str(p)
        self.fontlabel.configure(text=(f"{Path(p).name} • {len(self.font.glyphs)} characters" if EN else f"{Path(p).name} • {len(self.font.glyphs)} символов")); self.invalidate()
    def open_font(self):
        p=filedialog.askopenfilename(filetypes=[(tr("Почерки"),"*.gfont *.json"),(tr("Все файлы"),"*.*")])
        if p:
            try: self.set_font(p)
            except Exception as e: messagebox.showerror(tr("Почерк"),str(e))
    def apply_style(self,style):
        w=self.text
        if w.tag_ranges("sel"):
            a=w.index("sel.first linestart")
            b=w.index("sel.last -1c lineend")
        else:
            a=w.index("insert linestart")
            b=w.index("insert lineend")
        result=formatted(w.get(a,b),style)
        w.edit_separator()
        w.replace(a,b,result)
        w.edit_separator()
        w.tag_remove("sel","1.0","end")
        w.tag_add("sel",a,f"{a}+{len(result)}c")
        self.dirty()

    def compact(self):
        content=self.text.get("1.0","end-1c")
        self.text.edit_separator()
        self.text.replace("1.0","end-1c","\n".join(line.strip() for line in content.splitlines() if line.strip()))
        self.text.edit_separator()
    def save_txt(self):
        path=filedialog.asksaveasfilename(defaultextension=".txt",filetypes=[(tr("Текст"),"*.txt")])
        if path:
            try:atomic(path,self.text.get("1.0","end-1c"))
            except Exception as e:messagebox.showerror(tr("Текст"),str(e))
    def save_project(self):
        try:
            self.read_settings()
            path=filedialog.asksaveasfilename(defaultextension=".tplot",filetypes=[("mizanPlotter","*.tplot")])
            if not path:return
            obj=dict(version=1,text=self.text.get("1.0","end-1c"),settings=asdict(self.s),font=Path(self.fontpath).name if self.fontpath else "",first=self.first.get(),last=self.last.get(),index=self.i if self.ready else 0)
            atomic(path,json.dumps(obj,ensure_ascii=False))
            self.status.configure(text=tr("Проект сохранён. Для переноса понадобится тот же файл почерка."))
        except Exception as e:messagebox.showerror(tr("Проект"),str(e))
    def load_project(self):
        path=filedialog.askopenfilename(filetypes=[("mizanPlotter","*.tplot")])
        if not path:return
        try:
            obj=json.loads(Path(path).read_text(encoding="utf8"))
            candidate=Settings(**obj["settings"]);valid(candidate)
            if obj["version"]!=1 or not isinstance(obj["text"],str) or not isinstance(obj["font"],str) or type(obj["index"])!=int:raise ValueError(tr("Повреждён проект"))
            first=int(obj["first"]);last=int(obj["last"]) if obj["last"] else ""
            if self.text.get("1.0","end-1c").strip() and not messagebox.askyesno(tr("Проект"),tr("Заменить текущий текст и настройки?")):return
            self.mode.set(DISPLAY[candidate.mode])
            candidate.max_x=float(self.vars["max_x"].get().replace(",",".")) if "max_x" in self.vars else self.s.max_x
            candidate.max_y=float(self.vars["max_y"].get().replace(",",".")) if "max_y" in self.vars else self.s.max_y
            valid(candidate)
            self.s=candidate
            for key,v in self.vars.items():v.set(str(getattr(candidate,key)))
            self.skip.set(str(candidate.skip));self.mode.set(DISPLAY[candidate.mode]);self.rotation.set(str(candidate.rotation))
            self.first.set(str(first));self.last.set(str(last))
            self.text.replace("1.0","end-1c",obj["text"]);self.dirty()
            self.resume=max(0,obj["index"])
            if self.font and Path(self.fontpath).name==obj["font"]:self.generate()
            else:
                self.font=None;self.fontpath="";self.fontlabel.configure(text=tr("Загрузи почерк ")+obj["font"])
                self.draw()
        except Exception as e:messagebox.showerror(tr("Проект"),str(e))
    def export_all(self):
        if not self.ready:return messagebox.showinfo(tr("Экспорт"),tr("Сначала размести текст."))
        if not messagebox.askokcancel(tr("Оси"),tr("Архив использует X+ вправо и Y− вниз независимо от настройки USB. Продолжить?")):return
        if any(self.logbook.done) and not messagebox.askyesno(tr("Полный архив"),tr("Архив включает уже написанные строки. Для продолжения используй экспорт текущего разворота. Создать полный архив?")):return
        path=filedialog.asksaveasfilename(defaultextension=".zip",filetypes=[(tr("Архив"),"*.zip")])
        if not path:return
        try:
            export_bundle(path,self.pages,self.queue,self.s)
            self.status.configure(text=tr("Архив сохранён. Запускай каждый файл отдельно после проверки нуля."))
        except Exception as e:messagebox.showerror(tr("Экспорт"),str(e))
    def open_doc(self,append=False):
        p=filedialog.askopenfilename(filetypes=[(tr("Документы"),"*.txt *.docx *.pdf *.rtf"),(tr("Все файлы"),"*.*")])
        if p:
            try:
                content=document(p)
                if not content.strip() or "\x00" in content: raise ValueError(tr("Документ пуст или содержит двоичные данные."))
                if append and self.text.get("1.0","end-1c").strip():
                    self.text.edit_separator();self.text.insert("end-1c","\n"+content);self.text.edit_separator();self.dirty();self.last.set("");return
                if self.text.get("1.0","end-1c").strip() and not messagebox.askyesno(tr("Документ"),tr("Заменить текущий текст? Отменить замену можно сочетанием Ctrl+Z.")):return
                self.text.edit_separator()
                self.first.set("1");self.last.set("");self.skip.set("0");self.resume=0
                self.text.replace("1.0","end-1c",content)
                self.text.edit_separator()
                self.dirty()
            except Exception as e: messagebox.showerror(tr("Документ"),str(e))
    def generate(self):
        if self.running:
            self.pending=True
            return
        try:
            self.dirty()
            self.read_settings()
            if not self.font: raise ValueError(tr("Сначала загрузи почерк GFont или JSON."))
            text=self.text.get("1.0","end-1c")
            if not text.strip():raise ValueError(tr("Вставь текст или открой документ."))
            if self.s.skip and int(self.first.get() or 1)!=1:raise ValueError(tr("Пропуск строк относится к первой странице документа. Обнули его для диапазона."))
            self.invalidate()
            self.pages=[];self.queue=[]
            self.draw()
            self.running=True;self.pending=False
            rev=self.rev; font=self.font; settings=Settings(**asdict(self.s))
            result=queue.Queue()
            def worker():
                try: result.put(layout(text,font,settings))
                except Exception as exc: result.put(str(exc))
            self.status.configure(text=tr("Размещаю текст по страницам…"))
            threading.Thread(target=worker,daemon=True).start()
            self.root.after(40,self.collect,rev,result)
        except Exception as exc:
            self.running=False
            self.invalidate()
            messagebox.showerror(tr("Разметка"),str(exc))
    def collect(self,rev,result):
        if result.empty():
            self.root.after(40,self.collect,rev,result)
            return
        self.running=False
        if self.pending:
            self.generate()
            return
        if rev!=self.rev:return
        try:
            value=result.get()
            if isinstance(value,str):raise ValueError(value)
            self.pages,warnings=value
            self.queue=jobs(self.pages,self.s,int(self.first.get() or 1),int(self.last.get()) if self.last.get() else None); self.i=min(self.resume,max(0,len(self.queue)-1));self.resume=0
            self.logbook=Journal(BASE,self.text.get("1.0","end-1c"),self.font,self.s,self.pages,self.queue)

            if any(self.logbook.done):
                warnings.append(tr("Восстановлены отметки. Сверь позицию с тетрадью."))
                if not self.logbook.remaining(self.i):
                    nxt=self.logbook.next_job()
                    if nxt is not None:self.i=nxt
            try: self.persist()
            except OSError: warnings.append(tr("Не удалось сохранить профиль в папку приложения."))
            self.ready=bool(self.queue)
            self.sim_btn.configure(state="normal" if self.ready else "disabled")
            self.export_btn.configure(state="normal" if self.ready else "disabled"); self.usb_btn.configure(state="normal" if self.ready else "disabled")
            self.status.configure(text=(f"{len(self.pages)} pages, {len(self.queue)} placements. " if EN else f"{len(self.pages)} страниц, {len(self.queue)} укладок. ")+(" ".join(warnings) if warnings else tr("Проверь сетку и поля.")))
            self.draw()
        except Exception as e: self.invalidate(); messagebox.showerror(tr("Разметка"),str(e))
    def step(self,d):
        if self.queue and self.ready: self.i=max(0,min(self.i+d,len(self.queue)-1)); self.draw()
    def draw(self):
        if not hasattr(self,"canvas"): return
        c=self.canvas; c.delete("all"); s=self.s
        w,h=extent(s); ww,hh=(h,w) if s.rotation in (90,270) else (w,h)
        scale=min(max(1,c.winfo_width()-28)/max(ww,1),max(1,c.winfo_height()-28)/max(hh,1))
        ox=(c.winfo_width()-ww*scale)/2; oy=(c.winfo_height()-hh*scale)/2
        def xy(p):
            x,y=rotate(p,w,h,s.rotation); return (ox+x*scale,oy+y*scale)
        self.rects=[]
        planned=dict(self.queue[self.i]) if self.ready and self.queue else ({1:0} if s.mode in ("Начать справа","Только правая") else {0:0,1:1} if s.mode=="Полный разворот" else {0:0})
        names={0:[tr("слева"),tr("справа")],90:[tr("сверху"),tr("снизу")],180:[tr("справа"),tr("слева")],270:[tr("снизу"),tr("сверху")]}[s.rotation]
        summary=" • ".join((f"p. {num+1} {names[side]}" if EN else f"стр. {num+1} {names[side]}") for side,num in planned.items()) if s.mode!="Одна страница" else tr("Один лист")
        self.info.configure(text=(f"{ww:g} × {hh:g} mm • {s.rotation}° • {summary} • red dot = XY origin" if EN else f"{ww:g} × {hh:g} мм  •  {s.rotation}°  •  {summary}  •  красная точка = ноль XY"))
        for side in range(1 if s.mode=="Одна страница" else 2):
            x0=side*(s.width+s.gap)
            poly=[xy(p) for p in [(x0,0),(x0+s.width,0),(x0+s.width,h),(x0,h)]]
            c.create_polygon(*[v for p in poly for v in p],fill="#fffdf5" if side in planned else "#ced6de",outline="#95a7bb")
            xs,ys=zip(*poly); self.rects.append((side,min(xs),min(ys),max(xs),max(ys)))
            if side not in planned or not self.ready:
                c.create_text(sum(xs)/4,sum(ys)/4,text=tr("Пропустить") if side not in planned else tr("Начало") if planned[side]==0 else tr("Продолжение"),fill="#36465b",font=("Segoe UI",13,"bold"))
                continue
            if s.pitch>0 and s.width/s.pitch<400 and s.height/s.pitch<400:
                j=0
                while j<=s.width:
                    c.create_line(*xy((x0+j,0)),*xy((x0+j,h)),fill="#dbe4ed"); j+=5
                j=0
                while j<=h:
                    c.create_line(*xy((x0,j)),*xy((x0+s.width,j)),fill="#dbe4ed"); j+=5
                j=s.top+s.pitch
                while j<=h-s.bottom+1e-6:
                    c.create_line(*xy((x0,j)),*xy((x0+s.width,j)),fill="#b1c6de"); j+=s.pitch
        if self.queue and self.ready:
            self.pg.configure(text=f"{self.i+1} / {len(self.queue)}")
            book=self.logbook
            self.queue_btn.configure(text=(f"Queue and resume • {book.label(self.i)} • {book.done[self.i]} of {len(book.rows[self.i])} done" if EN else f"Очередь и продолжение   •   {book.label(self.i)}   •   готово {book.done[self.i]} из {len(book.rows[self.i])}"))
            offset=book.offset(self.i)
            for idx,stroke in enumerate(job_strokes(self.pages,self.queue[self.i],s)):
                if len(stroke)>1:
                    coords=[v for x,y in stroke for v in (ox+x*scale,oy+y*scale)]
                    c.create_line(*coords,fill="#a3aab4" if idx<offset else "#183d86",width=max(.65,scale*.20),capstyle="round",joinstyle="round")
        else: self.pg.configure(text=tr("Нет страниц"))
        c.create_oval(ox-3,oy-3,ox+3,oy+3,fill="#d43e48",outline="")
    def export(self):
        if not self.ready: return
        try:
            code=make_gcode(self.active_points(),self.s)
            if not messagebox.askyesno(tr("Проверка"),tr("Экспорт не учитывает настройку осей USB! G-code использует Z0 для подъёма и Z4 для опускания. Нулевая точка — красная отметка на предпросмотре. Проверь размер укладки и сначала протестируй на отдельном листе. Сохранить?")): return
            p=filedialog.asksaveasfilename(defaultextension=".gcode",initialfile=f"mizan-{self.i+1:03}.gcode",filetypes=[("G-code","*.gcode")])
            if p: atomic(p,code,encoding="ascii"); self.status.configure(text=tr("G-code сохранён. Открой его в проверенном отправителе KDraw."))
        except Exception as e: messagebox.showerror(tr("Экспорт"),str(e))
if __name__=="__main__":
    while True:
        root=tk.Tk()
        app=App(root)
        root.mainloop()
        if not getattr(app,"restart",False):break
        import sys
        os.execl(sys.executable,sys.executable,str(Path(__file__).resolve()))
