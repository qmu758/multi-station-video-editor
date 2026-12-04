import unittest
import numpy as np
from sync import match
class SyncTest(unittest.TestCase):
 def test_known_delay(self):
  r=np.random.default_rng(42).normal(size=16000); t=np.r_[np.zeros(4000),r,np.zeros(8000)]; pos,score=match(r,t,2);self.assertAlmostEqual(pos,.5);self.assertGreater(score,.99)
