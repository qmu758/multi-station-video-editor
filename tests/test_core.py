import unittest, tempfile
from pathlib import Path
from core import Project,Source,make_command
class TestCore(unittest.TestCase):
 def test_layout_and_mix(self):
  p=Project(sources=[Source(f'input{i}.ts',f'局{i}',video=0,audio=1,slot=i,duration=10) for i in range(9)],duration=8)
  cmd,d=make_command(p,'out.mp4');graph=cmd[cmd.index('-filter_complex')+1]
  self.assertIn('amix=inputs=9',graph);self.assertIn('overlay=x=1280:y=720',graph);self.assertEqual(d,8)
 def test_no_overwrite(self):
  p=Project(sources=[Source('a.ts','A',duration=10)])
  with self.assertRaises(ValueError):make_command(p,'a.ts')
 def test_roundtrip(self):
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/'p.json';p=Project(sources=[Source('日本語.ts','テレビ',offset=-0.25)]);p.save(path)
   self.assertEqual(Project.load(path).sources[0].offset,-0.25)
if __name__=='__main__':unittest.main()

class Regression(unittest.TestCase):
 def test_small_offsets(self):
  p=Project(sources=[Source('a.ts','A',audio=1,offset=-0.000047,duration=10),Source('b.ts','B',audio=1,offset=0.000047,slot=1,duration=10)],duration=0.0001)
  cmd,_=make_command(p,'out.mp4');g=cmd[cmd.index('-filter_complex')+1]
  self.assertIn('trim=start=0.000047',g);self.assertIn('atrim=start=0.000047',g);self.assertIn('tpad=start_duration=0.000047',g);self.assertNotIn('e-0',g)
 def test_station_fallback(self):
  from core import station_name
  info={'programs':[{'streams':[{'index':0}],'tags':{'service_name':'�局'}}]}
  self.assertEqual(station_name(info,0,'とちぎテレビ.ts'),'とちぎテレビ')
