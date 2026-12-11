#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os
import json
import hashlib
import zlib
import base64
import struct
import logging
from copy import deepcopy
from typing import Optional, Dict, Any

import aiohttp
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

try:
    import brotli
    BROTLI_OK = True
except Exception:
    BROTLI_OK = False

try:
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import unpad
    AES_OK = True
except Exception:
    AES_OK = False

logging.basicConfig(format="[%(asctime)s] %(levelname)s > %(message)s", datefmt="%H:%M:%S", level=logging.INFO)
log = logging.getLogger("YASSER_SERVER")

# ==================== إعدادات CPM المستخرجة ====================
AK = "AIzaSyAe_aOVT1gSfmHKBrorFvX4fRwN5nODXVA"
UL = "https://europe-west1-cp-multiplayer.cloudfunctions.net/GetPlayerRecords3"
US = "https://europe-west1-cp-multiplayer.cloudfunctions.net/SavePlayerRecordsPartially8"
UC = "https://identitytoolkit.googleapis.com/v1/accounts:update?key=" + AK
USU = "https://identitytoolkit.googleapis.com/v1/accounts:signUp?key=" + AK
ULG = "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key=" + AK

HDR = {
    "Accept": "*/*",
    "Accept-Encoding": "gzip",
    "Content-Type": "application/json",
    "User-Agent": "UnityPlayer/2022.3.62f2",
    "X-Unity-Version": "2022.3.62f2",
}

COM = 50000000
COC = 999999

FEATURE_MAP = {
    "w16": "w16",
    "smoke": "smoke",
    "fuel": "fuel",
    "dmg": "dmg",
    "horns": "horns",
    "anims": "anims",
}

# ==================== التشفير والترميز الثنائي ====================
def xk(f):
    c = list(str(f or ""))
    if len(c) >= 9:
        c[1], c[8] = c[8], c[1]
    if len(c) >= 3:
        c.pop(2)
    if len(c) >= 5:
        c.append(c[4])
    return "".join(c).encode() or b"0"

def xd(d, k):
    kl = len(k)
    return bytes(b ^ k[i % kl] for i, b in enumerate(d))

def hm(t):
    return hashlib.md5(str(t).encode()).digest()

def hs(t):
    return hashlib.sha1(str(t).encode()).digest()[:16]

def gk(u, p=None, m=None):
    ks = [hm("olzhas_carparking")]
    if p:
        ks += [hm(p), hs(p)]
    if u:
        ks += [hm(u), hs(u)]
    if m:
        ks.append(hm(m))
    return ks

def inf(d):
    if BROTLI_OK:
        try:
            return brotli.decompress(d)
        except Exception:
            pass
    try:
        return zlib.decompress(d, zlib.MAX_WBITS | 16)
    except Exception:
        pass
    try:
        return zlib.decompress(d)
    except Exception:
        pass
    return None

def ad(d, k):
    if not AES_OK:
        return None
    try:
        c = AES.new(k[:16], AES.MODE_CBC, b"\x00" * 16)
        return unpad(c.decrypt(d), 16)
    except Exception:
        return None

class W:
    def __init__(s):
        s.p = []
    def byte(s, v):
        s.p.append(bytes([int(v or 0) & 0xFF]))
    def i32(s, v):
        s.p.append(struct.pack("<i", int(v or 0)))
    def f32(s, v):
        s.p.append(struct.pack("<f", float(v or 0.0)))
    def string(s, x):
        if x is None:
            s.p.append(struct.pack("<i", -1))
            return
        x = str(x)
        if x == "":
            s.p.append(struct.pack("<i", 0))
            return
        e = x.encode("utf-8")
        s.p.append(struct.pack("<ii", -(len(e)) - 1, len(x)) + e)
    def array(s, l, fn):
        if l is None:
            s.p.append(struct.pack("<i", -1))
            return
        s.p.append(struct.pack("<i", len(l)))
        for it in l:
            fn(it)
    def equip(s, d):
        if not d:
            s.byte(0)
            return
        s.byte(13)
        for k in ["hair", "face", "beard", "cap", "mask", "top", "gloves", "bag", "pants", "shoes", "glasses", "SelectedEquipments"]:
            s.array(d.get(k, []), s.i32)
        s.i32(d.get("Gender", 0))
    def plates(s, d):
        if not d:
            s.byte(0)
            return
        s.byte(1)
        pl = d.get("allPlates", [])
        s.p.append(struct.pack("<i", len(pl)))
        for p in pl:
            s.byte(4)
            s.i32(p.get("plateId", 0))
            s.i32(p.get("frontCarId", 0))
            s.i32(p.get("rearCarId", 0))
            vs = p.get("vinyls", [])
            s.p.append(struct.pack("<i", len(vs)))
            for v in vs:
                s.byte(4)
                vecs = v.get("vectors", [])
                s.p.append(struct.pack("<i", len(vecs)))
                for vv in vecs:
                    s.p.append(struct.pack("<fff", vv.get("x", 0), vv.get("y", 0), vv.get("z", 0)))
                s.array(v.get("v", []), s.string)
                s.array(v.get("floats", []), s.f32)
                s.string(v.get("text", ""))
    def carstat(s, d):
        if not d:
            s.byte(0)
            return
        s.byte(2)
        s.array(d.get("carGeneratedIDs", []), s.string)
        s.array(d.get("carStatus", []), s.i32)
    def build(s):
        return b"".join(s.p)

class R:
    def __init__(s, d):
        s.b = d
        s.p = 0
    def ok(s, n):
        return s.p + n <= len(s.b)
    def byte(s):
        if not s.ok(1):
            return 0
        v = s.b[s.p]
        s.p += 1
        return v
    def i32(s):
        if not s.ok(4):
            s.p = len(s.b)
            return 0
        v = struct.unpack_from("<i", s.b, s.p)[0]
        s.p += 4
        return v
    def f32(s):
        if not s.ok(4):
            s.p = len(s.b)
            return 0.0
        v = struct.unpack_from("<f", s.b, s.p)[0]
        s.p += 4
        return v
    def string(s):
        m = s.i32()
        if m in (0, -1):
            return ""
        ln = (-m) - 1 if m < -1 else m
        if m < -1:
            s.i32()
        ln = max(0, min(ln, 1000000))
        if not s.ok(ln):
            return ""
        return s.b[s.p:s.p + ln].decode("utf-8", "replace").replace("\x00", "").strip()
    def array(s, fn):
        n = s.i32()
        if n <= 0 or n > 1000000:
            return []
        out = []
        for _ in range(n):
            if s.p >= len(s.b):
                break
            v = fn()
            if v is not None:
                out.append(v)
        return out
    def map(s):
        n = s.i32()
        if n <= 0 or n > 1000000:
            return {}
        out = {}
        for _ in range(n):
            if s.p >= len(s.b):
                break
            out[s.i32()] = s.i32()
        return out
    def equip(s):
        if s.byte() == 0:
            return None
        return {
            "hair": s.array(s.i32),
            "face": s.array(s.i32),
            "beard": s.array(s.i32),
            "cap": s.array(s.i32),
            "mask": s.array(s.i32),
            "top": s.array(s.i32),
            "gloves": s.array(s.i32),
            "bag": s.array(s.i32),
            "pants": s.array(s.i32),
            "shoes": s.array(s.i32),
            "glasses": s.array(s.i32),
            "SelectedEquipments": s.array(s.i32),
            "Gender": s.i32(),
        }

def rp(raw):
    r = R(raw)
    if r.byte() == 0:
        return None
    p = {}
    p["Name"] = r.string()
    p["money"] = r.i32()
    p["coin"] = r.i32()
    p["localID"] = r.string()
    p["boughtFsos"] = r.array(r.i32)
    def fr():
        r.byte()
        return {"id": r.string(), "Name": r.string(), "accountID": r.string()}
    p["FriendsID"] = r.array(fr)
    p["LevelsDoneTime"] = r.array(r.f32)
    p["floats"] = r.array(r.f32)
    p["integers"] = r.array(r.i32)
    p["fcar"] = r.array(r.i32)
    p["favouriteWheels"] = r.array(r.i32)
    p["favouriteVinyls"] = r.array(r.i32)
    p["favouriteEmojis"] = r.array(r.i32)
    p["personEquipmentsMale"] = r.equip()
    p["personEquipmentsFemale"] = r.equip()
    if r.byte() == 0:
        p["platesData"] = None
    else:
        def vc():
            return {"x": r.f32(), "y": r.f32(), "z": r.f32()}
        def vl():
            r.byte()
            return {"vectors": r.array(vc), "v": r.array(r.string), "floats": r.array(r.f32), "text": r.string()}
        def pl():
            r.byte()
            return {"plateId": r.i32(), "frontCarId": r.i32(), "rearCarId": r.i32(), "vinyls": r.array(vl)}
        p["platesData"] = {"allPlates": r.array(pl)}
    if r.byte() == 0:
        p["carIDnStatus"] = None
    else:
        p["carIDnStatus"] = {"carGeneratedIDs": r.array(r.string), "carStatus": r.array(r.i32)}
    p["allData"] = r.string()
    p["flags"] = r.map()
    p["animations"] = r.array(r.i32)
    p["emojiPacks"] = r.array(r.i32)
    p["wheels"] = r.array(r.i32)
    p["boughtPoliceLights"] = r.array(r.i32)
    p["boughtPoliceSirens"] = r.array(r.i32)
    return p

def da(raw):
    ls = [raw]
    l1 = inf(raw)
    l2 = None
    if l1:
        ls.append(l1)
        l2 = inf(l1)
    if l2:
        ls.append(l2)
    for buf in ls:
        if not buf:
            continue
        if buf[0] in (17, 23, 24):
            try:
                res = rp(buf)
                if res and res.get("Name") is not None:
                    return res
            except Exception:
                pass
        try:
            cl = buf[3:] if buf[:2] == b"\xef\xbb" else buf
            if cl and cl[0] == 123:
                return json.loads(cl.decode("utf-8"))
        except Exception:
            pass
    return None

def un(b64, fuid, pwd=None, mail=None):
    if isinstance(b64, str):
        pad = (4 - len(b64) % 4) % 4
        if pad:
            b64 = b64 + "=" * pad
    try:
        raw = base64.b64decode(b64)
    except Exception:
        return {"ok": False, "err": "b64"}
    d = da(raw)
    if d:
        return {"ok": True, "data": d}
    if fuid:
        try:
            x = inf(xd(raw, xk(fuid)))
            if x:
                r = da(x)
                if r:
                    return {"ok": True, "data": r}
        except Exception:
            pass
    for k in gk(fuid or "", pwd, mail):
        pt = ad(raw, k)
        if not pt:
            continue
        r = da(pt)
        if r:
            return {"ok": True, "data": r}
    return {"ok": False, "err": "no_decrypt"}

FLDS = [
    (1, "localID"), (2, "money"), (3, "Name"), (4, "coin"), (5, "allData"),
    (6, "boughtFsos"), (7, "boughtPoliceLights"), (8, "boughtPoliceSirens"),
    (9, "FriendsID"), (10, "LevelsDoneTime"), (11, "floats"), (12, "integers"),
    (13, "fcar"), (14, "favouriteWheels"), (15, "favouriteVinyls"),
    (16, "favouriteEmojis"), (18, "emojiPacks"), (41, "personEquipmentsMale"),
    (42, "personEquipmentsFemale"), (43, "platesData"), (44, "carIDnStatus"),
    (45, "flags"), (46, "animations"), (48, "wheels"),
]
IL = {6, 7, 8, 12, 13, 14, 15, 16, 18, 46, 48}
FLL = {10, 11}

def pf(fid, val):
    w = W()
    if fid in (1, 3, 5):
        w.string(val)
        return w.build()
    if fid in (2, 4):
        w.i32(val or 0)
        return w.build()
    if fid == 9:
        fr = val or []
        w.p.append(struct.pack("<i", len(fr)))
        for f in fr:
            f = f or {}
            w.byte(3)
            w.string(f.get("id", ""))
            w.string(f.get("Name", ""))
            w.string(f.get("accountID", ""))
        return w.build()
    if fid in IL:
        w.array(val or [], w.i32)
        return w.build()
    if fid in FLL:
        w.array(val or [], w.f32)
        return w.build()
    if fid in (41, 42):
        w.equip(val)
        return w.build()
    if fid == 43:
        w.plates(val)
        return w.build()
    if fid == 44:
        w.carstat(val)
        return w.build()
    if fid == 45:
        fl = val or {}
        w.p.append(struct.pack("<i", len(fl)))
        for k, v in fl.items():
            w.i32(int(k))
            w.i32(int(v))
        return w.build()
    return None

def bf(rec, fuid, base=None, force=None):
    force = set(force or [])
    force.add("localID")
    picked = []
    for fid, key in FLDS:
        v = rec.get(key)
        if v is None:
            continue
        if key == "allData":
            if isinstance(v, str) and len(v) < 10 and "allData" not in force:
                continue
        if key in force:
            ok = True
        elif base is not None:
            bv = base.get(key)
            ok = (json.dumps(v, sort_keys=True) != json.dumps(bv, sort_keys=True)) if isinstance(v, (dict, list)) else (v != bv)
        else:
            ok = True
        if not ok:
            continue
        blob = pf(fid, v)
        if blob is not None:
            picked.append((fid, blob))
    body = [struct.pack("<i", len(picked))]
    for fid, blob in picked:
        body.append(struct.pack("<hi", fid, len(blob)))
        body.append(blob)
    packed = b"".join(body)
    comp = brotli.compress(packed, quality=1) if BROTLI_OK else zlib.compress(packed, 1)
    return base64.b64encode(xd(comp, xk(fuid))).decode("ascii")

# ==================== محرك CPM ====================
class ME:
    def __init__(self):
        self.mem: Dict[str, Any] = {}
        self._info: Dict[str, Dict[str, Any]] = {}

    def _key(self, email: str) -> str:
        return (email or "").strip().lower()

    def store(self, mail: str, tok: str, pwd: str, fuid: str):
        k = self._key(mail)
        self._info[k] = {"token": tok, "mail": mail.strip(), "pwd": pwd, "fuid": fuid}

    def info(self, mail: str):
        return self._info.get(self._key(mail))

    def gp(self, mail: str):
        return self.mem.get(self._key(mail), {})

    def pp(self, mail: str, data: Dict[str, Any]):
        self.mem[self._key(mail)] = data

    async def post(self, url: str, body: Dict[str, Any], hdr: Optional[Dict[str, str]] = None, tmo: int = 30):
        try:
            if hdr is None:
                hdr = {"Content-Type": "application/json"}
            cl = {k: v for k, v in hdr.items() if k.lower() != "host"}
            timeout = aiohttp.ClientTimeout(total=tmo)
            async with aiohttp.ClientSession(timeout=timeout) as ses:
                async with ses.post(url, json=body, headers=cl) as resp:
                    txt = await resp.text()
                    try:
                        return json.loads(txt)
                    except Exception:
                        return {"raw": txt, "status": resp.status}
        except Exception as e:
            log.error("net: " + str(e))
            return None

    async def login(self, mail: str, pwd: str):
        res = await self.post(
            ULG,
            {"email": mail.strip(), "password": pwd, "returnSecureToken": True, "clientType": "CLIENT_TYPE_ANDROID"},
            {"Content-Type": "application/json"},
        )
        if res and "idToken" in res:
            return {"ok": True, "token": res["idToken"], "fuid": res.get("localId", "")}
        err_msg = "Login failed"
        if res and isinstance(res.get("error"), dict):
            err_msg = res["error"].get("message", err_msg)
        return {"ok": False, "err": err_msg}

    async def register(self, mail: str, pwd: str):
        res = await self.post(
            USU,
            {"email": mail.strip(), "password": pwd, "returnSecureToken": True},
            {"Content-Type": "application/json"},
        )
        if res and "idToken" in res:
            return {"ok": True, "token": res["idToken"], "fuid": res.get("localId", "")}
        err_msg = "Register failed"
        if res and isinstance(res.get("error"), dict):
            err_msg = res["error"].get("message", err_msg)
        return {"ok": False, "err": err_msg}

    async def pull(self, mail: str, pwd: str, hard: bool = False):
        i = self.info(mail)
        if not i:
            lr = await self.login(mail, pwd)
            if not lr.get("ok"):
                return False, lr.get("err", "login_failed")
            self.store(mail, lr["token"], pwd, lr["fuid"])
            i = self.info(mail)

        if not hard and self.gp(mail):
            return True, "ok"

        r = await self.post(UL, {"data": None}, {**HDR, "Authorization": "Bearer " + i["token"]})
        if not r or not r.get("result"):
            lr = await self.login(i["mail"], i["pwd"])
            if lr.get("ok"):
                i["token"] = lr["token"]
                self.store(i["mail"], i["token"], i["pwd"], i["fuid"])
                r = await self.post(UL, {"data": None}, {**HDR, "Authorization": "Bearer " + i["token"]})

        if not r or not r.get("result"):
            return False, "pull_failed"

        res_val = r["result"]
        if isinstance(res_val, dict):
            for k in ("data", "value", "result", "records"):
                if k in res_val:
                    res_val = res_val[k]
                    break
        d = un(res_val, i["fuid"], i["pwd"], i["mail"])
        if d.get("ok") and d.get("data"):
            self.pp(i["mail"], d["data"])
            return True, "ok"
        return False, d.get("err", "decrypt_failed")

    def isok(self, v):
        if v in (1, True):
            return True
        if isinstance(v, str):
            x = v.strip()
            if x == "1":
                return True
            try:
                return self.isok(json.loads(x))
            except Exception:
                return False
        if isinstance(v, dict):
            for k in ["result", "ok", "success"]:
                if k in v:
                    return self.isok(v[k])
            return False
        return False

    async def push(self, tok: str, rec: Dict[str, Any], fuid: str, base=None, force=None):
        fr = bf(rec, fuid, base, force)
        r = await self.post(
            US,
            {"data": {"data": fr, "deviceId": (fuid or "")[:8]}},
            {**HDR, "Authorization": "Bearer " + tok},
        )
        if r and self.isok(r):
            return True, "ok"
        return False, str(r)

    async def commit(self, mail: str, data: Dict[str, Any], force=None):
        i = self.info(mail)
        if not i:
            return {"ok": False, "err": "no_login"}
        ok, m = await self.push(i["token"], data, i["fuid"], self.gp(mail) or None, force)
        if not ok:
            lr = await self.login(i["mail"], i["pwd"])
            if lr.get("ok"):
                i["token"] = lr["token"]
                self.store(i["mail"], i["token"], i["pwd"], i["fuid"])
                ok, m = await self.push(i["token"], data, i["fuid"], self.gp(mail) or None, force)
        if ok:
            self.pp(mail, data)
            return {"ok": True}
        return {"ok": False, "err": m}

    async def patch(self, mail: str, pwd: str, changes: Dict[str, Any], force=None):
        ok_pull, err_pull = await self.pull(mail, pwd, hard=False)
        if not ok_pull:
            return {"ok": False, "err": err_pull}
        data = deepcopy(self.gp(mail))
        if not data or data.get("Name") is None:
            return {"ok": False, "err": "no_data"}
        for k, v in changes.items():
            data[k] = v
        return await self.commit(mail, data, set(force or changes.keys()))

    async def flts(self, mail: str, pwd: str, pairs):
        ok_pull, err_pull = await self.pull(mail, pwd, hard=False)
        if not ok_pull:
            return {"ok": False, "err": err_pull}
        data = deepcopy(self.gp(mail))
        if not data or data.get("Name") is None:
            return {"ok": False, "err": "no_data"}
        fl = list(data.get("floats", []))
        top = max(idx for idx, _ in pairs)
        while len(fl) <= top:
            fl.append(0.0)
        for idx, v in pairs:
            fl[idx] = float(v)
        data["floats"] = fl
        return await self.commit(mail, data)

    async def set_custom_level(self, mail: str, pwd: str, level_num: int, status: str):
        ok_pull, err_pull = await self.pull(mail, pwd, hard=True)
        if not ok_pull:
            return {"ok": False, "err": err_pull}
        data = deepcopy(self.gp(mail))
        if not data:
            return {"ok": False, "err": "no_data"}
        lvls = list(data.get("LevelsDoneTime", []))
        while len(lvls) < 50:
            lvls.append(999999.0)
        if 1 <= level_num <= 50:
            lvls[level_num - 1] = 1.0 if status == "done" else 999999.0
        data["LevelsDoneTime"] = lvls
        return await self.commit(mail, data, force={"LevelsDoneTime"})

meng = ME()

def summary_from(mail: str) -> Dict[str, Any]:
    d = meng.gp(mail) or {}
    info = meng.info(mail) or {}
    return {
        "nick": d.get("Name") or "-",
        "money": d.get("money") if d.get("money") is not None else "-",
        "coin": d.get("coin") if d.get("coin") is not None else "-",
        "id": d.get("localID") or info.get("fuid") or "-",
    }

# ==================== تطبيق FastAPI ====================
app = FastAPI(title="YASSER CPM API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class CommandReq(BaseModel):
    command: str
    email: str = ""
    password: str = ""
    amount: Optional[int] = None
    feature: Optional[str] = None
    name: Optional[str] = None
    localId: Optional[str] = None
    level: Optional[int] = None
    status: Optional[str] = None

@app.get("/health")
async def health():
    return {"ok": True}

@app.post("/api/command")
async def api_command(req: CommandReq):
    cmd = (req.command or "").strip()
    mail = (req.email or "").strip()
    pwd = req.password or ""

    if not mail or not pwd:
        return {"ok": False, "error": "Email and password required"}

    if cmd == "login":
        lr = await meng.login(mail, pwd)
        if not lr.get("ok"):
            return {"ok": False, "error": lr.get("err", "Login failed")}
        meng.store(mail, lr["token"], pwd, lr["fuid"])
        ok_p, err_p = await meng.pull(mail, pwd, hard=True)
        if not ok_p:
            return {"ok": True, "message": "Signed in (records pending)", "account": summary_from(mail), "note": err_p}
        return {"ok": True, "message": "Signed in", "account": summary_from(mail)}

    if cmd == "register_account":
        rr = await meng.register(mail, pwd)
        if not rr.get("ok"):
            return {"ok": False, "error": rr.get("err", "Register failed")}
        meng.store(mail, rr["token"], pwd, rr["fuid"])
        return {"ok": True, "message": "Account created", "account": summary_from(mail)}

    if cmd == "set_money":
        if req.amount is None:
            return {"ok": False, "error": "Invalid amount"}
        amt = min(int(req.amount), COM)
        res = await meng.patch(mail, pwd, {"money": amt})
        if not res.get("ok"):
            return {"ok": False, "error": res.get("err", "Failed")}
        return {"ok": True, "message": f"Money saved: {amt}", "account": summary_from(mail)}

    if cmd == "set_coin":
        if req.amount is None:
            return {"ok": False, "error": "Invalid amount"}
        amt = min(int(req.amount), COC)
        res = await meng.patch(mail, pwd, {"coin": amt})
        if not res.get("ok"):
            return {"ok": False, "error": res.get("err", "Failed")}
        return {"ok": True, "message": f"Coin saved: {amt}", "account": summary_from(mail)}

    if cmd == "unlock_feature":
        f = FEATURE_MAP.get((req.feature or "").strip().lower())
        if not f:
            return {"ok": False, "error": "Unsupported feature"}
        if f == "w16":
            res = await meng.flts(mail, pwd, [(32, 1.0)])
        elif f == "smoke":
            res = await meng.flts(mail, pwd, [(33, 1.0)])
        elif f == "fuel":
            res = await meng.flts(mail, pwd, [(3, 1.0)])
        elif f == "dmg":
            res = await meng.flts(mail, pwd, [(34, 1.0)])
        elif f == "horns":
            res = await meng.flts(mail, pwd, [(27, 1.0), (28, 1.0), (29, 1.0), (30, 1.0), (31, 1.0)])
        elif f == "anims":
            res = await meng.patch(mail, pwd, {"animations": list(range(1, 51))}, force={"animations"})
        else:
            return {"ok": False, "error": "Unsupported feature"}
        if not res.get("ok"):
            return {"ok": False, "error": res.get("err", "Failed")}
        return {"ok": True, "message": f"Unlocked: {req.feature}", "account": summary_from(mail)}

    if cmd == "set_name":
        nm = (req.name or "").strip()
        if not nm:
            return {"ok": False, "error": "Name required"}
        res = await meng.patch(mail, pwd, {"Name": nm}, force={"Name"})
        if not res.get("ok"):
            return {"ok": False, "error": res.get("err", "Failed")}
        return {"ok": True, "message": f"Nick updated: {nm}", "account": summary_from(mail)}

    if cmd == "set_id":
        lid = (req.localId or "").strip().upper()
        if not lid:
            return {"ok": False, "error": "ID required"}
        res = await meng.patch(mail, pwd, {"localID": lid}, force={"localID"})
        if not res.get("ok"):
            return {"ok": False, "error": res.get("err", "Failed")}
        return {"ok": True, "message": f"ID updated: {lid}", "account": summary_from(mail)}

    if cmd == "set_level":
        lvl = req.level
        st = (req.status or "done").strip().lower()
        if lvl is None or lvl < 1 or lvl > 50:
            return {"ok": False, "error": "Level must be 1..50"}
        if st not in ("done", "reset"):
            return {"ok": False, "error": "Status must be done or reset"}
        res = await meng.set_custom_level(mail, pwd, int(lvl), st)
        if not res.get("ok"):
            return {"ok": False, "error": res.get("err", "Failed")}
        return {"ok": True, "message": f"Level {lvl}: {st}", "account": summary_from(mail)}

    return {"ok": False, "error": f"Unknown command: {cmd}"}

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("server:app", host="0.0.0.0", port=port)
