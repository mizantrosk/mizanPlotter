import unittest,usb,time,tempfile
from pathlib import Path
from unittest.mock import patch
from test_spread import Mock
class PauseUI(unittest.TestCase):
    def test_resume(self):
        self.exercise(False)
    def test_direct(self):
        self.exercise(True)
    def exercise(self,direct):
        root=usb.tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        port=Mock()
        port.close=lambda:None
        port.reset_input_buffer=lambda:None
        saved=[]
        code="G21\nG90\nF3000\nG1G90 Z0F5000\nG0 X11Y-5\nG1G90 Z0F5000\nG0 X12Y-6\nG1G90 Z0F5000\nG90G0 X0Y0"
        with tempfile.TemporaryDirectory() as d,patch.object(usb,"AXES",Path(d)/"axes"),patch("serial.Serial",return_value=port),patch("serial.tools.list_ports.comports",return_value=[]),patch.object(usb.messagebox,"askokcancel",return_value=True),patch.object(usb.messagebox,"askyesno",return_value=True):
            win=usb.control(root,code,[[(1,1),(2,2)]],"test",{5:1,7:2},saved.append)
            def walk(w):
                for c in w.winfo_children():
                    yield c
                    yield from walk(c)
            def click(prefix):
                end=time.monotonic()+5
                while time.monotonic()<end:
                    root.update()
                    for b in walk(win):
                        if isinstance(b,usb.ttk.Button) and b.cget("text").startswith(prefix) and b.instate(["!disabled"]):
                            b.invoke()
                            return
                    time.sleep(.01)
                self.fail(prefix)
            orig=port.write
            def write(data):
                if data.startswith(b"G0 X11"):time.sleep(.35)
                return orig(data)
            port.write=write
            for key in ["1.","2.","Вправо","Вниз",*(["Писать без обхода"] if direct else ["3.","4."]),"Остановиться","Продолжить","Закрыть USB"]:click(key)
            self.assertEqual(any(b"F1200" in data for data in port.log),not direct)
            self.assertEqual(usb.usb_options()["port"],"COM3")
            self.assertEqual(saved,[1,2])
            self.assertEqual(sum(b.startswith(b"G0 X11") for b in port.log),1)
