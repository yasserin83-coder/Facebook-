import asyncio
import base64
import hashlib
import json
import os
import re
import secrets
import signal
import time
from typing import Any, Dict, List, Optional, Tuple

import aiohttp
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

AK = os.environ.get("CPM_API_KEY", "AIzaSyAe_aOVT1gSfmHKBrorFvX4fRwN5nODXVA")
ADMIN_TOKEN = os.environ.get("SERVER_ADMIN_TOKEN", "CHANGE_ME_SECRET")

ULG_LOGIN = "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key=" + AK
ULG_SIGNUP = "https://identitytoolkit.googleapis.com/v1/accounts:signUp?key=" + AK
ULG_UPDATE = "https://identitytoolkit.googleapis.com/v1/accounts:update?key=" + AK

URL_DATA = "https://cpm-2-default-rtdb.firebaseio.com"
URL_GET = "https://cpm-2-default-rtdb.firebaseio.com/.json?auth="
URL_SET = "https://cpm-2-default-rtdb.firebaseio.com/{}.json?auth="

KEY_B64 = b"cHBhY2FyMTAw"
C1 = b"9718229747892149"
C2 = b"11157980"

ALL_CAR_IDS = [
    1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20,
    21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40,
    41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60,
    61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80,
    81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 100,
    101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 120,
    121, 122, 123, 124, 125, 126, 127, 128, 129, 130, 131, 132, 133, 134, 135, 136, 137, 138, 139, 140,
    141, 142, 143, 144, 145, 146, 147, 148, 149, 150, 151, 152, 153, 154, 155, 156, 157, 158, 159, 160,
    161, 162, 163, 164, 165, 166, 167, 168, 169, 170, 171, 172, 173, 174, 175, 176, 177, 178, 179, 180,
    181, 182, 183, 184, 185, 186, 187, 188, 189, 190, 191, 192, 193, 194, 195, 196, 197, 198, 199, 200,
    201, 202, 203, 204, 205, 206, 207, 208, 209, 210, 211, 212, 213, 214, 215, 216, 217, 218, 219, 220,
    221, 222, 223, 224, 225, 226, 227, 228, 229, 230, 231, 232, 233, 234, 235, 236, 237, 238, 239, 240,
    241, 242, 243, 244, 245, 246, 247, 248, 249, 250, 251, 252, 253, 254, 255, 256, 257, 258, 259, 260,
]

FEATURE_MAP = {
    "w16": "w16_engine",
    "smoke": "smoke",
    "fuel": "max_fuel",
    "dmg": "no_damage",
    "horns": "horns",
    "anims": "animations",
}


class Encryptor:
    def __init__(self, key: bytes, iv: bytes):
        self.key = key
        self.iv = iv

    def encrypt(self, data: bytes) -> bytes:
        cipher = AES.new(self.key, AES.MODE_CBC, self.iv)
        return cipher.encrypt(pad(data, AES.block_size))

    def decrypt(self, data: bytes) -> bytes:
        cipher = AES.new(self.key, AES.MODE_CBC, self.iv)
        return unpad(cipher.decrypt(data), AES.block_size)


def create_key(s: str) -> bytes:
    if not s:
        s = "default_key"
    return hashlib.sha256(s.encode()).digest()


def create_iv(s: str) -> bytes:
    if not s:
        s = "default_iv"
    return hashlib.sha256(s.encode()).digest()[:16]


def encode(data_str: str, uid: str) -> str:
    k = create_key(uid)
    iv = create_iv(uid)
    enc = Encryptor(k, iv)
    encrypted = enc.encrypt(data_str.encode("utf-8"))
    return base64.b64encode(encrypted).decode("utf-8")


def decode(enc_str: str, uid: str) -> Any:
    k = create_key(uid)
    iv = create_iv(uid)
    enc = Encryptor(k, iv)
    encrypted = base64.b64decode(enc_str.encode("utf-8"))
    decrypted = enc.decrypt(encrypted).decode("utf-8")
    return json.loads(decrypted)


def get_base_headers() -> Dict[str, str]:
    d_str = base64.b64decode(KEY_B64).decode() + "_" + C1.decode() + "_" + C2.decode()
    return {
        "Accept-Encoding": "gzip, deflate, br",
        "User-Agent": "okhttp/4.9.3",
        "Content-Type": "application/json",
        "x-app-version": d_str,
    }


def _extract_error_msg(resp_json: Any, fallback: str) -> str:
    if isinstance(resp_json, dict):
        err = resp_json.get("error")
        if isinstance(err, dict) and err.get("message"):
            return str(err["message"])
        if isinstance(err, str) and err:
            return err
    return fallback


async def post_json(url: str, payload: Dict[str, Any]) -> Any:
    headers = get_base_headers()
    timeout = aiohttp.ClientTimeout(total=20)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(url, json=payload, headers=headers) as resp:
            txt = await resp.text()
            try:
                return json.loads(txt)
            except Exception:
                return {"raw": txt, "status": resp.status}


async def get_db_json(token: str, fuid: str) -> Any:
    headers = get_base_headers()
    url = f"{URL_DATA}/{fuid}.json?auth={token}"
    timeout = aiohttp.ClientTimeout(total=20)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.get(url, headers=headers) as resp:
            txt = await resp.text()
            try:
                return json.loads(txt)
            except Exception:
                return txt


async def patch_db_json(token: str, fuid: str, payload: Any) -> Tuple[bool, str]:
    headers = get_base_headers()
    url = f"{URL_DATA}/{fuid}.json?auth={token}"
    timeout = aiohttp.ClientTimeout(total=20)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.patch(url, json=payload, headers=headers) as resp:
            txt = await resp.text()
            return (resp.status == 200, txt)


async def login_and_pull(email: str, password: str) -> Tuple[str, str, Any]:
    lr = await post_json(
        ULG_LOGIN,
        {"email": email.strip(), "password": password, "returnSecureToken": True},
    )
    if not isinstance(lr, dict) or "idToken" not in lr or "localId" not in lr:
        raise ValueError(_extract_error_msg(lr, "فشل تسجيل الدخول"))

    token = lr["idToken"]
    fuid = lr["localId"]
    raw_db = await get_db_json(token, fuid)
    if raw_db is None or raw_db == "null":
        raise ValueError("لا توجد بيانات محفوظة لهذا الحساب في قاعدة البيانات")

    data = raw_db
    if isinstance(raw_db, str):
        try:
            data = decode(raw_db, fuid)
        except Exception:
            data = json.loads(raw_db)

    return token, fuid, data


async def push_data(token: str, fuid: str, data: Any) -> Tuple[bool, str]:
    enc_payload = encode(json.dumps(data, separators=(",", ":")), fuid)
    return await patch_db_json(token, fuid, enc_payload)


def _ensure_data_dict(data: Any) -> Dict[str, Any]:
    return data if isinstance(data, dict) else {}


def _extract_cars_container(data: Dict[str, Any]) -> Dict[str, Any]:
    cars = data.get("cars")
    if isinstance(cars, dict):
        return cars
    if isinstance(cars, list):
        return {str(i): v for i, v in enumerate(cars) if v is not None}
    return {}


def _set_car_unlocked(cars: Dict[str, Any], cid: int) -> None:
    key = str(cid)
    existing = cars.get(key)
    if isinstance(existing, dict):
        existing["unlocked"] = True
        cars[key] = existing
    else:
        cars[key] = {"unlocked": True}


def _is_car_unlocked(cars: Dict[str, Any], cid: int) -> bool:
    key = str(cid)
    existing = cars.get(key)
    if isinstance(existing, dict):
        return bool(existing.get("unlocked"))
    if isinstance(existing, bool):
        return existing
    return False


async def handle_unlock_ids(email: str, password: str, car_ids: List[int]) -> Dict[str, Any]:
    token, fuid, data = await login_and_pull(email, password)
    d = _ensure_data_dict(data)
    cars = _extract_cars_container(d)

    results = []
    unlocked_count = 0
    skipped_count = 0
    failed_count = 0

    for cid in car_ids:
        if _is_car_unlocked(cars, cid):
            skipped_count += 1
            results.append({"carId": cid, "status": "skipped", "message": "مفتوحة مسبقاً"})
            continue

        _set_car_unlocked(cars, cid)
        d["cars"] = cars
        ok, err_txt = await push_data(token, fuid, d)
        if ok:
            unlocked_count += 1
            results.append({"carId": cid, "status": "unlocked", "message": "تم الفتح"})
        else:
            failed_count += 1
            results.append({"carId": cid, "status": "failed", "message": err_txt[:80] or "فشل"})

    return {
        "ok": True,
        "unlocked": unlocked_count,
        "skipped": skipped_count,
        "failed": failed_count,
        "results": results,
    }


async def handle_unlock_all(email: str, password: str) -> Dict[str, Any]:
    token, fuid, data = await login_and_pull(email, password)
    d = _ensure_data_dict(data)
    cars = _extract_cars_container(d)

    results = []
    unlocked_count = 0
    skipped_count = 0
    failed_count = 0

    for cid in ALL_CAR_IDS:
        if _is_car_unlocked(cars, cid):
            skipped_count += 1
            results.append({"carId": cid, "status": "skipped", "message": "مفتوحة مسبقاً"})
            continue

        _set_car_unlocked(cars, cid)
        d["cars"] = cars
        ok, err_txt = await push_data(token, fuid, d)
        if ok:
            unlocked_count += 1
            results.append({"carId": cid, "status": "unlocked", "message": "تم الفتح"})
        else:
            failed_count += 1
            results.append({"carId": cid, "status": "failed", "message": err_txt[:80] or "فشل"})

    return {
        "ok": True,
        "unlocked": unlocked_count,
        "skipped": skipped_count,
        "failed": failed_count,
        "results": results,
    }


async def handle_set_money(email: str, password: str, amount: int) -> Dict[str, Any]:
    token, fuid, data = await login_and_pull(email, password)
    d = _ensure_data_dict(data)
    d["money"] = int(amount)
    ok, err_txt = await push_data(token, fuid, d)
    if not ok:
        raise ValueError(err_txt or "فشل حفظ قيمة المال")
    return {"ok": True, "message": f"تم حفظ المال: {amount}"}


async def handle_set_coin(email: str, password: str, amount: int) -> Dict[str, Any]:
    token, fuid, data = await login_and_pull(email, password)
    d = _ensure_data_dict(data)
    d["coin"] = int(amount)
    ok, err_txt = await push_data(token, fuid, d)
    if not ok:
        raise ValueError(err_txt or "فشل حفظ قيمة الكوينز")
    return {"ok": True, "message": f"تم حفظ الكوينز: {amount}"}


async def handle_unlock_feature(email: str, password: str, feature_key: str) -> Dict[str, Any]:
    mapped = FEATURE_MAP.get(feature_key)
    if not mapped:
        raise ValueError("ميزة غير معروفة")
    token, fuid, data = await login_and_pull(email, password)
    d = _ensure_data_dict(data)
    feats = d.get("features")
    if not isinstance(feats, dict):
        feats = {}
    feats[mapped] = True
    d["features"] = feats
    d[mapped] = True
    ok, err_txt = await push_data(token, fuid, d)
    if not ok:
        raise ValueError(err_txt or "فشل تفعيل الميزة")
    return {"ok": True, "message": f"تم تفعيل الميزة: {feature_key}"}


async def handle_set_name(email: str, password: str, name: str) -> Dict[str, Any]:
    token, fuid, data = await login_and_pull(email, password)
    d = _ensure_data_dict(data)
    d["name"] = name
    ok, err_txt = await push_data(token, fuid, d)
    if not ok:
        raise ValueError(err_txt or "فشل تغيير الاسم")
    return {"ok": True, "message": f"تم تغيير الاسم إلى: {name}"}


async def handle_set_id(email: str, password: str, local_id: str) -> Dict[str, Any]:
    token, fuid, data = await login_and_pull(email, password)
    d = _ensure_data_dict(data)
    d["localId"] = local_id
    d["id"] = local_id
    ok, err_txt = await push_data(token, fuid, d)
    if not ok:
        raise ValueError(err_txt or "فشل تغيير المعرّف")
    return {"ok": True, "message": f"تم تغيير المعرّف إلى: {local_id}"}


async def handle_set_level(email: str, password: str, level: int, status: str) -> Dict[str, Any]:
    if level < 1 or level > 50:
        raise ValueError("رقم المستوى يجب أن يكون بين 1 و 50")
    token, fuid, data = await login_and_pull(email, password)
    d = _ensure_data_dict(data)
    levels = d.get("levels")
    if not isinstance(levels, dict):
        levels = {}
    is_done = status == "done"
    levels[str(level)] = {"completed": is_done, "done": is_done}
    d["levels"] = levels
    ok, err_txt = await push_data(token, fuid, d)
    if not ok:
        raise ValueError(err_txt or "فشل تحديث المستوى")
    state_label = "إنهاء" if is_done else "تصفير"
    return {"ok": True, "message": f"تم {state_label} المستوى {level}"}


async def handle_login(email: str, password: str) -> Dict[str, Any]:
    _, fuid, _ = await login_and_pull(email, password)
    short_id = fuid[:8] if isinstance(fuid, str) and fuid else "OK"
    return {"ok": True, "message": f"تم تسجيل الدخول ({short_id})"}


async def handle_register_account(email: str, password: str) -> Dict[str, Any]:
    clean_email = email.strip()
    if not clean_email or "@" not in clean_email or "." not in clean_email:
        raise ValueError("أدخل بريد إلكتروني صحيح")
    if not password or len(password) < 6:
        raise ValueError("كلمة السر يجب أن تكون 6 أحرف على الأقل")

    sr = await post_json(
        ULG_SIGNUP,
        {"email": clean_email, "password": password, "returnSecureToken": True},
    )
    if not isinstance(sr, dict) or "idToken" not in sr:
        raise ValueError(_extract_error_msg(sr, "فشل إنشاء الحساب"))
    return {"ok": True, "message": "تم إنشاء الحساب بنجاح"}


async def handle_change_password(email: str, password: str, new_password: str) -> Dict[str, Any]:
    clean_new_pw = (new_password or "").strip()
    if len(clean_new_pw) < 6:
        raise ValueError("كلمة السر الجديدة يجب أن تكون 6 أحرف على الأقل")

    lr = await post_json(
        ULG_LOGIN,
        {"email": email.strip(), "password": password, "returnSecureToken": True},
    )
    id_token = lr.get("idToken") if isinstance(lr, dict) else None
    if not id_token:
        raise ValueError(_extract_error_msg(lr, "فشل التحقق من الحساب"))

    ur = await post_json(
        ULG_UPDATE,
        {"idToken": id_token, "password": clean_new_pw, "returnSecureToken": True},
    )
    if not isinstance(ur, dict) or "idToken" not in ur:
        raise ValueError(_extract_error_msg(ur, "فشل تغيير كلمة السر"))

    return {"ok": True, "message": "تم تغيير كلمة السر بنجاح"}


async def handle_change_email(email: str, password: str, new_email: str) -> Dict[str, Any]:
    clean_new_em = (new_email or "").strip()
    if not clean_new_em or "@" not in clean_new_em or "." not in clean_new_em:
        raise ValueError("أدخل بريد إلكتروني جديد صحيح")

    lr = await post_json(
        ULG_LOGIN,
        {"email": email.strip(), "password": password, "returnSecureToken": True},
    )
    id_token = lr.get("idToken") if isinstance(lr, dict) else None
    if not id_token:
        raise ValueError(_extract_error_msg(lr, "فشل التحقق من الحساب"))

    ur = await post_json(
        ULG_UPDATE,
        {"idToken": id_token, "email": clean_new_em, "returnSecureToken": True},
    )
    if not isinstance(ur, dict) or "email" not in ur:
        raise ValueError(_extract_error_msg(ur, "فشل تغيير البريد الإلكتروني"))

    updated_mail = ur.get("email") or clean_new_em
    return {"ok": True, "message": f"تم تغيير البريد إلى {updated_mail}"}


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
    newEmail: Optional[str] = None
    newPassword: Optional[str] = None


class ShutdownRequest(BaseModel):
    token: str


app = FastAPI(title="YASSER CPM API")
START_TIME = time.time()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", response_class=HTMLResponse)
async def index_page() -> HTMLResponse:
    base_dir = os.path.dirname(os.path.abspath(__file__))
    html_path = os.path.join(base_dir, "index.html")
    if os.path.exists(html_path):
        with open(html_path, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    return HTMLResponse(content="<h3>YASSER CPM API is running</h3>")


@app.get("/api/health")
async def health() -> Dict[str, Any]:
    return {"ok": True, "uptime": int(time.time() - START_TIME)}


@app.post("/api/command")
async def api_command(req: CommandRequest, request: Request) -> JSONResponse:
    try:
        raw_body: Dict[str, Any] = {}
        try:
            parsed = await request.json()
            if isinstance(parsed, dict):
                raw_body = parsed
        except Exception:
            raw_body = {}

        cmd = (req.command or "").strip()

        if cmd == "login":
            res = await handle_login(req.email, req.password)
            return JSONResponse(content=res)

        if cmd == "register_account":
            res = await handle_register_account(req.email, req.password)
            return JSONResponse(content=res)

        if cmd == "change_password":
            new_pw = req.newPassword or str(raw_body.get("newPassword") or raw_body.get("new_password") or "")
            res = await handle_change_password(req.email, req.password, new_pw)
            return JSONResponse(content=res)

        if cmd == "change_email":
            new_em = req.newEmail or str(raw_body.get("newEmail") or raw_body.get("new_email") or "")
            res = await handle_change_email(req.email, req.password, new_em)
            return JSONResponse(content=res)

        if cmd == "unlock_ids":
            ids = [int(x) for x in (req.carIds or []) if int(x) > 0]
            if not ids:
                return JSONResponse(status_code=400, content={"ok": False, "error": "قائمة Car IDs فارغة"})
            res = await handle_unlock_ids(req.email, req.password, ids)
            return JSONResponse(content=res)

        if cmd == "unlock_all":
            res = await handle_unlock_all(req.email, req.password)
            return JSONResponse(content=res)

        if cmd == "set_money":
            if req.amount is None:
                return JSONResponse(status_code=400, content={"ok": False, "error": "قيمة المال مطلوبة"})
            res = await handle_set_money(req.email, req.password, req.amount)
            return JSONResponse(content=res)

        if cmd == "set_coin":
            if req.amount is None:
                return JSONResponse(status_code=400, content={"ok": False, "error": "قيمة الكوينز مطلوبة"})
            res = await handle_set_coin(req.email, req.password, req.amount)
            return JSONResponse(content=res)

        if cmd == "unlock_feature":
            feat = (req.feature or "").strip().lower()
            res = await handle_unlock_feature(req.email, req.password, feat)
            return JSONResponse(content=res)

        if cmd == "set_name":
            new_name = (req.name or "").strip()
            if not new_name:
                return JSONResponse(status_code=400, content={"ok": False, "error": "الاسم مطلوب"})
            res = await handle_set_name(req.email, req.password, new_name)
            return JSONResponse(content=res)

        if cmd == "set_id":
            new_id = (req.localId or "").strip()
            if not new_id:
                return JSONResponse(status_code=400, content={"ok": False, "error": "المعرّف مطلوب"})
            res = await handle_set_id(req.email, req.password, new_id)
            return JSONResponse(content=res)

        if cmd == "set_level":
            if req.level is None:
                return JSONResponse(status_code=400, content={"ok": False, "error": "رقم المستوى مطلوب"})
            st = (req.status or "done").strip().lower()
            if st not in ("done", "reset"):
                return JSONResponse(status_code=400, content={"ok": False, "error": "حالة المستوى غير صالحة"})
            res = await handle_set_level(req.email, req.password, req.level, st)
            return JSONResponse(content=res)

        return JSONResponse(status_code=400, content={"ok": False, "error": "أمر غير مدعوم"})

    except ValueError as ve:
        return JSONResponse(status_code=400, content={"ok": False, "error": str(ve)})
    except Exception as exc:
        return JSONResponse(status_code=500, content={"ok": False, "error": str(exc) or "خطأ داخلي"})


@app.post("/api/shutdown")
async def shutdown(req: ShutdownRequest) -> Dict[str, Any]:
    if not secrets.compare_digest(req.token, ADMIN_TOKEN):
        raise HTTPException(status_code=401, detail="Invalid token")

    async def _stop_soon() -> None:
        await asyncio.sleep(0.4)
        os.kill(os.getpid(), signal.SIGTERM)

    asyncio.create_task(_stop_soon())
    return {"ok": True, "message": "Shutting down"}


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", "15322"))
    uvicorn.run("server:app", host="0.0.0.0", port=port, reload=False)
