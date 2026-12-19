"""Desktop localization and attribution."""
import json
import webbrowser
from pathlib import Path
import tkinter as tk
from tkinter import ttk,messagebox

BASE=Path(__file__).resolve().parent
PREF=BASE/'language.txt'
try:
    EN=PREF.read_text('utf8').strip()=='en'
except OSError:
    EN=False
translations=json.loads((BASE/'en.json').read_text('utf8')) if EN else {}
def tr(text):
    return translations.get(text,text)

def choose(app,key):
    if (key=='en')==EN or app.root.grab_current() is not None:return
    if not messagebox.askyesno("Language / Язык",
        "Restart with the current draft? Save the project first to keep its page range." if EN else
        "Перезапустить с текущим черновиком? Для сохранения диапазона страниц сначала сохрани проект."):return
    try:
        app.dirty()
        app.read_settings()
        app.persist()
        if not app.save_draft():raise OSError("Draft / Черновик")
        PREF.write_text(key,'utf8')
    except Exception as exc:
        messagebox.showerror("Language / Язык",str(exc))
        return
    app.restart=True
    app.root.destroy()

def about(root):
    w=tk.Toplevel(root)
    w.title("About" if EN else "О программе")
    w.transient(root)
    w.resizable(False,False)
    box=ttk.Frame(w,padding=24)
    box.pack()
    ttk.Label(box,text="mizanPlotter - Write Easy",font=("Segoe UI",18,"bold")).pack()
    ttk.Label(box,text="0.4.7   ·   © 2026 mizantrosk (Tom Vyzov)").pack(pady=8)
    ttk.Button(box,text="Telegram · @mizantrosk ↗",command=lambda:webbrowser.open("https://t.me/mizantrosk")).pack(fill="x")
    ttk.Label(box,text="Python · Tkinter · Windows Batch · G-code",foreground="#53647a").pack(pady=(16,2))
    ttk.Label(box,text="Developed with ChatGPT" if EN else "Программа написана с помощью ChatGPT",foreground="#53647a").pack()
    ttk.Button(box,text="Close" if EN else "Закрыть",command=w.destroy).pack(pady=(14,0))
