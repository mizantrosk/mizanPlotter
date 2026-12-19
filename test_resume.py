import tempfile,unittest
from unittest.mock import patch
from pathlib import Path
import mizanPlotter as tp
from usb import Link
from test_spread import Mock

class Resume(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base=Path(folder.name)
        a=self.a=tp.App.__new__(tp.App)
        a.s=tp.Settings(mode="Полный разворот",max_x=300,max_y=300)
        a.font=tp.Font(tp.font_from_file(tp.BASE/"demo.json"))
        self.text="Аб\n\nа\n[СТРАНИЦА]\nБб"
        a.pages,_=tp.layout(self.text,a.font,a.s)
        a.queue=tp.jobs(a.pages,a.s)
        a.logbook=self.load()
        a.i=0
        a.ready=True
        a.root=None
        a.info={"text":"test"}
        a.info=type("Label",(),{"cget":lambda *args:"test"})()
    def load(self):
        a=self.a
        return tp.Journal(self.base,self.text,a.font,a.s,a.pages,a.queue)
    def run_usb(self,port,finish=False):
        link=Link(port)
        if finish:link.finish_row.set()
        def fake(root,code,points,title,marks,save,refresh):
            lines=code.splitlines()
            for index in marks:self.assertEqual(lines[index],"G1G90 Z0F5000")
            link.run(lines,lambda _:None,marks,save)
        with patch("usb.control",fake),patch.object(tp.messagebox,"showerror") as err:
            self.a.usb()
            return err.called
    def test_right(self):
        a=self.a
        self.assertEqual([r[:2] for r in a.logbook.rows[0]],[(1,1),(1,3),(2,1)])
        a.logbook.mark(0,2)
        a.logbook=self.load()
        self.assertEqual(a.active_points(),tp.job_strokes(a.pages,[(1,1)],a.s))
        self.assertFalse(self.run_usb(Mock()))
        self.assertIsNone(self.load().next_job())
        with self.assertRaises(ValueError):a.active_points()
    def test_pause(self):
        m=Mock()
        self.assertFalse(self.run_usb(m,True))
        self.assertEqual(self.load().done,[1])
        self.assertEqual(m.log[-1],b"?")
        self.assertFalse(self.run_usb(Mock()))
        self.assertEqual(self.load().done,[3])
    def test_disconnect(self):
        class Broken(Mock):
            def write(self,b):
                if b==b"?" and self.log.count(b"?")==2:raise OSError("offline")
                super().write(b)
        self.assertTrue(self.run_usb(Broken()))
        self.assertEqual(self.load().done,[1])
    def test_key(self):
        self.a.logbook.mark(0,1)
        self.a.s.feed=2500
        self.assertEqual(self.load().done,[1])
        self.text+="б"
        self.assertEqual(self.load().done,[0])
    def test_window(self):
        root=tp.tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        self.a.root=root
        self.a.show_queue()
        root.update()
        import usb
        with patch("serial.tools.list_ports.comports",return_value=[]):
            win=usb.control(root,"",[],"test")
            root.update()
            win.destroy()
