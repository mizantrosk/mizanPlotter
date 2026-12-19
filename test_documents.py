from mizanPlotter import *
import tempfile,unittest
class Docs(unittest.TestCase):
 def setUp(self):
    self.f=Font(font_from_file(BASE/'demo.json'))
    self.s=Settings(max_x=300,max_y=300)
 def test_range(self):
    for mode in MODES:
     self.s.mode=mode
     for a in range(1,11):
      for b in range(a,11):
       result=jobs(range(10),self.s,a,b)
       self.assertEqual([i for pair in result for _,i in pair],list(range(a-1,b)))
       if mode=="Начать справа":self.assertEqual(result[0],[(1,a-1)])
       if mode=="Начать слева":self.assertEqual(result[0],[(0,a-1)])
 def test_break(self):
    pages,_=layout("А\n[СТРАНИЦА]\nБ",self.f,self.s)
    self.assertEqual(len(pages),2)
 def test_skip(self):
    self.s.skip=39
    pages,_=layout("А\nА",self.f,self.s)
    self.assertAlmostEqual(pages[0][0][0][1]-pages[1][0][0][1],195)
 def test_docx_table(self):
    with tempfile.TemporaryDirectory() as td:
     p=Path(td)/'test.docx'
     with zipfile.ZipFile(p,'w') as z:z.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:tbl><w:tr><w:tc><w:p><w:r><w:t>аб</w:t><w:br/><w:t>А</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Б</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:body></w:document>')
     self.assertEqual(document(p),'аб\nА   Б')
 def test_zip(self):
    pages,_=layout('АБаб\n'*300,self.f,self.s)
    with tempfile.TemporaryDirectory() as td:
     p=Path(td)/'jobs.zip'
     for rot in (0,90,180,270):
      self.s.rotation=rot
      q=jobs(pages,self.s,5,7)
      export_bundle(p,pages,q,self.s)
      with zipfile.ZipFile(p) as z:
       self.assertEqual(z.namelist(),['0001_pages_5.gcode','0002_pages_6-7.gcode'])
       for name,j in zip(z.namelist(),q):
        self.assertEqual(z.read(name).decode(),make_gcode(job_strokes(pages,j,self.s),self.s))
 def test_project(self):
    from unittest.mock import Mock,patch
    a=Mock();a.s=self.s;a.vars={};a.font=self.f;a.fontpath='abc.gfont';a.ready=True;a.i=2
    a.text.get.return_value="АБаб";a.first.get.return_value="2";a.last.get.return_value="8"
    with tempfile.TemporaryDirectory() as td:
     p=str(Path(td)/"test.tplot")
     with patch.object(filedialog,'asksaveasfilename',return_value=p),patch.object(filedialog,'askopenfilename',return_value=p),patch.object(messagebox,'askyesno',return_value=True):
      App.save_project(a)
      a.s=Settings(max_x=209,max_y=289)
      App.load_project(a)
      self.assertEqual(a.resume,2)
      a.first.set.assert_called_with('2')
      a.last.set.assert_called_with('8')
      a.text.replace.assert_called_with('1.0','end-1c','АБаб')
      self.assertEqual(a.s.max_x,209)
