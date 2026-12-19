import tempfile, zipfile, unittest
from pathlib import Path
from mizanPlotter import *
class Tests(unittest.TestCase):
    def setUp(self):
        self.font=Font(font_from_file(BASE/'demo.json'))
    def test_font(self):
        self.assertEqual(set(self.font.glyphs),set("АБаб"))
    def test_pagination(self):
        s=Settings(mode="Начать справа",max_x=300,max_y=300)
        p,w=layout(("АБаб "*40+"\n")*80,self.font,s)
        self.assertGreater(len(p),2)
        q=jobs(p,s)
        self.assertEqual(q[0],[(1,0)])
        self.assertEqual(q[1],[(0,1),(1,2)])
        self.assertEqual(sorted(i for job in q for side,i in job),list(range(len(p))))
        g=make_gcode(job_strokes(p,q[0],s),s)
        self.assertIn("G1G90 Z0F5000",g); self.assertIn("G1G90 Z4F5000",g)
        self.assertTrue(g.endswith("G90G0 X0Y0\n"))
    def test_grid(self):
        s=Settings(max_x=300,max_y=300)
        p,_=layout("а\nа",self.font,s)
        n=len(self.font.glyphs["а"])
        self.assertAlmostEqual(p[0][n][0][1]-p[0][0][0][1],5)
    def test_rotation(self):
        self.assertEqual(rotate((0,0),296,210,90),(210,0))
        s=Settings(mode="Полный разворот",rotation=90,max_x=210,max_y=296)
        p,_=layout("АБаб",self.font,s)
        g=make_gcode(job_strokes(p,jobs(p,s)[0],s),s)
        self.assertIn("G0 X",g)
        s.max_y=200
        with self.assertRaises(ValueError): make_gcode(job_strokes(p,jobs(p,s)[0],s),s)
    def test_missing(self):
        with self.assertRaisesRegex(ValueError,"нет символов|Missing characters"): layout("в",self.font,Settings())
    def test_docx(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"doc.docx"
            with zipfile.ZipFile(p,"w") as z:
                z.writestr("word/document.xml",'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>АБаб</w:t></w:r></w:p></w:body></w:document>')
            self.assertEqual(document(p),"АБаб")
if __name__=="__main__": unittest.main()
