import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from app import create_app

class DoorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.token = "a" * 64
        self.app = create_app(Path(self.temp.name, "data.sqlite3"))
        self.app.testing = True
        self.client = self.app.test_client()
        self.origin = {"Origin": "https://carrotlsa.duckdns.org:8443"}
        self.url = "/api/door/command"
        self.mock = patch("door.door_token", return_value=self.token)
        self.mock.start()
    def tearDown(self):
        self.mock.stop()
        self.temp.cleanup()
    def signin(self):
        self.assertEqual(self.client.post("/api/register",json={"username":"testuser","password":"testpass123"}).status_code,201)
    def test_page_never_moves_motor(self):
        with patch("door.actuator") as actuator:
            self.assertEqual(self.client.get("/").status_code,200)
            self.assertEqual(self.client.get("/door").status_code,200)
            self.assertEqual(self.client.get(self.url).status_code,405)
            actuator.assert_not_called()
    def test_security_checks(self):
        with patch("door.actuator") as actuator:
            data={"token":self.token,"action":"unlock"}
            self.assertEqual(self.client.post(self.url,json=data,headers=self.origin).status_code,401)
            self.signin()
            self.assertEqual(self.client.post(self.url,json=data,headers={"Origin":"https://other.example"}).status_code,403)
            self.assertEqual(self.client.post(self.url,json={"token":"b"*64,"action":"unlock"},headers=self.origin).status_code,403)
            self.assertEqual(self.client.post(self.url,json={"token":self.token,"action":"other"},headers=self.origin).status_code,400)
            actuator.assert_not_called()
    def test_unlock_manual_lock(self):
        self.signin()
        with patch("door.actuator",return_value=True) as actuator:
            for action in ["unlock","lock"]:
                r=self.client.post(self.url,json={"token":self.token,"action":action},headers=self.origin)
                self.assertEqual(r.status_code,200);self.assertEqual(r.json["action"],action)
                actuator.assert_called_with(action)
    def test_relock_grant_only_after_qr_unlock(self):
        self.signin()
        with patch("door.actuator", return_value=True) as actuator:
            self.assertFalse(self.client.get("/api/door/grant").json["can_relock"])
            self.assertEqual(self.client.post("/api/door/relock", json={}, headers=self.origin).status_code, 403)
            actuator.assert_not_called()
            self.assertEqual(self.client.post(self.url, json={"token":self.token,"action":"unlock"}, headers=self.origin).status_code, 200)
            self.assertTrue(self.client.get("/api/door/grant").json["can_relock"])
            self.assertIn(b"qr-door-relock", self.client.get("/").data)
            self.assertEqual(self.client.post("/api/door/relock", json={}, headers={"Origin":"https://evil.example"}).status_code,403)
            self.assertEqual(self.client.post("/api/door/relock", json={}, headers=self.origin).status_code,200)
            actuator.assert_called_with("lock")
            self.assertFalse(self.client.get("/api/door/grant").json["can_relock"])
            self.assertEqual(self.client.post("/api/door/relock", json={}, headers=self.origin).status_code,403)

    def test_driver_unavailable(self):
        self.signin()
        with patch("door.actuator",side_effect=OSError):
            self.assertEqual(self.client.post(self.url,json={"token":self.token,"action":"unlock"},headers=self.origin).status_code,503)

if __name__=="__main__":
    unittest.main()
