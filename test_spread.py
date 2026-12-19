import unittest
from mizanPlotter import *
from usb import Link,dry
class Mock:
    def __init__(self):self.log=[];self.reply=[]
    def write(self,b):self.log.append(b);self.reply.append(b"<Idle|MPos:0,0,0>\n" if b==b"?" else b"ok\n")
    def readline(self):return self.reply.pop(0)
class Spread(unittest.TestCase):
    def test_sides(self):
        f=Font(font_from_file(BASE/'demo.json'))
        for angle in [0,90,180,270]:
            s=Settings(rotation=angle,max_x=300,max_y=300)
            p,_=layout('\n'.join(['АБаб']*121),f,s)
            q=jobs(p,s)
            self.assertEqual(q,[[(1,0)],[(0,1),(1,2)],[(0,3)]])
            for job in q:
                st=job_strokes(p,job,s)
                code=make_gcode(st,s)
                self.assertEqual(code.count('Z4F'),len(st))
                if job==q[0]:
                    for stroke in st:
                        for x,y in stroke:
                            self.assertTrue({0:x>148,90:y>148,180:x<148,270:y<148}[angle])
                self.assertNotIn('Z4',' '.join(dry(st)))
    def test_ack(self):
        m=Mock();link=Link(m);link.run(['G21','G90'],lambda _:None)
        self.assertEqual(m.log,[b'?',b'G21\n',b'G90\n',b'?'])
        link.abort()
        with self.assertRaises(RuntimeError):link.send('G1 Z4')
    def test_alarm(self):
        m=Mock();m.reply=[b'ALARM:2'];link=Link(m)
        with self.assertRaises(RuntimeError):link.run(['G21'],lambda _:None)
        self.assertEqual(m.log,[b'?'])
if __name__=='__main__':unittest.main()
