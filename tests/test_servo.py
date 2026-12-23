import importlib.util
import unittest
from pathlib import Path

spec=importlib.util.spec_from_file_location("fridge_servo",Path(__file__).resolve().parents[1]/"ops/pi-door/fridge-door.py")
servo=importlib.util.module_from_spec(spec)
spec.loader.exec_module(servo)

class Fake:
    def __init__(self, root=None, path=""):
        self.root=root or self; self.path=path
        if root is None: self.values={}; self.exported=False
    def __truediv__(self,name):
        return Fake(self.root,(self.path+"/"+name).lstrip("/"))
    def exists(self):
        return self.root.exported if self.path=="pwm0" else True
    def write_text(self,value):
        self.root.values[self.path]=value
        if self.path=="export": self.root.exported=True
        if self.path=="unexport": self.root.exported=False

class ServoTests(unittest.TestCase):
    def tearDown(self):
        servo.release()
    def test_unlock_stays_enabled_and_manual_lock_releases(self):
        chip=Fake()
        servo.move("unlock",find_chip=lambda:chip,pause=lambda sec:None)
        self.assertEqual(chip.values["pwm0/duty_cycle"],"2000000")
        self.assertEqual(chip.values["pwm0/enable"],"1")
        self.assertTrue(chip.exported)
        servo.move("lock",find_chip=lambda:chip,pause=lambda sec:None)
        self.assertEqual(chip.values["pwm0/duty_cycle"],"1000000")
        self.assertEqual(chip.values["pwm0/enable"],"0")
        self.assertFalse(chip.exported)
    def test_release_cleans_held_pwm(self):
        chip=Fake()
        servo.move("unlock",find_chip=lambda:chip,pause=lambda sec:None)
        servo.release()
        self.assertFalse(chip.exported)
