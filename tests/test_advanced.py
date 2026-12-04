import unittest
import numpy as np
from advanced import visual_match
from core import Project,Source,make_command
class Advanced(unittest.TestCase):
 def test_visual(self):
  r=np.random.default_rng(2).normal(size=(30,64));t=np.vstack([np.zeros((7,64)),r,np.zeros((8,64))]);i,c,g=visual_match(r,t);self.assertEqual(i,7);self.assertGreater(c,.99)
 def test_fraction(self):
  cmd,_=make_command(Project(sources=[Source('a.ts','A',duration=10)],fps='30000/1001'),'b.mp4');self.assertIn('fps=30000/1001',cmd[cmd.index('-filter_complex')+1])
