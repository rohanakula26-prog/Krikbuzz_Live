import time
from fastapi.testclient import TestClient
from app.main import app

def test_health():
    with TestClient(app) as client:
        result=client.get("/api/health")
        assert result.status_code==200
        assert result.json()["status"]=="ok"

def test_demo_match_is_labelled():
    with TestClient(app) as client:
        match=client.get("/api/matches").json()[0]
        assert match["id"]=="demo"
        assert match["is_demo"] is True
        assert "SIMULATED" in match["status"]

def test_signup_login_and_protected_prediction():
    with TestClient(app) as client:
        name="testfan_"+str(int(time.time()*1000))
        result=client.post("/api/auth/signup",json={"username":name,"password":"safe-pass-123"})
        assert result.status_code==200
        token=result.json()["token"]
        response=client.post("/api/matches/demo/predictions",json={"bucket":"6-10"},headers={"Authorization":"Bearer "+token})
        assert response.status_code in (200,409)
