import unittest
from mizanPlotter import *
from simulation import Playback
class SimulationTests(unittest.TestCase):
    def setUp(self):
        self.s=Settings(max_x=300,max_y=300)
        self.paths=[[(1,2),(4,6),(5,6)],[(7,8),(10,12)]]
        self.sim=Playback(make_gcode(self.paths,self.s))
    def test_exact(self):
        self.assertEqual([path for _,path in self.sim.strokes],self.paths)
        self.assertAlmostEqual(self.sim.length,11)
        self.assertEqual(self.sim.at(self.sim.duration),(None,(0.,0.,0.)))
        self.assertEqual(self.sim.at(0)[1],(0.,0.,0.))
    def test_interpolation(self):
        for m in self.sim.moves:
            item,pt=self.sim.at((m.start+m.end)/2)
            self.assertIs(item,m)
            for x,a,b in zip(pt,m.a,m.b):self.assertAlmostEqual(x,(a+b)/2)
            if m.kind=="Письмо":self.assertEqual(pt[2],4)
            if m.kind in ("Переезд","Возврат"):self.assertEqual(pt[2],0)
    def test_all_rotations(self):
        f=Font(font_from_file(BASE/'demo.json'))
        for angle in (0,90,180,270):
            self.s.rotation=angle
            pages,_=layout("АБаб\n"*97,f,self.s)
            for job in jobs(pages,self.s):
                paths=job_strokes(pages,job,self.s)
                sim=Playback(make_gcode(paths,self.s))
                self.assertEqual(len(sim.strokes),len(paths))
                for actual,(_,out) in zip(paths,sim.strokes):
                    self.assertEqual(len(actual),len(out))
                    for a,b in zip(actual,out):self.assertLess(math.dist(a,b),.0008)
    def test_guard(self):
        with self.assertRaises(ValueError):Playback("G1 Z4 F5000\nG0 X20 Y0")
        with self.assertRaises(ValueError):make_gcode(self.paths,Settings())
