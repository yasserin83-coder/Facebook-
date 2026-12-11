#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os
import json
import signal
import asyncio
import hashlib
import zlib
import base64
import struct
from copy import deepcopy
from typing import Optional, List, Any

import aiohttp
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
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

AK = os.environ.get("CPM_API_KEY", "AIzaSyAe_aOVT1gSfmHKBrorFvX4fRwN5nODXVA")
ADMIN_TOKEN = os.environ.get("SERVER_ADMIN_TOKEN", "CHANGE_ME_SECRET")

UL = "https://europe-west1-cp-multiplayer.cloudfunctions.net/GetPlayerRecords3"
US = "https://europe-west1-cp-multiplayer.cloudfunctions.net/SavePlayerRecordsPartially8"
ULG = "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key=" + AK

HDR = {
    "Accept": "*/*",
    "Accept-Encoding": "gzip",
    "Content-Type": "application/json",
    "User-Agent": "UnityPlayer/2022.3.62f2",
    "X-Unity-Version": "2022.3.62f2",
}

COM = 999999999
COC = 99999999


# ==================== دوال التشفير والتسلسل من bot_تطويرات.py ====================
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
    def __init__(self):
        self.p = []

    def byte(self, v):
        self.p.append(bytes([int(v or 0) & 0xFF]))

    def i32(self, v):
        self.p.append(struct.pack("<i", int(v or 0)))

    def f32(self, v):
        self.p.append(struct.pack("<f", float(v or 0.0)))

    def string(self, x):
        if x is None:
            self.p.append(struct.pack("<i", -1))
            return
        x = str(x)
        if x == "":
            self.p.append(struct.pack("<i", 0))
            return
        e = x.encode("utf-8")
        self.p.append(struct.pack("<ii", -(len(e)) - 1, len(x)) + e)

    def array(self, lst, fn):
        if lst is None:
            self.p.append(struct.pack("<i", -1))
            return
        self.p.append(struct.pack("<i", len(lst)))
        for it in lst:
            fn(it)

    def equip(self, d):
        if not d:
            self.byte(0)
            return
        self.byte(13)
        for k in [
            "hair", "face", "beard", "cap", "mask", "top",
            "gloves", "bag", "pants", "shoes", "glasses", "SelectedEquipments",
        ]:
            self.array(d.get(k, []), self.i32)
        self.i32(d.get("Gender", 0))

    def plates(self, d):
        if not d:
            self.byte(0)
            return
        self.byte(1)
        pl = d.get("allPlates", [])
        self.p.append(struct.pack("<i", len(pl)))
        for p in pl:
            self.byte(4)
            self.i32(p.get("plateId", 0))
            self.i32(p.get("frontCarId", 0))
            self.i32(p.get("rearCarId", 0))
            vs = p.get("vinyls", [])
            self.p.append(struct.pack("<i", len(vs)))
            for v in vs:
                self.byte(4)
                vecs = v.get("vectors", [])
                self.p.append(struct.pack("<i", len(vecs)))
                for vv in vecs:
                    self.p.append(struct.pack("<fff", vv.get("x", 0), vv.get("y", 0), vv.get("z", 0)))
                self.array(v.get("v", []), self.string)
                self.array(v.get("floats", []), self.f32)
                self.string(v.get("text", ""))

    def carstat(self, d):
        if not d:
            self.byte(0)
            return
        self.byte(2)
        self.array(d.get("carGeneratedIDs", []), self.string)
        self.array(d.get("carStatus", []), self.i32)

    def build(self):
        return b"".join(self.p)


class R:
    def __init__(self, d):
        self.b = d
        self.p = 0

    def ok(self, n):
        return self.p + n <= len(self.b)

    def byte(self):
        if not self.ok(1):
            return 0
        v = self.b[self.p]
        self.p += 1
        return v

    def i32(self):
        if not self.ok(4):
            self.p = len(self.b)
            return 0
        v = struct.unpack_from("<i", self.b, self.p)[0]
        self.p += 4
        return v

    def f32(self):
        if not self.ok(4):
            self.p = len(self.b)
            return 0.0
        v = struct.unpack_from("<f", self.b, self.p)[0]
        self.p += 4
        return v

    def string(self):
        m = self.i32()
        if m in (0, -1):
            return ""
        ln = (-m) - 1 if m < -1 else m
        if m < -1:
            self.i32()
        ln = max(0, min(ln, 1000000))
        if not self.ok(ln):
            return ""
        val = self.b[self.p:self.p + ln].decode("utf-8", "replace").replace("\x00", "").strip()
        self.p += ln
        return val

    def array(self, fn):
        n = self.i32()
        if n <= 0 or n > 1000000:
            return []
        out = []
        for _ in range(n):
            if self.p >= len(self.b):
                break
            v = fn()
            if v is not None:
                out.append(v)
        return out

    def map(self):
        n = self.i32()
        if n <= 0 or n > 1000000:
            return {}
        out = {}
        for _ in range(n):
            if self.p >= len(self.b):
                break
            out[self.i32()] = self.i32()
        return out

    def equip(self):
        if self.byte() == 0:
            return None
        return {
            "hair": self.array(self.i32), "face": self.array(self.i32), "beard": self.array(self.i32),
            "cap": self.array(self.i32), "mask": self.array(self.i32), "top": self.array(self.i32),
            "gloves": self.array(self.i32), "bag": self.array(self.i32), "pants": self.array(self.i32),
            "shoes": self.array(self.i32), "glasses": self.array(self.i32),
            "SelectedEquipments": self.array(self.i32), "Gender": self.i32(),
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
    picked = []
    for fid, key in FLDS:
        v = rec.get(key)
        if v is None:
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


# ==================== منطق تنفيذ الأوامر ====================
async def post_json(url, body, hdr=None, tmo=30):
    hdr = hdr or {"Content-Type": "application/json"}
    timeout = aiohttp.ClientTimeout(total=tmo)
    async with aiohttp.ClientSession(timeout=timeout) as ses:
        async with ses.post(url, json=body, headers=hdr) as resp:
            txt = await resp.text()
            try:
                return json.loads(txt)
            except Exception:
                return {"raw": txt}


def is_ok(v):
    if v in (1, True):
        return True
    if isinstance(v, str):
        x = v.strip()
        if x == "1":
            return True
        try:
            return is_ok(json.loads(x))
        except Exception:
            return False
    if isinstance(v, dict):
        for k in ("result", "ok", "success"):
            if k in v:
                return is_ok(v[k])
    return False


async def login_and_pull(email: str, password: str):
    lr = await post_json(ULG, {"email": email.strip(), "password": password, "returnSecureToken": True})
    if not lr or "idToken" not in lr:
        raise RuntimeError("فشل تسجيل الدخول إلى الحساب.")
    token = lr["idToken"]
    fuid = lr.get("localId", "")
    r = await post_json(UL, {"data": None}, {**HDR, "Authorization": "Bearer " + token})
    if not r or not r.get("result"):
        raise RuntimeError("تعذر سحب بيانات اللاعب.")
    res_val = r["result"]
    if isinstance(res_val, dict):
        for k in ("data", "value", "result", "records"):
            if k in res_val:
                res_val = res_val[k]
                break
    dec = un(res_val, fuid, password, email.strip())
    if not dec.get("ok") or not dec.get("data"):
        raise RuntimeError("تعذر فك تشفير بيانات اللاعب.")
    return token, fuid, dec["data"]


async def push_record(token: str, fuid: str, new_data: dict, base_data: dict, force: Optional[set] = None):
    fr = bf(new_data, fuid, base_data, force)
    r = await post_json(US, {"data": {"data": fr, "deviceId": fuid[:8]}}, {**HDR, "Authorization": "Bearer " + token})
    if not r or not is_ok(r):
        raise RuntimeError("فشل حفظ التعديلات على السيرفر.")


app = FastAPI(title="HACKER_HROF CPM Server")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class CommandRequest(BaseModel):
    command: str
    email: str
    password: str
    carIds: Optional[List[int]] = None
    amount: Optional[int] = None
    feature: Optional[str] = None
    name: Optional[str] = None
    localId: Optional[str] = None
    level: Optional[int] = None
    status: Optional[str] = None
    extra: Optional[Any] = None


@app.get("/", response_class=HTMLResponse)
async def root_html():
    html_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html")
    if os.path.exists(html_path):
        with open(html_path, "r", encoding="utf-8") as f:
            return f.read()
    return "<h3>Server is running</h3>"


@app.post("/api/command")
async def api_command(req: CommandRequest):
    try:
        token, fuid, data = await login_and_pull(req.email, req.password)
        updated = deepcopy(data)
        cmd = req.command

        if cmd == "set_money":
            amt = min(int(req.amount or 0), COM)
            updated["money"] = amt
            await push_record(token, fuid, updated, data, {"money"})
            return {"ok": True, "message": f"تم تحديث المال إلى {amt:,}"}

        if cmd == "set_coin":
            amt = min(int(req.amount or 0), COC)
            updated["coin"] = amt
            await push_record(token, fuid, updated, data, {"coin"})
            return {"ok": True, "message": f"تم تحديث الكوينز إلى {amt:,}"}

        if cmd == "set_name":
            if not req.name:
                return {"ok": False, "error": "الاسم فارغ"}
            updated["Name"] = req.name.strip()
            await push_record(token, fuid, updated, data, {"Name"})
            return {"ok": True, "message": f"تم تغيير الاسم إلى {updated['Name']}"}

        if cmd == "set_id":
            if not req.localId:
                return {"ok": False, "error": "المعرّف فارغ"}
            updated["localID"] = req.localId.strip().upper()
            await push_record(token, fuid, updated, data, {"localID"})
            return {"ok": True, "message": f"تم تغيير ID إلى {updated['localID']}"}

        if cmd == "unlock_feature":
            fl = list(updated.get("floats") or [])
            feat = (req.feature or "").lower()
            feat_map = {
                "w16": [(32, 1.0)],
                "smoke": [(33, 1.0)],
                "fuel": [(3, 1.0)],
                "dmg": [(34, 1.0)],
                "horns": [(27, 1.0), (28, 1.0), (29, 1.0), (30, 1.0), (31, 1.0)],
            }
            if feat == "anims":
                updated["animations"] = list(range(1, 51))
                await push_record(token, fuid, updated, data, {"animations"})
                return {"ok": True, "message": "تم تفعيل Animations"}
            pairs = feat_map.get(feat)
            if not pairs:
                return {"ok": False, "error": "ميزة غير معروفة"}
            top = max(idx for idx, _ in pairs)
            while len(fl) <= top:
                fl.append(0.0)
            for idx, val in pairs:
                fl[idx] = float(val)
            updated["floats"] = fl
            await push_record(token, fuid, updated, data, {"floats"})
            return {"ok": True, "message": f"تم تفعيل {feat}"}

        if cmd == "set_level":
            lvl = int(req.level or 0)
            if lvl < 1 or lvl > 50:
                return {"ok": False, "error": "رقم المستوى يجب أن يكون بين 1 و 50"}
            lvls = list(updated.get("LevelsDoneTime") or [])
            while len(lvls) < 50:
                lvls.append(999999.0)
            lvls[lvl - 1] = 1.0 if req.status == "done" else 999999.0
            updated["LevelsDoneTime"] = lvls
            await push_record(token, fuid, updated, data, {"LevelsDoneTime"})
            return {"ok": True, "message": f"تم تعديل المستوى {lvl}"}

        if cmd == "set_rank":
            rating = {
                "time": 999999999999, "cars": 999999, "car_fix": 999999,
                "drift_max": 9999999, "race_win": 999999, "levels": 99999, "gifts": 99999,
            }
            for url in (
                "https://us-central1-cp-multiplayer.cloudfunctions.net/SetUserRating6",
                "https://europe-west1-cp-multiplayer.cloudfunctions.net/SetUserRating6",
            ):
                r = await post_json(url, {"data": json.dumps({"RatingData": rating})}, {**HDR, "Authorization": "Bearer " + token})
                if r and is_ok(r):
                    return {"ok": True, "message": "تم تفعيل King Rank"}
            return {"ok": False, "error": "فشل رفع الرتبة"}

        if cmd in ("unlock_ids", "unlock_all"):
            cs = updated.get("carIDnStatus") or {"carGeneratedIDs": [], "carStatus": []}
            gen_ids = list(cs.get("carGeneratedIDs") or [])
            statuses = list(cs.get("carStatus") or [])
            target_ids = req.carIds or [] if cmd == "unlock_ids" else list(range(len(gen_ids)))
            results = []
            unlocked_cnt = 0
            skipped_cnt = 0
            failed_cnt = 0
            for cid in target_ids:
                if 0 <= cid < len(gen_ids) and gen_ids[cid]:
                    while len(statuses) <= cid:
                        statuses.append(0)
                    statuses[cid] = 1
                    unlocked_cnt += 1
                    results.append({"carId": cid, "message": "Unlocked"})
                else:
                    skipped_cnt += 1
                    results.append({"carId": cid, "message": "No generated ID"})
            updated["carIDnStatus"] = {"carGeneratedIDs": gen_ids, "carStatus": statuses}
            await push_record(token, fuid, updated, data, {"carIDnStatus"})
            return {
                "ok": True,
                "unlocked": unlocked_cnt,
                "skipped": skipped_cnt,
                "failed": failed_cnt,
                "results": results,
            }

        return {"ok": False, "error": f"أمر غير مدعوم: {cmd}"}

    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.post("/api/shutdown")
async def api_shutdown(x_admin_token: Optional[str] = Header(default=None)):
    if x_admin_token != ADMIN_TOKEN:
        raise HTTPException(status_code=403, detail="غير مصرح")
    asyncio.get_event_loop().call_later(0.2, lambda: os.kill(os.getpid(), signal.SIGTERM))
    return {"ok": True, "message": "جاري إيقاف الخادم..."}
