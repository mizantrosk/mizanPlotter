import tkinter as tk
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from mizanPlotter import App
class PasteTest(TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for key in ("DRAFT","PROFILE"):
            m=patch("mizanPlotter."+key,Path(folder.name)/key)
            m.start()
            self.addCleanup(m.stop)
        self.r=tk.Tk();self.r.withdraw();self.a=App(self.r);self.r.update()
        self.w=self.a.text
    def tearDown(self):
        if self.a.save_timer:self.r.after_cancel(self.a.save_timer)
        self.r.destroy()
    def value(self):return self.w.get('1.0','end-1c')
    def test_profiles(self):
        import mizanPlotter as tp
        a=self.a
        a.mode.set(tp.DISPLAY[tp.MODES[0]])
        a.rotation.set("90")
        a.vars["max_x"].set("210")
        a.vars["max_y"].set("148")
        a.mode.set(tp.DISPLAY[tp.MODES[1]])
        a.rotation.set("0")
        a.vars["max_x"].set("296")
        a.vars["max_y"].set("210")
        a.read_settings()
        a.persist()
        data=tp.json.loads(tp.PROFILE.read_text("utf8"))
        self.assertEqual(data["presets"]["True"],["90","210","148"])
        a.mode.set(tp.DISPLAY[tp.MODES[0]])
        self.assertEqual(a.vars["max_y"].get(),"148")
        a.mode.set(tp.DISPLAY[tp.MODES[1]])
        self.assertEqual(a.vars["max_x"].get(),"296")
        self.assertEqual(a.rotation.get(),"0")
    def test_paste(self):
        with patch.object(self.r,'clipboard_get',return_value='Привет\r\nмир'):
            self.a.paste_btn.invoke();self.r.update()
            self.assertEqual(self.value(),'Привет\nмир')
            self.w.event_generate("<<Paste>>"); self.r.update()
            self.assertEqual(self.value(),'Привет\nмир'*2)
            self.a.select_all();self.a.menu.invoke(0);self.r.update()
            self.assertEqual(self.value(),'Привет\nмир')
            self.w.edit_undo()
            self.assertEqual(self.value(),'Привет\nмир'*2)
    def test_ru(self):
        with patch.object(self.r,'clipboard_get',return_value='ё'):
            for key in ('Cyrillic_em','v'):
                self.assertEqual(self.a.edit_key(SimpleNamespace(keysym=key,state=4,keycode=86)),'break')
            self.assertEqual(self.value(),'ёё')
    def test_empty(self):
        self.w.insert('1.0','А');self.a.select_all()
        with patch.object(self.r,'clipboard_get',side_effect=tk.TclError()):
            self.a.paste_btn.invoke();self.assertEqual(self.value(),'А')

