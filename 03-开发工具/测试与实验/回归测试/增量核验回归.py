"""仅回归离线分支，不接入 EDA。"""
import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"自动化脚本"))
import loop_review as review


class Case(unittest.TestCase):
    def test_rename(self):
        result=review.simulation()
        self.assertEqual(result["status"],"matched")
        self.assertTrue(result["old_request_rejected"])
        self.assertFalse(result["write_authorized"] or result["stage_approved"])

    def test_lock(self):
        self.assertEqual(review.simulation(fault=True)["status"],"blocked")

    def test_collision(self):
        for name in ("","VIN","SW_OUT","LED_A","A/B","A"*25):
            with self.assertRaises(ValueError):
                review.simulation(name)

    def test_path(self):
        for name in ("../","eda-loop-../x","D:/other","eda-loop-x/"):
            with self.assertRaises(ValueError):
                review.incident(name)


if __name__=="__main__":
    unittest.main()
