import unittest,usb
class Axes(unittest.TestCase):
    def test_map(self):
        for a in usb.OPTIONS:
            for b in usb.OPTIONS:
                if a[0]==b[0]:
                    with self.assertRaises(ValueError):usb.probe(0,(a,b))
                    continue
                for j in range(2):
                    lines=usb.probe(j,(a,b))
                    self.assertEqual(lines[-1],"G1 X0 Y0 F120")
                    self.assertIn((a,b)[j][0]+("-" if (a,b)[j][1]=="-" else "")+"3.000",lines[2])
    def test_swap(self):
        self.assertEqual(usb.transform(["G0 X2.000Y-7.000F3000","G90G0 X0Y0"],("Y+","X+"))[0],"G0 X7.000 Y2.000F3000")
