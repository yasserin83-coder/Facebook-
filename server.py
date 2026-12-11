import asyncio
import base64
import hashlib
import json
import os
import secrets
import signal
import time
from typing import Any, Dict, Optional, Tuple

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

KEY_B64 = b"cHBhY2FyMTAw"
C1 = b"9718229747892149"
C2 = b"11157980"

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


async def write_db_json(token: str, fuid: str, payload: Any) -> Tuple[bool, str]:
    headers = get_base_headers()
    url = f"{URL_DATA}/{fuid}.json?auth={token}"
    timeout = aiohttp.ClientTimeout(total=20)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.patch(url, json=payload, headers=headers) as resp:
            txt = await resp.text()
            if resp.status == 200:
                return (True, txt)
            if resp.status == 404:
                async with session.put(url, json=payload, headers=headers) as put_resp:
                    put_txt = await put_resp.text()
                    return (put_resp.status == 200, put_txt)
            return (False, txt)


def _format_account_summary(data: Any, fuid: str) -> Dict[str, Any]:
    d = data if isinstance(data, dict) else {}
    nick = d.get("name") or d.get("nick") or "-"
    money = d.get("money") if d.get("money") is not None else "-"
    acc_id = d.get("localId") or d.get("id") or fuid or "-"
    coin = d.get("coin")
    if coin is None:
        coin = d.get("coins") if d.get("coins") is not None else "-"
    return {
        "nick": str(nick),
        "money": money,
        "coin": coin,
        "id": str(acc_id),
    }


async def login_and_pull(
    email: str, password: str, allow_empty_db: bool = False
) -> Tuple[str, str, Dict[str, Any]]:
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
        if allow_empty_db:
            return token, fuid, {}
        raise ValueError("لا توجد بيانات محفوظة لهذا الحساب في قاعدة البيانات")

    data: Any = raw_db
    if isinstance(raw_db, str):
        try:
            data = decode(raw_db, fuid)
        except Exception:
            try:
                data = json.loads(raw_db)
            except Exception:
                data = {}

    return token, fuid, data if isinstance(data, dict) else {}


async def push_data(token: str, fuid: str, data: Dict[str, Any]) -> Tuple[bool, str]:
    enc_payload = encode(json.dumps(data, separators=(",", ":")), fuid)
    return await write_db_json(token, fuid, enc_payload)


async def handle_login(email: str, password: str) -> Dict[str, Any]:
    _, fuid, data = await login_and_pull(email, password, allow_empty_db=True)
    short_id = str(fuid)[:8] if fuid else "OK"
    return {
        "ok": True,
        "message": f"تم تسجيل الدخول ({short_id})",
        "account": _format_account_summary(data, fuid),
    }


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

    fuid = str(sr.get("localId") or "")
    return {
        "ok": True,
        "message": "تم إنشاء الحساب بنجاح",
        "account": _format_account_summary({}, fuid),
    }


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


async def handle_set_money(email: str, password: str, amount: int) -> Dict[str, Any]:
    token, fuid, d = await login_and_pull(email, password, allow_empty_db=True)
    d["money"] = int(amount)
    ok, err_txt = await push_data(token, fuid, d)
    if not ok:
        raise ValueError(err_txt or "فشل حفظ قيمة المال")
    return {
        "ok": True,
        "message": f"تم حفظ المال: {amount}",
        "account": _format_account_summary(d, fuid),
    }


async def handle_set_coin(email: str, password: str, amount: int) -> Dict[str, Any]:
    token, fuid, d = await login_and_pull(email, password, allow_empty_db=True)
    d["coin"] = int(amount)
    ok, err_txt = await push_data(token, fuid, d)
    if not ok:
        raise ValueError(err_txt or "فشل حفظ قيمة الكوينز")
    return {
        "ok": True,
        "message": f"تم حفظ الكوينز: {amount}",
        "account": _format_account_summary(d, fuid),
    }


async def handle_unlock_feature(email: str, password: str, feature_key: str) -> Dict[str, Any]:
    mapped = FEATURE_MAP.get(feature_key)
    if not mapped:
        raise ValueError("ميزة غير معروفة")
    token, fuid, d = await login_and_pull(email, password, allow_empty_db=True)
    feats = d.get("features")
    if not isinstance(feats, dict):
        feats = {}
    feats[mapped] = True
    d["features"] = feats
    d[mapped] = True
    ok, err_txt = await push_data(token, fuid, d)
    if not ok:
        raise ValueError(err_txt or "فشل تفعيل الميزة")
    return {
        "ok": True,
        "message": f"تم تفعيل الميزة: {feature_key}",
        "account": _format_account_summary(d, fuid),
    }


async def handle_set_name(email: str, password: str, name: str) -> Dict[str, Any]:
    token, fuid, d = await login_and_pull(email, password, allow_empty_db=True)
    d["name"] = name
    ok, err_txt = await push_data(token, fuid, d)
    if not ok:
        raise ValueError(err_txt or "فشل تغيير الاسم")
    return {
        "ok": True,
        "message": f"تم تغيير الاسم إلى: {name}",
        "account": _format_account_summary(d, fuid),
    }


async def handle_set_id(email: str, password: str, local_id: str) -> Dict[str, Any]:
    token, fuid, d = await login_and_pull(email, password, allow_empty_db=True)
    d["localId"] = local_id
    d["id"] = local_id
    ok, err_txt = await push_data(token, fuid, d)
    if not ok:
        raise ValueError(err_txt or "فشل تغيير المعرّف")
    return {
        "ok": True,
        "message": f"تم تغيير المعرّف إلى: {local_id}",
        "account": _format_account_summary(d, fuid),
    }


async def handle_set_level(email: str, password: str, level: int, status: str) -> Dict[str, Any]:
    if level < 1 or level > 50:
        raise ValueError("رقم المستوى يجب أن يكون بين 1 و 50")
    token, fuid, d = await login_and_pull(email, password, allow_empty_db=True)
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
    return {
        "ok": True,
        "message": f"تم {state_label} المستوى {level}",
        "account": _format_account_summary(d, fuid),
    }


class CommandRequest(BaseModel):
    command: str
    email: str
    password: str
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
            return JSONResponse(content=await handle_login(req.email, req.password))

        if cmd == "register_account":
            return JSONResponse(content=await handle_register_account(req.email, req.password))

        if cmd == "change_password":
            new_pw = req.newPassword or str(
                raw_body.get("newPassword") or raw_body.get("new_password") or ""
            )
            return JSONResponse(content=await handle_change_password(req.email, req.password, new_pw))

        if cmd == "change_email":
            new_em = req.newEmail or str(
                raw_body.get("newEmail") or raw_body.get("new_email") or ""
            )
            return JSONResponse(content=await handle_change_email(req.email, req.password, new_em))

        if cmd == "set_money":
            if req.amount is None:
                return JSONResponse(
                    status_code=400, content={"ok": False, "error": "قيمة المال مطلوبة"}
                )
            return JSONResponse(content=await handle_set_money(req.email, req.password, req.amount))

        if cmd == "set_coin":
            if req.amount is None:
                return JSONResponse(
                    status_code=400, content={"ok": False, "error": "قيمة الكوينز مطلوبة"}
                )
            return JSONResponse(content=await handle_set_coin(req.email, req.password, req.amount))

        if cmd == "unlock_feature":
            feat = (req.feature or "").strip().lower()
            return JSONResponse(content=await handle_unlock_feature(req.email, req.password, feat))

        if cmd == "set_name":
            new_name = (req.name or "").strip()
            if not new_name:
                return JSONResponse(
                    status_code=400, content={"ok": False, "error": "الاسم مطلوب"}
                )
            return JSONResponse(content=await handle_set_name(req.email, req.password, new_name))

        if cmd == "set_id":
            new_id = (req.localId or "").strip()
            if not new_id:
                return JSONResponse(
                    status_code=400, content={"ok": False, "error": "المعرّف مطلوب"}
                )
            return JSONResponse(content=await handle_set_id(req.email, req.password, new_id))

        if cmd == "set_level":
            if req.level is None:
                return JSONResponse(
                    status_code=400, content={"ok": False, "error": "رقم المستوى مطلوب"}
                )
            st = (req.status or "done").strip().lower()
            if st not in ("done", "reset"):
                return JSONResponse(
                    status_code=400, content={"ok": False, "error": "حالة المستوى غير صالحة"}
                )
            return JSONResponse(
                content=await handle_set_level(req.email, req.password, req.level, st)
            )

        return JSONResponse(status_code=400, content={"ok": False, "error": "أمر غير مدعوم"})

    except ValueError as ve:
        return JSONResponse(status_code=400, content={"ok": False, "error": str(ve)})
    except Exception as exc:
        return JSONResponse(
            status_code=500, content={"ok": False, "error": str(exc) or "خطأ داخلي"}
        )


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
