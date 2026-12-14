import os, tempfile
os.environ["DATABASE_PATH"] = tempfile.mktemp(suffix=".db")
from fastapi.testclient import TestClient
from app.main import app
c = TestClient(app)

def test_health_and_demo_public():
    assert c.get("/health").json()["all_features_free"] is True
    d = c.get("/api/public/baraa").json()
    assert d["profile"]["slug"] == "baraa" and len(d["blocks"]) >= 5 and d["products"]

def test_register_block_lock_analytics_shop():
    r = c.post("/api/auth/register", json={"name":"Test User","email":"t@test.local","password":"secret1","slug":"testuser"})
    assert r.status_code == 200, r.text
    pid = r.json()["profile_id"]
    b = c.post(f"/api/profiles/{pid}/blocks", json={"type":"link","title":"Secret","url":"https://example.com","lock_code":"1234","animation":"pulse","collection":"VIP"}).json()
    assert b["locked"] is True
    pub = c.get("/api/public/testuser").json()
    assert [x for x in pub["blocks"] if x["id"]==b["id"]][0]["url"] == ""
    assert c.post(f"/api/public/testuser/click/{b['id']}", json={"code":"wrong"}).status_code == 403
    assert c.post(f"/api/public/testuser/click/{b['id']}", json={"code":"1234"}).json()["url"] == "https://example.com"
    c.post("/api/public/testuser/subscribe", json={"email":"fan@test.local"})
    c.post("/api/public/testuser/message", json={"sender":"Fan","body":"hi"})
    c.post(f"/api/profiles/{pid}/products", json={"name":"Ebook","price":10,"stock":5,"active":1})
    prod = c.get(f"/api/profiles/{pid}/products").json()[0]
    c.post(f"/api/profiles/{pid}/discounts", json={"code":"half","percent":50})
    o = c.post("/api/public/testuser/order", json={"product_id":prod["id"],"email":"b@test.local","discount":"HALF"}).json()
    assert o["total"] == 5.0
    a = c.get(f"/api/profiles/{pid}/analytics").json()
    assert a["views"] >= 1 and a["clicks"] >= 1 and a["subscribers"] == 1 and a["revenue"] == 5.0
    assert "kind,block_id" in c.get(f"/api/profiles/{pid}/export.csv").text
    assert c.get("/api/qr", params={"text":"https://example.com"}).status_code == 200

def test_multiple_profiles_and_design():
    r = c.post("/api/profiles", json={"name":"Second","slug":"second"})
    assert r.status_code == 200
    pid = r.json()["id"]
    u = c.put(f"/api/profiles/{pid}", json={"settings":{"theme":"sunset","bg":"#431407","visibility":"private"}}).json()
    assert u["settings"]["theme"] == "sunset"
    assert c.get("/api/public/second").status_code == 403

def test_cta_routes_and_me():
    for path in ["/", "/register", "/login", "/admin", "/u/baraa"]:
        r = c.get(path)
        assert r.status_code == 200, path
        assert 'href="/register"' in r.text  # header/footer create CTA points to register
    assert c.get("/signup", follow_redirects=False).status_code == 307
    etag = c.get("/").headers["etag"]
    assert c.get("/", headers={"if-none-match": etag}).status_code == 304
    # unauthenticated /api/me is a fast 200 (landing checks it), not an error
    c.cookies.clear()
    assert c.get("/api/me").json() == {"user": None, "profiles": []}
