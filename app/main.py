"""LinkHub — free link-in-bio platform. Original implementation, all features free."""
import csv, hashlib, hmac, io, json, os, re, secrets, sqlite3, threading, time
from datetime import datetime, timezone
from pathlib import Path
from fastapi import Body, FastAPI, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

BASE = Path(__file__).parent
DB_PATH = os.environ.get("DATABASE_PATH") or ("/tmp/linkhub.db" if os.environ.get("VERCEL") else str(BASE.parent / "linkhub.db"))
app = FastAPI(title="LinkHub", version="1.0.0")
@app.on_event("startup")
async def _widen_threadpool():
    from anyio import to_thread
    to_thread.current_default_thread_limiter().total_tokens = 100

_local = threading.local()
class _Conn(sqlite3.Connection):
    def close(self): pass  # thread-local connection is reused; closing would break later calls
def db():
    c = getattr(_local, "conn", None)
    if c is None:
        c = sqlite3.connect(DB_PATH, timeout=5, isolation_level=None, check_same_thread=False, factory=_Conn)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL"); c.execute("PRAGMA synchronous=NORMAL"); c.execute("PRAGMA busy_timeout=5000")
        _local.conn = c
    return c

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, email TEXT UNIQUE, name TEXT, pw TEXT, created REAL);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER, created REAL);
CREATE TABLE IF NOT EXISTS profiles(id INTEGER PRIMARY KEY, user_id INTEGER, slug TEXT UNIQUE, name TEXT, bio TEXT, avatar TEXT, settings TEXT, created REAL);
CREATE TABLE IF NOT EXISTS blocks(id INTEGER PRIMARY KEY, profile_id INTEGER, type TEXT, title TEXT, url TEXT, data TEXT, position INTEGER, active INTEGER DEFAULT 1, collection TEXT DEFAULT '', starts_at TEXT DEFAULT '', ends_at TEXT DEFAULT '', animation TEXT DEFAULT '', priority INTEGER DEFAULT 0, lock_hash TEXT DEFAULT '', rules TEXT DEFAULT '{}');
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, profile_id INTEGER, block_id INTEGER, kind TEXT, referrer TEXT, device TEXT, country TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS subscribers(id INTEGER PRIMARY KEY, profile_id INTEGER, email TEXT, phone TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, profile_id INTEGER, name TEXT, price REAL, image TEXT, description TEXT, stock INTEGER DEFAULT 99, active INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY, profile_id INTEGER, product_id INTEGER, buyer TEXT, email TEXT, qty INTEGER, total REAL, discount TEXT, status TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS discounts(id INTEGER PRIMARY KEY, profile_id INTEGER, code TEXT, percent REAL);
CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, profile_id INTEGER, sender TEXT, body TEXT, direction TEXT, ts REAL, read INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS broadcasts(id INTEGER PRIMARY KEY, profile_id INTEGER, title TEXT, body TEXT, audience TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS shortlinks(code TEXT PRIMARY KEY, profile_id INTEGER, url TEXT, clicks INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_blocks_profile ON blocks(profile_id, position, id);
CREATE INDEX IF NOT EXISTS idx_events_profile ON events(profile_id, kind, ts);
CREATE INDEX IF NOT EXISTS idx_profiles_user ON profiles(user_id);
CREATE INDEX IF NOT EXISTS idx_messages_profile ON messages(profile_id, id);
CREATE INDEX IF NOT EXISTS idx_subscribers_profile ON subscribers(profile_id);
"""
DEFAULT_SETTINGS = {"theme":"midnight","wallpaper":"gradient","bg":"#254f1a","bg2":"#3d7a2a","button":"#ffffff","button_text":"#254f1a","button_style":"rounded","font":"system","header_layout":"center","seo_title":"","seo_description":"","visibility":"public","sensitive":False,"verified":True,"socials":{},"language":"ar"}

def init():
    c=db(); c.executescript(SCHEMA)
    if not c.execute("SELECT 1 FROM profiles WHERE slug='baraa'").fetchone():
        pw=hash_pw("demo1234")
        uid=c.execute("INSERT INTO users(email,name,pw,created) VALUES(?,?,?,?)",("demo@linkhub.local","Baraa Abu Musameh",pw,time.time())).lastrowid
        s=dict(DEFAULT_SETTINGS); s["socials"]={"github":"https://github.com/baraa007-droid","linkedin":"https://www.linkedin.com/in/baraa007","whatsapp":"https://wa.me/972592689864"}
        pid=c.execute("INSERT INTO profiles(user_id,slug,name,bio,avatar,settings,created) VALUES(?,?,?,?,?,?,?)",(uid,"baraa","Baraa Abu Musameh","AI Engineer & Full-Stack Developer — مهندس ذكاء اصطناعي ومطوّر ويب","",json.dumps(s),time.time())).lastrowid
        seed=[("link","🌐 موقعي — Portfolio","https://baraa-abu-musameh.vercel.app"),("link","🚀 FlowMind","https://flowmind-sigma.vercel.app"),("link","🧠 LLM Personal Memory","https://llm-personal-memory-demo.vercel.app"),("link","📊 InsightAI — محلل البيانات","https://insightai-arabic-data-analyst.vercel.app"),("text","كل روابطي ومشاريعي بمكان واحد — كل الميزات مجانية",""),("faq","شو الخدمات؟","مواقع، تطبيقات ويب، حلول ذكاء اصطناعي وأتمتة.")]
        for i,(t,title,url) in enumerate(seed):
            data={"answer":url} if t=="faq" else {}
            c.execute("INSERT INTO blocks(profile_id,type,title,url,data,position) VALUES(?,?,?,?,?,?)",(pid,t,title,"" if t=="faq" else url,json.dumps(data),i))
        c.execute("INSERT INTO products(profile_id,name,price,description) VALUES(?,?,?,?)",(pid,"استشارة مشروع — Project consultation",0,"جلسة تعريفية مجانية"))
    c.commit(); c.close()

_hash_sem = threading.Semaphore(2)
def _scrypt(p,salt):
    with _hash_sem: return hashlib.scrypt(p.encode(),salt=salt,n=16384,r=8,p=1).hex()
def hash_pw(p):
    salt=secrets.token_hex(16); return f"{salt}${_scrypt(p,bytes.fromhex(salt))}"
def check_pw(p,stored):
    try:
        salt,h=stored.split("$"); return hmac.compare_digest(_scrypt(p,bytes.fromhex(salt)),h)
    except Exception: return False
init()

def rows(cur): return [dict(r) for r in cur.fetchall()]
def profile_dict(r):
    d=dict(r); d["settings"]={**DEFAULT_SETTINGS,**json.loads(d.get("settings") or "{}")}; return d
def block_dict(r):
    d=dict(r); d["data"]=json.loads(d.get("data") or "{}"); d["rules"]=json.loads(d.get("rules") or "{}"); d["locked"]=bool(d.pop("lock_hash","")); return d
def current_user(req):
    tok=req.cookies.get("lh_session","")
    if not tok: return None
    c=db(); r=c.execute("SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=?",(tok,)).fetchone(); c.close()
    return dict(r) if r else None
def need(req):
    u=current_user(req)
    if not u: raise PermissionError
    return u
def own_profile(c,uid,pid):
    r=c.execute("SELECT * FROM profiles WHERE id=? AND user_id=?",(pid,uid)).fetchone()
    if not r: raise LookupError
    return r
@app.exception_handler(PermissionError)
async def perm(_,e): return JSONResponse({"error":"login required"},401)
@app.exception_handler(LookupError)
async def look(_,e): return JSONResponse({"error":"not found"},404)

def slugify(s): return re.sub(r"[^a-z0-9_-]+","-",s.lower()).strip("-")[:40] or secrets.token_hex(4)

@app.get("/health")
def health(): return {"status":"ok","service":"LinkHub","version":"1.0.0","cost":"free","all_features_free":True}

@app.post("/api/auth/register")
def register(req:Request,b:dict=Body(default={})):
    email=(b.get("email") or "").strip().lower(); pw=b.get("password") or ""; name=b.get("name") or "Creator"
    if "@" not in email or len(pw)<6: return JSONResponse({"error":"valid email and password 6+ required"},400)
    c=db()
    try: uid=c.execute("INSERT INTO users(email,name,pw,created) VALUES(?,?,?,?)",(email,name,hash_pw(pw),time.time())).lastrowid
    except sqlite3.IntegrityError: return JSONResponse({"error":"email already registered"},409)
    slug=slugify(b.get("slug") or name)
    if c.execute("SELECT 1 FROM profiles WHERE slug=?",(slug,)).fetchone(): slug=slug+"-"+secrets.token_hex(2)
    pid=c.execute("INSERT INTO profiles(user_id,slug,name,bio,avatar,settings,created) VALUES(?,?,?,?,?,?,?)",(uid,slug,name,b.get("bio",""),"",json.dumps(DEFAULT_SETTINGS),time.time())).lastrowid
    c.execute("INSERT INTO blocks(profile_id,type,title,url,data,position) VALUES(?,?,?,?,?,0)",(pid,"link","رابطي الأول — My first link","https://example.com","{}"))
    tok=secrets.token_urlsafe(32); c.execute("INSERT INTO sessions VALUES(?,?,?)",(tok,uid,time.time())); c.commit(); c.close()
    r=JSONResponse({"ok":True,"profile_id":pid,"slug":slug}); r.set_cookie("lh_session",tok,httponly=True,samesite="lax",max_age=2592000); return r

@app.post("/api/auth/login")
def login(req:Request,b:dict=Body(default={})):
    c=db(); u=c.execute("SELECT * FROM users WHERE email=?",((b.get("email") or "").lower(),)).fetchone()
    if not u or not check_pw(b.get("password") or "",u["pw"]): return JSONResponse({"error":"invalid credentials"},401)
    tok=secrets.token_urlsafe(32); c.execute("INSERT INTO sessions VALUES(?,?,?)",(tok,u["id"],time.time())); c.commit(); c.close()
    r=JSONResponse({"ok":True,"name":u["name"]}); r.set_cookie("lh_session",tok,httponly=True,samesite="lax",max_age=2592000); return r

@app.post("/api/auth/logout")
def logout(req:Request):
    c=db(); c.execute("DELETE FROM sessions WHERE token=?",(req.cookies.get("lh_session",""),)); c.commit(); c.close()
    r=JSONResponse({"ok":True}); r.delete_cookie("lh_session"); return r

@app.get("/api/me")
def me(req:Request):
    u=current_user(req)
    if not u: return {"user":None,"profiles":[]}
    c=db(); ps=[profile_dict(r) for r in c.execute("SELECT * FROM profiles WHERE user_id=? ORDER BY id",(u["id"],))]; c.close()
    return {"user":{"id":u["id"],"email":u["email"],"name":u["name"]},"profiles":ps}

@app.post("/api/profiles")
def create_profile(req:Request,b:dict=Body(default={})):
    u=need(req); slug=slugify(b.get("slug") or b.get("name") or "profile"); c=db()
    if c.execute("SELECT 1 FROM profiles WHERE slug=?",(slug,)).fetchone(): return JSONResponse({"error":"slug taken"},409)
    pid=c.execute("INSERT INTO profiles(user_id,slug,name,bio,avatar,settings,created) VALUES(?,?,?,?,?,?,?)",(u["id"],slug,b.get("name","New profile"),b.get("bio",""),b.get("avatar",""),json.dumps(DEFAULT_SETTINGS),time.time())).lastrowid
    c.commit(); r=profile_dict(c.execute("SELECT * FROM profiles WHERE id=?",(pid,)).fetchone()); c.close(); return r

@app.put("/api/profiles/{pid}")
def update_profile(pid:int,req:Request,b:dict=Body(default={})):
    u=need(req); c=db(); p=profile_dict(own_profile(c,u["id"],pid))
    settings={**p["settings"],**(b.get("settings") or {})}
    slug=slugify(b.get("slug") or p["slug"])
    clash=c.execute("SELECT 1 FROM profiles WHERE slug=? AND id<>?",(slug,pid)).fetchone()
    if clash: return JSONResponse({"error":"slug taken"},409)
    c.execute("UPDATE profiles SET slug=?,name=?,bio=?,avatar=?,settings=? WHERE id=?",(slug,b.get("name",p["name"]),b.get("bio",p["bio"]),b.get("avatar",p["avatar"]),json.dumps(settings),pid)); c.commit()
    r=profile_dict(c.execute("SELECT * FROM profiles WHERE id=?",(pid,)).fetchone()); c.close(); return r

@app.delete("/api/profiles/{pid}")
def delete_profile(pid:int,req:Request):
    u=need(req); c=db(); own_profile(c,u["id"],pid)
    for t in ["blocks","events","subscribers","products","orders","discounts","messages","broadcasts","shortlinks"]:
        c.execute(f"DELETE FROM {t} WHERE profile_id=?",(pid,))
    c.execute("DELETE FROM profiles WHERE id=?",(pid,)); c.commit(); c.close(); return {"ok":True}

@app.get("/api/profiles/{pid}/blocks")
def list_blocks(pid:int,req:Request):
    u=need(req); c=db(); own_profile(c,u["id"],pid)
    r=[block_dict(x) for x in c.execute("SELECT * FROM blocks WHERE profile_id=? ORDER BY position,id",(pid,))]; c.close(); return r

@app.post("/api/profiles/{pid}/blocks")
def add_block(pid:int,req:Request,b:dict=Body(default={})):
    u=need(req); c=db(); own_profile(c,u["id"],pid)
    pos=c.execute("SELECT COALESCE(MAX(position),-1)+1 FROM blocks WHERE profile_id=?",(pid,)).fetchone()[0]
    lock=hash_pw(b["lock_code"]) if b.get("lock_code") else ""
    bid=c.execute("INSERT INTO blocks(profile_id,type,title,url,data,position,active,collection,starts_at,ends_at,animation,priority,lock_hash,rules) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
      (pid,b.get("type","link"),b.get("title",""),b.get("url",""),json.dumps(b.get("data") or {}),pos,1 if b.get("active",True) else 0,b.get("collection",""),b.get("starts_at",""),b.get("ends_at",""),b.get("animation",""),int(b.get("priority") or 0),lock,json.dumps(b.get("rules") or {}))).lastrowid
    c.commit(); r=block_dict(c.execute("SELECT * FROM blocks WHERE id=?",(bid,)).fetchone()); c.close(); return r

@app.put("/api/blocks/{bid}")
def update_block(bid:int,req:Request,b:dict=Body(default={})):
    u=need(req); c=db()
    r=c.execute("SELECT b.* FROM blocks b JOIN profiles p ON p.id=b.profile_id WHERE b.id=? AND p.user_id=?",(bid,u["id"])).fetchone()
    if not r: raise LookupError
    d=block_dict(r); lock=r["lock_hash"]
    if "lock_code" in b: lock=hash_pw(b["lock_code"]) if b["lock_code"] else ""
    c.execute("UPDATE blocks SET type=?,title=?,url=?,data=?,active=?,collection=?,starts_at=?,ends_at=?,animation=?,priority=?,lock_hash=?,rules=? WHERE id=?",
      (b.get("type",d["type"]),b.get("title",d["title"]),b.get("url",d["url"]),json.dumps(b.get("data",d["data"])),1 if b.get("active",d["active"]) else 0,b.get("collection",d["collection"]),b.get("starts_at",d["starts_at"]),b.get("ends_at",d["ends_at"]),b.get("animation",d["animation"]),int(b.get("priority",d["priority"]) or 0),lock,json.dumps(b.get("rules",d["rules"])),bid))
    c.commit(); out=block_dict(c.execute("SELECT * FROM blocks WHERE id=?",(bid,)).fetchone()); c.close(); return out

@app.delete("/api/blocks/{bid}")
def delete_block(bid:int,req:Request):
    u=need(req); c=db(); c.execute("DELETE FROM blocks WHERE id=? AND profile_id IN (SELECT id FROM profiles WHERE user_id=?)",(bid,u["id"])); c.commit(); c.close(); return {"ok":True}

@app.post("/api/profiles/{pid}/reorder")
def reorder(pid:int,req:Request,b:dict=Body(default={})):
    u=need(req); c=db(); own_profile(c,u["id"],pid)
    for i,bid in enumerate(b.get("ids") or []): c.execute("UPDATE blocks SET position=? WHERE id=? AND profile_id=?",(i,bid,pid))
    c.commit(); c.close(); return {"ok":True}

def visible(b,now=None):
    if not b["active"]: return False
    now=now or datetime.now(timezone.utc).isoformat()
    if b["starts_at"] and now<b["starts_at"]: return False
    if b["ends_at"] and now>b["ends_at"]: return False
    return True

@app.get("/api/public/{slug}")
def public_profile(slug:str,req:Request):
    c=db(); r=c.execute("SELECT * FROM profiles WHERE slug=?",(slug,)).fetchone()
    if not r: raise LookupError
    p=profile_dict(r)
    if p["settings"].get("visibility")=="private": return JSONResponse({"error":"private profile"},403)
    blocks=[block_dict(x) for x in c.execute("SELECT * FROM blocks WHERE profile_id=? ORDER BY priority DESC,position,id",(p["id"],))]
    blocks=[b for b in blocks if visible(b)]
    for b in blocks:
        if b["locked"]: b["url"]=""
    products=rows(c.execute("SELECT * FROM products WHERE profile_id=? AND active=1",(p["id"],)))
    ua=req.headers.get("user-agent",""); device="mobile" if re.search(r"Mobile|Android|iPhone",ua) else "desktop"
    c.execute("INSERT INTO events(profile_id,block_id,kind,referrer,device,country,ts) VALUES(?,NULL,'view',?,?,?,?)",(p["id"],req.headers.get("referer",""),device,req.headers.get("x-vercel-ip-country",""),time.time()))
    c.commit(); c.close()
    return {"profile":p,"blocks":blocks,"products":products}

@app.post("/api/public/{slug}/click/{bid}")
def click(slug:str,bid:int,req:Request,b:dict=Body(default={})):
    c=db(); p=c.execute("SELECT * FROM profiles WHERE slug=?",(slug,)).fetchone()
    if not p: raise LookupError
    blk=c.execute("SELECT * FROM blocks WHERE id=? AND profile_id=?",(bid,p["id"])).fetchone()
    if not blk: raise LookupError
    if blk["lock_hash"] and not check_pw(b.get("code") or "",blk["lock_hash"]): return JSONResponse({"error":"locked","locked":True},403)
    ua=req.headers.get("user-agent",""); device="mobile" if re.search(r"Mobile|Android|iPhone",ua) else "desktop"
    c.execute("INSERT INTO events(profile_id,block_id,kind,referrer,device,country,ts) VALUES(?,?,'click',?,?,?,?)",(p["id"],bid,req.headers.get("referer",""),device,req.headers.get("x-vercel-ip-country",""),time.time())); c.commit(); c.close()
    return {"url":blk["url"]}

@app.post("/api/public/{slug}/subscribe")
def subscribe(slug:str,req:Request,b:dict=Body(default={})):
    c=db(); p=c.execute("SELECT * FROM profiles WHERE slug=?",(slug,)).fetchone()
    if not p: raise LookupError
    if not (b.get("email") or b.get("phone")): return JSONResponse({"error":"email or phone required"},400)
    c.execute("INSERT INTO subscribers(profile_id,email,phone,ts) VALUES(?,?,?,?)",(p["id"],b.get("email",""),b.get("phone",""),time.time())); c.commit(); c.close(); return {"ok":True}

@app.post("/api/public/{slug}/message")
def pub_message(slug:str,req:Request,b:dict=Body(default={})):
    c=db(); p=c.execute("SELECT * FROM profiles WHERE slug=?",(slug,)).fetchone()
    if not p: raise LookupError
    c.execute("INSERT INTO messages(profile_id,sender,body,direction,ts) VALUES(?,?,?,'in',?)",(p["id"],b.get("sender","Visitor"),b.get("body",""),time.time())); c.commit(); c.close(); return {"ok":True}

@app.post("/api/public/{slug}/order")
def order(slug:str,req:Request,b:dict=Body(default={})):
    c=db(); p=c.execute("SELECT * FROM profiles WHERE slug=?",(slug,)).fetchone()
    if not p: raise LookupError
    prod=c.execute("SELECT * FROM products WHERE id=? AND profile_id=?",(b.get("product_id"),p["id"])).fetchone()
    if not prod: raise LookupError
    qty=max(1,int(b.get("qty") or 1)); total=prod["price"]*qty
    d=c.execute("SELECT * FROM discounts WHERE profile_id=? AND code=?",(p["id"],(b.get("discount") or "").upper())).fetchone()
    if d: total*= (1-d["percent"]/100)
    oid=c.execute("INSERT INTO orders(profile_id,product_id,buyer,email,qty,total,discount,status,ts) VALUES(?,?,?,?,?,?,?,'demo-paid',?)",(p["id"],prod["id"],b.get("buyer",""),b.get("email",""),qty,round(total,2),b.get("discount",""),time.time())).lastrowid
    c.commit(); c.close(); return {"ok":True,"order_id":oid,"total":round(total,2),"note":"demo checkout — no real payment taken"}

@app.get("/api/profiles/{pid}/analytics")
def analytics(pid:int,req:Request,days:int=30):
    u=need(req); c=db(); own_profile(c,u["id"],pid); since=time.time()-days*86400
    def count(kind): return c.execute("SELECT COUNT(*) FROM events WHERE profile_id=? AND kind=? AND ts>=?",(pid,kind,since)).fetchone()[0]
    views,clicks=count("view"),count("click")
    daily=rows(c.execute("SELECT date(ts,'unixepoch') day,kind,COUNT(*) n FROM events WHERE profile_id=? AND ts>=? GROUP BY day,kind ORDER BY day",(pid,since)))
    top=rows(c.execute("SELECT b.title,COUNT(*) clicks FROM events e JOIN blocks b ON b.id=e.block_id WHERE e.profile_id=? AND e.kind='click' AND e.ts>=? GROUP BY b.id ORDER BY clicks DESC LIMIT 10",(pid,since)))
    refs=rows(c.execute("SELECT COALESCE(NULLIF(referrer,''),'direct') referrer,COUNT(*) n FROM events WHERE profile_id=? AND ts>=? GROUP BY referrer ORDER BY n DESC LIMIT 10",(pid,since)))
    devices=rows(c.execute("SELECT device,COUNT(*) n FROM events WHERE profile_id=? AND ts>=? GROUP BY device",(pid,since)))
    countries=rows(c.execute("SELECT COALESCE(NULLIF(country,''),'unknown') country,COUNT(*) n FROM events WHERE profile_id=? AND ts>=? GROUP BY country ORDER BY n DESC LIMIT 10",(pid,since)))
    subs=c.execute("SELECT COUNT(*) FROM subscribers WHERE profile_id=?",(pid,)).fetchone()[0]
    revenue=c.execute("SELECT COALESCE(SUM(total),0) FROM orders WHERE profile_id=?",(pid,)).fetchone()[0]
    c.close(); return {"views":views,"clicks":clicks,"ctr":round(clicks/views*100,1) if views else 0,"daily":daily,"top_links":top,"referrers":refs,"devices":devices,"countries":countries,"subscribers":subs,"revenue":revenue}

@app.get("/api/profiles/{pid}/export.csv")
def export_csv(pid:int,req:Request):
    u=need(req); c=db(); own_profile(c,u["id"],pid)
    out=io.StringIO(); w=csv.writer(out); w.writerow(["kind","block_id","referrer","device","country","timestamp"])
    for r in c.execute("SELECT kind,block_id,referrer,device,country,ts FROM events WHERE profile_id=? ORDER BY ts",(pid,)): w.writerow(list(r))
    c.close(); return PlainTextResponse(out.getvalue(),media_type="text/csv",headers={"Content-Disposition":"attachment; filename=linkhub-analytics.csv"})

@app.get("/api/qr")
def qr(text:str):
    try:
        import segno; buf=io.BytesIO(); segno.make(text,error="m").save(buf,kind="svg",scale=6,border=2)
        return Response(buf.getvalue(),media_type="image/svg+xml")
    except Exception:
        return RedirectResponse("https://api.qrserver.com/v1/create-qr-code/?size=300x300&data="+text)

@app.get("/s/{code}")
def short(code:str):
    c=db(); r=c.execute("SELECT * FROM shortlinks WHERE code=?",(code,)).fetchone()
    if not r: raise LookupError
    c.execute("UPDATE shortlinks SET clicks=clicks+1 WHERE code=?",(code,)); c.commit(); c.close(); return RedirectResponse(r["url"])

@app.get("/api/profiles/{pid}/mediakit")
def mediakit(pid:int,req:Request):
    a=analytics(pid,req,90); u=need(req); c=db(); p=profile_dict(own_profile(c,u["id"],pid)); c.close()
    return {"profile":p,"stats":a,"generated":datetime.now(timezone.utc).isoformat()}

# Generic owned collections: products, discounts, broadcasts, shortlinks
TABLES={"products":["name","price","image","description","stock","active"],"discounts":["code","percent"],"broadcasts":["title","body","audience"],"shortlinks":["code","url"]}
@app.get("/api/profiles/{pid}/{coll}")
def list_coll(pid:int,coll:str,req:Request):
    u=need(req); c=db(); own_profile(c,u["id"],pid)
    if coll=="subscribers": r=rows(c.execute("SELECT * FROM subscribers WHERE profile_id=? ORDER BY id DESC",(pid,)))
    elif coll=="orders": r=rows(c.execute("SELECT o.*,p.name product FROM orders o LEFT JOIN products p ON p.id=o.product_id WHERE o.profile_id=? ORDER BY o.id DESC",(pid,)))
    elif coll=="messages": r=rows(c.execute("SELECT * FROM messages WHERE profile_id=? ORDER BY id DESC",(pid,)))
    elif coll in TABLES: r=rows(c.execute(f"SELECT * FROM {coll} WHERE profile_id=?",(pid,)))
    else: raise LookupError
    c.close(); return r

@app.post("/api/profiles/{pid}/{coll}")
def add_coll(pid:int,coll:str,req:Request,b:dict=Body(default={})):
    u=need(req); c=db(); own_profile(c,u["id"],pid)
    if coll=="messages":
        c.execute("INSERT INTO messages(profile_id,sender,body,direction,ts,read) VALUES(?,?,?,'out',?,1)",(pid,"Owner",b.get("body",""),time.time()))
    elif coll in TABLES:
        fields=TABLES[coll]; vals=[b.get(f,"" if f not in ("price","percent","stock","active") else 0) for f in fields]
        if coll=="shortlinks" and not b.get("code"): vals[0]=secrets.token_urlsafe(5)
        if coll=="discounts": vals[0]=str(vals[0]).upper()
        c.execute(f"INSERT INTO {coll}(profile_id,{','.join(fields)}) VALUES({','.join('?'*(len(fields)+1))})",[pid]+vals)
        if coll=="broadcasts":
            subs=c.execute("SELECT COUNT(*) FROM subscribers WHERE profile_id=?",(pid,)).fetchone()[0]
            c.commit(); c.close(); return {"ok":True,"recipients":subs,"note":"broadcast queued to subscribers (demo delivery)"}
    else: raise LookupError
    c.commit(); c.close(); return {"ok":True}

@app.delete("/api/profiles/{pid}/{coll}/{item_id}")
def del_coll(pid:int,coll:str,item_id:str,req:Request):
    u=need(req); c=db(); own_profile(c,u["id"],pid)
    if coll not in TABLES and coll not in ("subscribers","messages","orders"): raise LookupError
    key="code" if coll=="shortlinks" else "id"
    c.execute(f"DELETE FROM {coll} WHERE profile_id=? AND {key}=?",(pid,item_id)); c.commit(); c.close(); return {"ok":True}

INDEX=(BASE/"static"/"index.html").read_text(encoding="utf-8")
INDEX_ETAG='"'+hashlib.sha256(INDEX.encode()).hexdigest()[:24]+'"'
def page(req:Request):
    headers={"ETag":INDEX_ETAG,"Cache-Control":"public, max-age=0, s-maxage=60, stale-while-revalidate=600"}
    if req.headers.get("if-none-match")==INDEX_ETAG: return Response(status_code=304,headers=headers)
    return HTMLResponse(INDEX,headers=headers)
@app.get("/",response_class=HTMLResponse)
def home(req:Request): return page(req)
@app.get("/admin",response_class=HTMLResponse)
def admin(req:Request): return page(req)
@app.get("/register",response_class=HTMLResponse)
def register_page(req:Request): return page(req)
@app.get("/login",response_class=HTMLResponse)
def login_page(req:Request): return page(req)
@app.get("/signup",response_class=HTMLResponse)
def signup_page(req:Request): return RedirectResponse("/register",status_code=307)
@app.get("/u/{slug}",response_class=HTMLResponse)
def public_page(slug:str,req:Request): return page(req)
app.mount("/static",StaticFiles(directory=BASE/"static"),name="static")
