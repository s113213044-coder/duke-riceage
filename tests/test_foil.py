import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from app import create_app
from door import FoilCycle, access, tick, watch_foil, sensor_closed


class Timing(unittest.TestCase):
    def test_no_open_timeout(self):
        cycle=FoilCycle(0)
        for t in (0,1,7,7.99):
            self.assertFalse(cycle.observe(True,t))
        self.assertTrue(cycle.observe(True,8))

    def test_open_cancels_timeout_and_contact_debounce(self):
        cycle=FoilCycle(0)
        self.assertFalse(cycle.observe(True,0))
        self.assertFalse(cycle.observe(False,2))
        self.assertFalse(cycle.observe(False,2.3))
        self.assertTrue(cycle.saw_open)
        self.assertFalse(cycle.observe(False,60))
        self.assertFalse(cycle.observe(True,61))
        self.assertFalse(cycle.observe(True,61.9))
        self.assertFalse(cycle.observe(False,62))
        self.assertFalse(cycle.observe(True,62.1))
        self.assertFalse(cycle.observe(True,62.9))
        self.assertTrue(cycle.observe(True,63.2))

    def test_brief_open_noise_does_not_cancel_timeout(self):
        cycle=FoilCycle(0)
        self.assertFalse(cycle.observe(True,0))
        self.assertFalse(cycle.observe(False,1))
        self.assertFalse(cycle.observe(True,1.05))
        self.assertFalse(cycle.saw_open)
        self.assertFalse(cycle.observe(True,7.99))
        self.assertTrue(cycle.observe(True,8))

    def test_pinctrl_parse(self):
        with patch("door.subprocess.run") as run:
            run.return_value.stdout="23: ip    pu | lo // GPIO23 = input\n"
            self.assertTrue(sensor_closed())
            run.return_value.stdout="23: ip    pu | hi // GPIO23 = input\n"
            self.assertFalse(sensor_closed())
            run.return_value.stdout="23: op    -- | lo // GPIO23 = output\n"
            with self.assertRaises(ValueError): sensor_closed()


class AutoLock(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.app=create_app(Path(self.tmp.name,"inventory.sqlite3"))
        self.app.testing=True
        self.client=self.app.test_client()
        self.origin={"Origin":"https://carrotlsa.duckdns.org:8443"}
        self.assertEqual(self.client.post("/api/register",json={"username":"tester","password":"testpass123"}).status_code,201)
        self.patches=[patch("door.foil_enabled",return_value=True),
                      patch("door.door_token",return_value="a"*64),
                      patch("door.init_sensor",return_value=True),
                      patch("door.start_watch"),patch("door.motor",return_value=True)]
        self.mocks=[p.start() for p in self.patches]
        self.motor=self.mocks[-1]

    def tearDown(self):
        for p in reversed(self.patches): p.stop()
        self.tmp.cleanup()

    def unlock(self):
        response=self.client.post("/api/door/command",json={"token":"a"*64,"action":"unlock"},headers=self.origin)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json["door_phase"],"awaiting_open")
        self.assertTrue(response.json["door_editable"])
        with self.app.app_context():
            return access()["cycle"].deadline-8

    def sample(self,closed,now):
        with self.app.app_context(): tick(closed,now)

    def test_timeout_revokes_editing_and_never_repeats(self):
        t=self.unlock()
        self.sample(True,t);self.sample(True,t+7.99)
        self.motor.assert_called_once_with("unlock")
        self.sample(True,t+8.01);self.sample(True,t+9)
        self.assertEqual([x.args[0] for x in self.motor.call_args_list],["unlock","lock"])
        self.assertFalse(self.client.get("/api/state").json["door_editable"])
        self.assertEqual(self.client.post("/api/operations",json={}).status_code,403)

    def test_open_long_then_contact_and_late_reopen(self):
        t=self.unlock()
        self.sample(True,t);self.sample(False,t+2);self.sample(False,t+2.3)
        self.sample(False,t+60)
        self.assertTrue(self.client.get("/api/state").json["door_editable"])
        self.motor.assert_called_once_with("unlock")
        self.sample(True,t+61)
        self.motor.return_value=None
        self.sample(True,t+62.1)
        self.assertTrue(self.client.get("/api/state").json["door_editable"])
        self.motor.return_value=True
        self.sample(False,t+62.2);self.sample(True,t+63);self.sample(True,t+64.1)
        self.assertFalse(self.client.get("/api/state").json["door_editable"])

    def test_sensor_failure_fails_readonly_no_motor(self):
        self.unlock()
        with self.app.app_context(): cycle=access()["cycle"]
        with patch("door.sensor_closed",side_effect=ValueError("fault")):
            watch_foil(self.app,cycle)
        self.assertEqual(self.client.get("/api/state").json["door_phase"],"fault")
        self.assertFalse(self.client.get("/api/state").json["door_editable"])
        self.motor.assert_called_once_with("unlock")

    def test_manual_lock_refused_open(self):
        self.unlock()
        with patch("door.sensor_closed",return_value=False):
            r=self.client.post("/api/door/relock",json={},headers=self.origin)
        self.assertEqual(r.status_code,409)
        self.assertEqual(r.json["error"],"door_open")
        self.motor.assert_called_once_with("unlock")

    def test_pending_not_committed_by_auto_lock(self):
        t=self.unlock()
        op="e"*32
        data={"action":"in","request_id":op,"barcode":"4006381333931","name":"test food",
              "expiry_date":"2027-01-01","storage_area":"upper","private":False}
        self.assertIn(self.client.post("/api/operations",json=data).status_code,(200,201))
        self.sample(True,t);self.sample(True,t+8.01)
        state=self.client.get("/api/state").json
        self.assertFalse(state["door_editable"])
        self.assertEqual(state["items"],[])
        self.assertEqual(state["pending"]["operation_id"],op)
        self.assertEqual(self.client.post("/api/operations/"+op+"/confirm",json={}).status_code,403)
