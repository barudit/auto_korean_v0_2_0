import sys,tempfile,unittest,struct
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME
import image_translation as images
try:from PIL import Image;HAVE_PIL=True
except ImportError:HAVE_PIL=False
class ImageAssetTests(unittest.TestCase):
 def setUp(self):self.tmp=tempfile.TemporaryDirectory(dir=RUNTIME/'temp');self.root=Path(self.tmp.name)
 def tearDown(self):self.tmp.cleanup()
 def test_only_local_mod_atlases_are_resolved(self):
  p=self.root/'123/images/x.xml';p.parent.mkdir(parents=True);p.write_text('<Atlas/>')
  with patch.object(images,'roots',return_value=[self.root]):
   self.assertEqual(images.resolve_atlas('../mods/workshop-123/images/x.xml'),p)
   for bad in ['../mods/workshop-123/../../outside.xml','https://example.com/x.xml','images/x.xml',str(self.root.parent/'outside.xml')]:
    with self.assertRaises(ValueError):images.resolve_atlas(bad)
 @unittest.skipUnless(HAVE_PIL,'Pillow is tested separately in installed OCR runtime')
 def test_real_pixel_decode_crop_orientation_and_source_unchanged(self):
  # Two top/bottom source rows in the file; public KTEX RGBA mip structure.
  data=b'KTEX'+struct.pack('<I',(4<<4)|(1<<9)|(1<<13))+struct.pack('<HHHI',2,2,8,16)+bytes([255,0,0,255]*2+[0,0,255,255]*2)
  result=images.decode_tex(data);self.assertEqual(result.size,(2,2));self.assertEqual(result.getpixel((0,0)),(0,0,255,255))
  p=self.root/'x.tex';p.write_bytes(data);atlas=self.root/'x.xml';atlas.write_text('<Atlas><Texture filename="x.tex"/><Elements><Element name="x.tex" u1="0" v1="0" u2="1" v2="1"/></Elements></Atlas>')
  crop,_=images.load_element(atlas,'x.tex');self.assertEqual(crop.size,(2,2));self.assertEqual(p.read_bytes(),data)
 @unittest.skipUnless(HAVE_PIL,'Pillow is tested separately in installed OCR runtime')
 def test_bad_or_oversized_texture_is_rejected(self):
  for data in [b'bad',b'KTEX'+struct.pack('<I',1<<13)+struct.pack('<HHHI',5000,5000,0,0),b'KTEX'+struct.pack('<I',1<<13)+struct.pack('<HHHI',256,256,0,65536)]:
   with self.assertRaises(ValueError):images.decode_tex(data)
 def test_xml_does_not_read_external_entities_or_texture_paths(self):
  p=self.root/'x.xml';p.write_text('<!DOCTYPE Atlas [<!ENTITY x SYSTEM "file:///private">]><Atlas/>')
  with self.assertRaises(ValueError):images.load_element(p,'x.tex')
  p.write_text('<Atlas><Texture filename="../outside.tex"/><Elements><Element name="x.tex"/></Elements></Atlas>')
  with self.assertRaises(ValueError):images.load_element(p,'x.tex')
if __name__=='__main__':unittest.main()
