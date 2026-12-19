import unittest,queue,tempfile
from unittest.mock import patch,Mock
from pathlib import Path
import mizanPlotter as tp
from usb import Link
from test_spread import Mock as Port

class Stability(unittest.TestCase):
    def setUp(self):
        self.font=tp.Font(tp.font_from_file(tp.BASE/"demo.json"))
    def test_long(self):
        p,_=tp.layout("АБаб "*40000,self.font,tp.Settings())
        self.assertGreater(len(p),60)
        self.assertIs(p[0].items[0][2],p[-1].items[0][2])
        self.assertTrue(list(p[-1]))
    def test_no_phantom_page(self):
        p,_=tp.layout("аб\n"*40,self.font,tp.Settings())
        self.assertEqual(len(p),1)
    def test_corrupt_file(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'draft.txt'
            tp.atomic(p,"Первая версия")
            with patch('os.replace',side_effect=PermissionError()):
                with self.assertRaises(PermissionError):tp.atomic(p,"Новая версия")
            self.assertEqual(p.read_text(encoding="utf8"),"Первая версия")
            self.assertEqual(list(Path(d).iterdir()),[p])
            font=Path(d)/'err.gfont';font.write_bytes(b'bad')
            with self.assertRaises(tp.zipfile.BadZipFile):tp.font_from_file(font)
    def test_stale(self):
        a=tp.App.__new__(tp.App);a.rev=3;a.pending=False;a.ready=False
        result=queue.Queue();result.put(([1],[]))
        a.collect(2,result)
        self.assertFalse(a.ready)
    def test_draft(self):
        a=tp.App.__new__(tp.App);a.changed=True;a.text=Mock();a.text.get.return_value="Образец"
        with tempfile.TemporaryDirectory() as d,patch.object(tp,"DRAFT",Path(d)/'draft.txt'):
            self.assertTrue(a.save_draft())
            self.assertEqual(tp.DRAFT.read_text(encoding="utf8"),"Образец")
            a.changed=True;a.text.get.return_value="";a.save_draft();self.assertFalse(tp.DRAFT.exists())
    def test_usb_short(self):
        p=Port();p.write=lambda b:0
        with self.assertRaises(IOError):Link(p).send("G21")
    def test_disconnect(self):
        p=Port();p.write=Mock(side_effect=OSError("disconnected"));link=Link(p)
        with self.assertRaises(OSError):link.send("G90")
        self.assertFalse(link.abort())
        with self.assertRaises(RuntimeError):link.send("G21")
    def test_hold(self):
        p=Port();p.reply=[b'<Hold:0|MPos:0,0,0>']
        with self.assertRaises(RuntimeError):Link(p).send('G21')
    def test_repeat_abort(self):
        p=Port();link=Link(p);link.abort();link.abort()
        self.assertEqual(len(p.log),1)
    def test_invalid(self):
        for s in [tp.Settings(mode='bad'),tp.Settings(feed=float('nan')),tp.Settings(z_down=20)]:
            with self.assertRaises(ValueError):tp.valid(s)
