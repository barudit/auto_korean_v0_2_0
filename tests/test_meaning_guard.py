import unittest
from meaning_guard import warning
from refinement import choose,penalty

class GuardTests(unittest.TestCase):
    def test_directions(self):
        for source in ('Speed increases by 10%', '移速提高10%', '速度が10%上昇'):
            self.assertGreater(penalty(source,'이동 속도 10% 감소','UI'),35)
            self.assertEqual(choose(source,'UI','이동 속도 10% 감소',['이동 속도 10% 증가']),'이동 속도 10% 증가')
        self.assertTrue(warning('Reduce cost by 3','비용 3 증가'))
    def test_ambiguous(self):
        self.assertIsNone(warning('Boost A by 1, lower B by 2','가 1 증가, 나 2 감소'))
        self.assertIsNone(warning('Not only magic','마법 외에도'))
        self.assertIsNone(warning('Cannot eat','섭취 불가'))
    def test_reordered_clauses(self):
        source='Increase speed by 15%, reduce cost by 3'
        self.assertTrue(warning(source,'비용 3 증가, 속도 15% 증가'))
        self.assertIsNone(warning(source,'비용 3 감소, 속도 15% 증가'))
    def test_natural_negation(self):
        for s,t in [("I don't know.","나도 몰라."),("Don't be sad.","울지 마요."),("It worked, didn't it?","됐지?")]:
            self.assertIsNone(warning(s,t))
    def test_negative(self):
        for source in ('He won’t move','无法移动','動けません'):
            self.assertTrue(warning(source,'움직인다'))
            self.assertIsNone(warning(source,'움직이지 않는다'))
