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

