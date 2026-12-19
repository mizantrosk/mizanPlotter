from language import EN,tr
import json,time,threading,queue,re
import tkinter as tk
from tkinter import ttk,messagebox
from pathlib import Path
AXES=Path(__file__).with_name("axes.txt")
OPTIONS=("X+","X-","Y+","Y-")
def mapped(x,y,axes):
    a,b=axes
    if a not in OPTIONS or b not in OPTIONS or a[0]==b[0]:
        raise ValueError(tr("Выбери разные оси X и Y."))
    v={k[0]:n if k[1]=="+" else -n for k,n in zip(axes,(x,y))}
    return f"X{v['X']:.3f} Y{v['Y']:.3f}"

def transform(lines,axes):
    result=[]
    for line in lines:
        if "X" in line or "Y" in line:
            line,n=re.subn(r"X(-?[0-9.]+) *Y(-?[0-9.]+)",lambda m:mapped(float(m[1]),-float(m[2]),axes),line)
            if n!=1:raise ValueError(tr("Неизвестный формат координат"))
        result.append(line)
    return result

def probe(axis,axes):
    return ["G21","G90","G1 "+mapped(3 if axis==0 else 0,3 if axis==1 else 0,axes)+" F120","G1 X0 Y0 F120"]

def frame(points):
    pts=[p for st in points for p in st]
    if not pts: raise ValueError(tr("На этом развороте нет текста"))
    x,y=zip(*pts); l,r,t,b=min(x),max(x),min(y),max(y)
    return [(l,t),(r,t),(r,b),(l,b),(l,t)]
def dry(points):
    return ["G21","G90","G1 Z0 F5000"]+[f"G1 X{x:.3f} Y{-y:.3f} F1200" for x,y in frame(points)]+["G1 X0 Y0 F1200"]

def packets(lines,fast,marks):
    buf=bytearray()
    count=0
    feed=None
    for i,line in enumerate(lines):
        match=fast and re.fullmatch(r"G1 (X[-0-9.]+) (Y[-0-9.]+)(F[0-9.]+)",line)
        if not match or (marks and i in marks):
            if count:yield i-1,bytes(buf),count
            buf.clear()
            count=0
            feed=None
            yield i,None,1
            continue
        x,y,f=match.groups()
        data=("G1"+x+y+("" if f==feed else f)+"\n").encode("ascii")
        feed=f
        if count and len(buf)+len(data)>96:
            yield i-1,bytes(buf),count
            buf.clear()
            count=0
        buf.extend(data)
        count+=1
    if count:yield len(lines)-1,bytes(buf),count

class Link:
    def __init__(self,port):
        self.p=port
        self.stop=threading.Event()
        self.lock=threading.Lock()
        self.reset_ok=False
        self.finish_row=threading.Event()
    def write(self,data):
        with self.lock:
            if self.stop.is_set():raise RuntimeError(tr("Остановлено"))
            n=self.p.write(data)
            if n is not None and n!=len(data):raise IOError(tr("Неполная отправка в COM-порт"))
    def close(self):
        try:self.p.close()
        except OSError:pass
    def read(self):
        if self.stop.is_set(): raise RuntimeError(tr("Остановлено. Проверь ручку и заново установи ноль."))
        s=self.p.readline().decode("ascii","replace").strip()
        if self.stop.is_set():raise RuntimeError(tr("Остановлено"))
        if s.startswith(("<Alarm","<Hold","<Door","<Check","<Sleep")):raise RuntimeError(s)
        if s.lower().startswith(("error","alarm","grbl")): raise RuntimeError(s)
        return s
    def idle(self,seconds=5):
        end=time.monotonic()+seconds
        while time.monotonic()<end:
            self.write(b"?")
            for _ in range(5):
                line=self.read()
                if line.startswith("<Idle|") or line.startswith("<Idle,"): return line
                if line.startswith("<"):
                    if not line.startswith("<Run"): raise RuntimeError(line)
                    break
            time.sleep(.1)
        raise RuntimeError(tr("Нет ответа Idle от Grbl. Проверь порт и протокол."))
    def send(self,line):
        if self.stop.is_set(): raise RuntimeError(tr("Остановлено"))
        self.write((line+"\n").encode("ascii"))
        end=time.monotonic()+15
        while time.monotonic()<end:
            if self.read()=="ok": return
        raise RuntimeError(tr("Нет подтверждения команды ")+line)
    def limits(self):
        self.idle()
        self.write(b"$$\n")
        end=time.monotonic()+6
        vals={}
        while time.monotonic()<end:
            line=self.read()
            m=re.match(r"^\$(110|111|120|121)=([0-9.]+)",line)
            if m:vals[m[1]]=m[2]
            if line=="ok":
                return tr("Пределы контроллера • ")+ " · ".join(
                    (f"{axis} {vals.get(v,'?')} mm/min, {vals.get(a,'?')} mm/s²" if EN else f"{axis} {vals.get(v,'?')} мм/мин, {vals.get(a,'?')} мм/с²")
                    for axis,v,a in [("X","110","120"),("Y","111","121")])
        raise RuntimeError(tr("Нет ответа на чтение настроек"))
    def run(self,lines,progress,marks=None,save=None,fast=False):
        self.idle()
        started=time.monotonic()
        last=-50
        for i,data,count in packets(lines,fast,marks):
            if data is None:self.send(lines[i])
            else:
                self.write(data)
                for _ in range(count):
                    end=time.monotonic()+15
                    while time.monotonic()<end:
                        if self.read()=="ok":break
                    else:raise RuntimeError(tr("Нет подтверждения пакета USB"))
            if marks and i in marks:
                self.idle(60)
                if self.stop.is_set():raise RuntimeError(tr("Остановлено"))
                save(marks[i])
                progress((f"Rows completed — {marks[i]}" if EN else f"Готово строк на развороте — {marks[i]}"))
                if self.finish_row.is_set():return True
            if i-last>=50:
                last=i
                progress((f"Commands accepted {i+1} of {len(lines)} · {time.monotonic()-started:.1f} s" if EN else f"Принято команд {i+1} из {len(lines)} · {time.monotonic()-started:.1f} с"))
        self.idle(60)
    def abort(self):
        self.stop.set()
        with self.lock:
            if self.reset_ok:return True
            try:
                self.reset_ok=self.p.write(b"!\x18") in (2,None)
            except Exception:self.reset_ok=False

            return self.reset_ok

def remaining_code(lines,marks,done):
    if done is None:return lines,marks
    start=next(i+1 for i,n in marks.items() if n==done)
    return lines[:4]+lines[start:],{i-start+4:n for i,n in marks.items() if i>=start}

def usb_options():
    try:
        opts=json.loads(AXES.with_suffix(".json").read_text("utf8"))
        if isinstance(opts,dict):return opts
    except (OSError,ValueError,TypeError):pass
    return {}

def save_options(port,fast,pair=None):
    path=AXES.with_suffix(".json")
    temp=path.with_suffix(".tmp")
    if pair:mapped(0,0,pair)
    temp.write_text(json.dumps(dict(port=port,fast=fast,axes=pair)),"utf8")
    temp.replace(path)

def control(parent,code,points,title,marks=None,save=None,refresh=None):
    try:
        import serial
        from serial.tools import list_ports
    except ImportError:
        messagebox.showerror("USB",tr("Установи pyserial через InstallUSB.cmd"));return
    ports=[p.device for p in list_ports.comports()]
    win=tk.Toplevel(parent); win.title(tr("Плоттер • ")+title);win.transient(parent);win.grab_set()
    box=ttk.Frame(win,padding=16);box.pack(fill="both",expand=True)
    ttk.Label(box,text=title,font=("Segoe UI",11,"bold"),wraplength=485).pack(anchor="w")
    ttk.Label(box,text=tr("Закрой KDraw. Установи ручку над красной точкой всего разворота.\nПроверь, что Z0 поднимает ручку, а Z4 опускает её.\nПроба обходит границы текста и возвращается к нулю."),wraplength=460).pack(pady=8,anchor="w")
    prefs=usb_options()
    sel=ttk.Combobox(box,values=ports); sel.set(prefs["port"] if prefs.get("port") in ports else "COM3" if "COM3" in ports else (ports[0] if ports else "COM3"));sel.pack(fill="x")
    status=tk.StringVar(value=tr("Отключено • 115200"))
    log=ttk.Label(box,textvariable=status,wraplength=440);log.pack(pady=10)
    q=queue.Queue(); state=dict(link=None,busy=False,phase=0)
    fast=tk.BooleanVar(value=prefs.get("fast") is True)
    opts=ttk.Frame(box);opts.pack(fill="x")
    boost=ttk.Checkbutton(opts,text=tr("Быстрый USB · пакеты до 96 байт"),variable=fast)
    boost.pack(side="left")
    def query():
        if state["busy"] or state["phase"]!=1:return
        state["busy"]=True
        enable()
        status.set(tr("Читаю пределы без изменения настроек…"))
        threading.Thread(target=work,args=(1,sel.get(),pair_now(),"limits"),daemon=True).start()
    diag=ttk.Button(opts,text=tr("Пределы скорости"),command=query)
    diag.pack(side="right")
    buttons=[]
    checked=set()
    axes=[tk.StringVar(value=v) for v in ("X+","Y-")]
    try:
        pair=prefs.get("axes") or AXES.read_text("ascii").split()
        mapped(0,0,pair)
        for var,v in zip(axes,pair):var.set(v)
    except (OSError,ValueError):pass
    tests=[]; combos=[]; jogs=[]
    def pair_now():return tuple(v.get() for v in axes)
    def reset_tests(*args):
        checked.clear()
        for i,b in enumerate(tests):b.configure(text=(tr("Вправо"),tr("Вниз"))[i]+tr(" 3 мм"))
        enable()
    def direct():
        return not state["busy"] and state["phase"]==2 and checked=={0,1}
    def enable():
        for i,b in enumerate(buttons): b.configure(state="normal" if not state["busy"] and state["phase"]==i and (i!=2 or len(checked)==2) else "disabled")
        for group,phase,mode in [(tests,2,"normal"),(combos,2,"readonly"),(jogs,1,"normal")]:
            for b in group:b.configure(state=mode if state["phase"]==phase and not state["busy"] else "disabled")
        diag.configure(state="normal" if not state["busy"] and state["phase"]==1 else "disabled")
        boost.configure(state="disabled" if state["busy"] else "normal")
        back.configure(state="disabled" if state["busy"] else "normal")
        if not state["busy"]:
            pause.configure(text=tr("Строка завершена") if state.get("paused") else tr("Письмо завершено") if state["phase"]==4 else tr("Остановиться после строки"))
        buttons[3].configure(text=tr("Продолжить со следующей строки") if state.get("paused") else tr("4. Написать выбранный разворот"))
        if direct():
            buttons[3].configure(state="normal",text="Write without dry run" if EN else "Писать без обхода")
        pause.configure(state="normal" if state["busy"] and state["phase"]==3 else "disabled")
        sel.configure(state="disabled" if state["busy"] or state["phase"] else "normal")
    def work(phase,port,pair,extra=None):
        try:
            if phase==0:
                p=serial.Serial(port,115200,timeout=.15,write_timeout=1)
                state["link"]=Link(p); time.sleep(2);p.reset_input_buffer()
                answer=state["link"].idle()
                q.put(("done",tr("Grbl готов • ")+answer))
            else:
                ln=state["link"]
                if extra=="limits":
                    q.put(("limits",ln.limits()))
                    return
                if extra:
                    ln.run(extra,lambda _:None)
                    q.put(("extra",tr("Движение завершено")))
                    return
                lines=["G21","G90","G92 X0 Y0","G1 Z0 F5000"] if phase==1 else dry(points) if phase==2 else code.splitlines()
                if phase in (2,3):lines=transform(lines,pair)
                checkpoints=None
                if phase==3:
                    lines,checkpoints=remaining_code(lines,marks,state.get("done"))
                def record(n):
                    save(n)
                    state["done"]=n
                started=time.monotonic()
                paused=ln.run(lines,lambda t:q.put(("msg",t)),checkpoints,record,phase==3 and state.get("fast",False))
                elapsed=time.monotonic()-started
                if paused:
                    n=state["done"]
                    if n==max(marks.values()):
                        q.put(("done",tr("Все строки готовы. Ручка в конце строки. Перед новой работой проверь ноль.")))
                    else:
                        q.put(("paused",(f"Paused after {elapsed:.1f} s. Completed {n} rows. Keep paper and pen in place." if EN else f"Пауза через {elapsed:.1f} с. Готово строк — {n}. Для продолжения оставь ручку и тетрадь на месте.")))
                    return
                q.put(("done",["",tr("Ноль XY задан. Убедись, что ручка поднята."),tr("Проба завершена. Если границы верны, можно писать."),(f"Done in {elapsed:.1f} s. Close and select next spread." if EN else f"Готово за {elapsed:.1f} с. Закрой окно и выбери следующий разворот.")][phase]))
        except Exception as e:
            info=str(e)
            if state["link"] and phase and extra!="limits":
                ok=state["link"].abort()
                info+=tr(". Проверь положение и задай ноль заново.") if ok else tr(". Сброс не подтверждён. Проверь устройство и питание.")
            q.put(("error",info))
    def start(i):
        skip=i==3 and direct()
        if not skip and (state["busy"] or state["phase"]!=i):return
        if i==2 and len(checked)!=2:return
        if skip:
            prompt="Write WITHOUT dry run? Check origin, pen lift, paper and clear path." if EN else "Писать БЕЗ обхода? Проверь ноль, подъём ручки, положение тетради и свободный ход."
            if not messagebox.askyesno("USB",prompt,parent=win,default="no"):return
        elif i and not messagebox.askokcancel(tr("Подтверждение"),["",tr("Задать текущий ноль XY и поднять ручку до Z0? Проверь калибровку Z."),tr("Ручка поднята и путь свободен? Начать обход?"),tr("Положение тетради и ручки не менялось, питание и связь не прерывались? Продолжить без перенастройки нуля?") if state.get("paused") else tr("Проба совпала с тетрадью и ручка вернулась к нулю? Начать письмо?")][i],parent=win): return
        if i==1:reset_tests()
        if i==3:
            try:save_options(sel.get(),fast.get(),pair_now())
            except OSError as e:return messagebox.showerror(tr("Оси"),str(e),parent=win)
        if i==3:
            state["phase"]=3
            state["link"].finish_row.clear()
            state["paused"]=False
        state["fast"]=fast.get()
        state["writing"]=i==3
        state["busy"]=True;enable();status.set(tr("Ожидание контроллера…"))
        threading.Thread(target=work,args=(i,sel.get(),pair_now()),daemon=True).start()
    for i,name in enumerate([tr("1. Подключить USB"),tr("2. Задать ноль XY и поднять ручку"),("3. Optional dry run" if EN else "3. Проверить границы (по желанию)"),tr("4. Написать выбранный разворот")]):
        b=ttk.Button(box,text=name,command=lambda i=i:start(i));b.pack(fill="x",pady=3);buttons.append(b)
    def move(idx):
        phase=state["phase"]
        if state["busy"] or phase!=(1 if idx>=2 else 2):return
        if idx<2:
            try:lines=probe(idx,pair_now())
            except ValueError as e:return messagebox.showerror(tr("Оси"),str(e),parent=win)
            checked.discard(idx)
            msg=tr("Ручка поднята и есть запас 5 мм во все стороны? Проба на 3 мм с возвратом.")
        else:
            key=OPTIONS[idx-2]
            lines=["G21","G91","G1 "+key[0]+("-" if key[1]=="-" else "")+"1 F120","G90"]
            msg=tr("Ручка поднята и путь свободен? Сдвиг на 1 мм по ")+key+tr(" без возврата.")
        if not messagebox.askokcancel(tr("Проверка"),msg,parent=win):return enable()
        state.update(busy=True,idx=idx)
        enable()
        threading.Thread(target=work,args=(phase,"",pair_now(),lines),daemon=True).start()
    row=ttk.Frame(box);row.pack(fill="x",before=buttons[1])
    ttk.Label(row,text=tr("До нуля · 1 мм")).pack(side="left")
    for j,key in enumerate(OPTIONS):
        b=ttk.Button(row,text=key,width=6,command=lambda j=j:move(j+2))
        b.pack(side="left",padx=3);jogs.append(b)
    row=ttk.Frame(box);row.pack(fill="x",before=buttons[2],pady=4)
    for j,var in enumerate(axes):
        c=ttk.Combobox(row,textvariable=var,values=OPTIONS,width=4)
        c.pack(side="left",padx=4);combos.append(c)
        b=ttk.Button(row,text=(tr("Вправо"),tr("Вниз"))[j]+tr(" 3 мм"),command=lambda j=j:move(j))
        b.pack(side="left",padx=4);tests.append(b)
        var.trace_add("write",reset_tests)
    def finish_row():
        if state["busy"] and state["phase"]==3:
            state["link"].finish_row.set()
            pause.configure(text=tr("Завершаю строку…"),state="disabled")
    pause=ttk.Button(box,text=tr("Остановиться после строки"),command=finish_row)
    pause.pack(fill="x",pady=3)
    def stop():
        if state["phase"] in (1,2,3) and state["link"]:
            ln=state["link"]
            ok=ln.abort()
            state["phase"]=-1
            status.set(tr("Сброс отправлен. Проверь ручку и ноль.") if ok else tr("Сброс не отправлен. Проверь устройство и питание."))
            if not state["busy"]:
                ln.close()
                state.update(link=None,phase=-1 if state.get("writing") else 0)
                state["paused"]=False
            enable()
    tk.Button(box,text=tr("СТОП • сброс Grbl"),fg="white",bg="#ad2735",command=stop).pack(fill="x",pady=8)
    def close():
        if state["busy"]:
            if state["phase"]>0: stop()
            return
        if state["link"]: state["link"].close()
        if state["phase"]>0:
            try:save_options(sel.get(),fast.get(),pair_now() if checked=={0,1} else prefs.get("axes"))
            except (OSError,TypeError,ValueError) as exc:messagebox.showerror("USB",str(exc),parent=win)
        win.destroy()
        if refresh:refresh()
    back=ttk.Button(box,text=tr("Закрыть USB и вернуться к разметке"),command=close)
    back.pack(fill="x")
    def tick():
        if not win.winfo_exists():return
        while not q.empty():
            kind,t=q.get()
            if state["phase"]>=0:status.set(t)
            if kind!="msg":
                state["busy"]=False
                if kind=="error" or state["phase"]<0:
                    if state["link"]: state["link"].close()
                    state.update(link=None,phase=-1 if state.get("writing") else 0)
                    if state["phase"]<0:status.set(status.get()+tr(" Закрой окно и проверь строку в очереди перед продолжением."))
                elif kind=="limits":pass
                elif kind=="paused":
                    state["paused"]=True
                elif kind=="extra":
                    j=state["idx"]
                    if j<2:
                        label=(tr("Вправо"),tr("Вниз"))[j]
                        if messagebox.askyesno(tr("Направление"),label+tr(" ровно на 3 мм и обратно в ноль? Если нет, выбери другую ось или знак."),parent=win):
                            checked.add(j)
                            tests[j].configure(text=label+" ✓")
                        else:reset_tests()
                else: state["phase"]+=1
                enable()
                if kind=="paused" or state["phase"]==4:
                    if refresh:refresh()
        win.after(90,tick)
    win.protocol("WM_DELETE_WINDOW",close);enable();tick()
    return win
