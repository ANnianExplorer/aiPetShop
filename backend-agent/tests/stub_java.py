"""本地 Java 后端桩：只为端到端验证，不参与生产。

模仿真实 `/api/v1` 的契约：`{code, data, message}`，`data` 里 Long 一律字符串
（对齐 `backend/.../config/JsonConfig.java` 的 `Long → String`）。

2026-12-21 起为管理后台列表/详情页补了内存 seed（用户、宠物、帖子、评论、日志、
话题、通知、违规词/记录、健康记录、仪表盘统计），写接口会真实改内存列表，
方便端到端验证“新增 → 列表刷新 → 编辑 → 删除”与详情页可达性；进程重启即复位。

    python -m uvicorn tests.stub_java:app --port 8097
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI()
# 浏览器端联调（vite dev server 在 5173）需要跨域；桩只在本机用，放开即可
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def ok(data: Any) -> dict[str, Any]:
    return {"code": 0, "data": data, "message": "ok"}


def fail(code: int, message: str) -> dict[str, Any]:
    return {"code": code, "data": None, "message": message}


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


async def _json(request: Request) -> dict[str, Any]:
    """容错读取 JSON body：空 body / 非对象一律当空字典，避免桩里 422。"""
    try:
        body = await request.json()
    except Exception:  # 桩只需要健壮
        return {}
    return body if isinstance(body, dict) else {}


def _find(items: list[dict[str, Any]], record_id: Any) -> dict[str, Any] | None:
    if record_id is None or record_id == "":
        return None
    key = str(record_id)
    for item in items:
        if str(item.get("id")) == key:
            return item
    return None


def _next_id(items: list[dict[str, Any]], floor: int) -> str:
    """只在本号段（floor+1 .. floor+999）内取最大号，避开 9001 管理员这类特殊 id。"""
    nums = [int(item["id"]) for item in items if str(item.get("id", "")).isdigit()]
    candidates = [n for n in nums if floor < n < floor + 1000]
    return str(max([floor, *candidates]) + 1)


def _page(
    records: list[dict[str, Any]], current: Any = 1, page_size: Any = 10
) -> dict[str, Any]:
    try:
        current = max(1, int(current))
    except (TypeError, ValueError):
        current = 1
    try:
        page_size = max(1, int(page_size))
    except (TypeError, ValueError):
        page_size = 10
    start = (current - 1) * page_size
    return {
        "records": records[start : start + page_size],
        "total": len(records),
        "current": current,
        "pageSize": page_size,
    }


def _flag(body: dict[str, Any], key: str) -> str:
    return str(body.get(key) or "").strip()


# ---------------------------------------------------------------------------
# 内存 seed
# ---------------------------------------------------------------------------

USERS: list[dict[str, Any]] = [
    {
        "id": "1001",
        "phone": "13800001001",
        "email": "lumina@example.com",
        "nickname": "Lumina 主人",
        "avatar": "",
        "bio": "一只英短的全职铲屎官",
        "location": "上海",
        "role": "user",
        "status": 1,
        "createTime": "2026-09-01 10:00:00",
    },
    {
        "id": "1002",
        "phone": "13800001002",
        "email": "doudou@example.com",
        "nickname": "豆豆妈",
        "avatar": "",
        "bio": "柯基豆豆的家长",
        "location": "杭州",
        "role": "user",
        "status": 1,
        "createTime": "2026-09-02 11:10:00",
    },
    {
        "id": "1003",
        "phone": "13800001003",
        "email": "aming@example.com",
        "nickname": "铲屎官阿明",
        "avatar": "",
        "bio": "新手养猫中",
        "location": "北京",
        "role": "user",
        "status": 0,
        "createTime": "2026-09-03 09:30:00",
    },
    {
        "id": "9001",
        "phone": "13900000000",
        "email": "admin@petlumina.test",
        "nickname": "管理员",
        "avatar": "",
        "bio": "PetLumina 管理后台",
        "location": "上海",
        "role": "admin",
        "status": 1,
        "createTime": "2026-08-01 08:00:00",
    },
]

PET = {
    "id": "5001",
    "userId": "1001",
    "name": "Lumina",
    "avatar": "",
    "type": "cat",
    "species": "cat",
    "breed": "英短",
    "age": "3岁",
    "birthday": "2023-04-01",
    "weight": 4.6,
    "healthScore": 92,
    "todaySteps": 4200,
    "feedingCount": 2,
    "feedingTotal": 3,
    "notes": "",
    "createTime": "2026-09-01 10:20:00",
}
PET2 = {
    "id": "5002",
    "userId": "1002",
    "name": "豆豆",
    "avatar": "",
    "type": "dog",
    "species": "dog",
    "breed": "柯基",
    "age": "2岁",
    "birthday": "2024-05-12",
    "weight": 11.2,
    "healthScore": 88,
    "todaySteps": 6800,
    "feedingCount": 1,
    "feedingTotal": 2,
    "notes": "活泼好动",
    "createTime": "2026-09-02 09:10:00",
}
PETS: list[dict[str, Any]] = [PET, PET2]

POSTS: list[dict[str, Any]] = [
    {
        "id": "6001",
        "authorId": "1001",
        "content": (
            "Lumina 今天完成了猫三联第二针，全程没有应激，回家还吃了一大碗主食罐。"
            "分享一下这次去宠物医院的经验：提前一小时禁食、带上熟悉的航空箱和它最爱的小毯子，"
            "排队的时候用零食分散注意力，整个过程比想象中顺利很多。给准备带猫打疫苗的家长们一点参考。"
        ),
        "imageList": [],
        "tagList": ["疫苗", "新手养猫"],
        "category": "经验分享",
        "likes": 12,
        "comments": 3,
        "createTime": "2026-09-02 09:30:00",
    },
    {
        "id": "6002",
        "authorId": "1002",
        "content": "豆豆今天第一次学会了自己把玩具叼回篮子，柯基的智商真的不容小觑！",
        "imageList": [],
        "tagList": ["狗狗", "柯基"],
        "category": "日常",
        "likes": 8,
        "comments": 1,
        "createTime": "2026-09-04 18:15:00",
    },
    {
        "id": "6003",
        "authorId": "1001",
        "content": (
            "猫咪换粮期记录下来：七天循序渐进，每天观察便便和食欲，"
            "第 4 天开始完全接受新粮，没有软便，成功！"
        ),
        "imageList": [],
        "tagList": ["换粮", "新手养猫"],
        "category": "经验分享",
        "likes": 5,
        "comments": 0,
        "createTime": "2026-09-06 20:05:00",
    },
]

LOGS: list[dict[str, Any]] = [
    {
        "id": "7001",
        "userId": "1001",
        "petId": "5001",
        "title": "疫苗记录",
        "type": "vaccine",
        "content": "猫三联，第二针",
        "imageList": [],
        "tagList": ["疫苗", "健康"],
        "likes": 5,
        "createTime": "2026-09-01 10:20:00",
    },
    {
        "id": "7002",
        "userId": "1002",
        "petId": "5002",
        "title": "豆豆的体检日",
        "type": "medical",
        "content": "年度体检：心率和体重都在正常范围，医生说继续保持。",
        "imageList": [],
        "tagList": ["体检"],
        "likes": 3,
        "createTime": "2026-09-08 15:40:00",
    },
]

COMMENTS: list[dict[str, Any]] = [
    {
        "id": "6201",
        "postId": "6001",
        "userId": "1002",
        "content": "太实用了，收藏了！",
        "likes": 2,
        "createTime": "2026-09-02 12:00:00",
    },
    {
        "id": "6202",
        "postId": "6001",
        "userId": "1003",
        "content": "航空箱那招我下次也试试",
        "likes": 1,
        "createTime": "2026-09-02 13:10:00",
    },
    {
        "id": "6203",
        "postId": "6001",
        "userId": "1002",
        "content": "Lumina 好勇敢！",
        "likes": 0,
        "createTime": "2026-09-03 08:20:00",
    },
    {
        "id": "6204",
        "postId": "6002",
        "userId": "1001",
        "content": "豆豆太聪明啦",
        "likes": 0,
        "createTime": "2026-09-04 19:00:00",
    },
]

TOPICS: list[dict[str, Any]] = [
    {
        "id": "8001",
        "title": "新手养猫",
        "description": "第一次养猫需要准备什么？来这里交流",
        "image": "",
        "category": "综合",
        "postCount": 42,
        "followerCount": 128,
        "createTime": "2026-09-01 08:00:00",
    },
    {
        "id": "8002",
        "title": "狗狗训练",
        "description": "随行、召回、定点如厕训练经验分享",
        "image": "",
        "category": "日常",
        "postCount": 18,
        "followerCount": 56,
        "createTime": "2026-09-03 08:00:00",
    },
    {
        "id": "8003",
        "title": "宠物营养",
        "description": "科学喂养与营养成分讨论",
        "image": "",
        "category": "健康",
        "postCount": 27,
        "followerCount": 73,
        "createTime": "2026-09-05 08:00:00",
    },
]

NOTIFICATIONS: list[dict[str, Any]] = [
    {
        "id": "3001",
        "userId": "0",
        "type": "system",
        "title": "欢迎使用 PetLumina 管理后台",
        "content": "这是一条已发布的系统通知，用于本地联调。",
        "status": 1,
        "isRead": 0,
        "createTime": "2026-09-01 09:00:00",
    },
    {
        "id": "3002",
        "userId": "0",
        "type": "update",
        "title": "v2.10 版本更新公告",
        "content": "Agent 会话工作台与长期记忆能力上线。",
        "status": 0,
        "isRead": 0,
        "createTime": "2026-09-02 09:00:00",
    },
]

VIOLATION_WORDS: list[dict[str, Any]] = [
    {
        "id": "4001",
        "word": "加微信",
        "category": "fraud",
        "level": "high",
        "hitCount": 3,
        "status": 1,
        "createTime": "2026-09-01 09:00:00",
    },
    {
        "id": "4002",
        "word": "免费领养",
        "category": "spam",
        "level": "medium",
        "hitCount": 1,
        "status": 1,
        "createTime": "2026-09-02 09:00:00",
    },
    {
        "id": "4003",
        "word": "代开发票",
        "category": "other",
        "level": "low",
        "hitCount": 0,
        "status": 0,
        "createTime": "2026-09-03 09:00:00",
    },
]

VIOLATION_RECORDS: list[dict[str, Any]] = [
    {
        "id": "4101",
        "targetType": "post",
        "targetId": "6002",
        "contentSnapshot": "加微信送猫粮，免费领养纯种猫",
        "authorId": "1003",
        "word": "加微信",
        "reason": "疑似引流广告",
        "status": 0,
        "createTime": "2026-09-05 10:00:00",
    },
    {
        "id": "4102",
        "targetType": "comment",
        "targetId": "6204",
        "contentSnapshot": "代开发票，请联系我",
        "authorId": "1002",
        "word": "代开发票",
        "reason": "违规广告",
        "status": 1,
        "createTime": "2026-09-04 10:00:00",
    },
    {
        "id": "4103",
        "targetType": "post",
        "targetId": "6002",
        "contentSnapshot": "免费领养纯种柯基",
        "authorId": "1002",
        "word": "免费领养",
        "reason": "疑似垃圾广告",
        "status": 0,
        "createTime": "2026-09-06 11:30:00",
    },
]

# date 倒序存放：管理端“最近健康记录”直接取前几条，HealthDetail 会再 reverse 画趋势图
HEALTH_RECORDS: list[dict[str, Any]] = [
    {
        "id": "8005",
        "petId": "5001",
        "petName": "Lumina",
        "date": "2026-09-05",
        "heartRate": 89,
        "sleepHours": 9.2,
        "steps": 4800,
        "calories": 265,
        "weight": 4.6,
        "mood": "平静",
        "createTime": "2026-09-05 21:00:00",
    },
    {
        "id": "8004",
        "petId": "5001",
        "petName": "Lumina",
        "date": "2026-09-04",
        "heartRate": 87,
        "sleepHours": 8.0,
        "steps": 3900,
        "calories": 250,
        "weight": 4.6,
        "mood": "疲惫",
        "createTime": "2026-09-04 21:00:00",
    },
    {
        "id": "8003",
        "petId": "5001",
        "petName": "Lumina",
        "date": "2026-09-03",
        "heartRate": 90,
        "sleepHours": 9.0,
        "steps": 5100,
        "calories": 280,
        "weight": 4.6,
        "mood": "开心",
        "createTime": "2026-09-03 21:00:00",
    },
    {
        "id": "8002",
        "petId": "5001",
        "petName": "Lumina",
        "date": "2026-09-02",
        "heartRate": 92,
        "sleepHours": 8.5,
        "steps": 4600,
        "calories": 270,
        "weight": 4.6,
        "mood": "开心",
        "createTime": "2026-09-02 21:00:00",
    },
    {
        "id": "8001",
        "petId": "5001",
        "petName": "Lumina",
        "date": "2026-09-01",
        "heartRate": 88,
        "sleepHours": 9.5,
        "steps": 4200,
        "calories": 260,
        "weight": 4.6,
        "mood": "平静",
        "createTime": "2026-09-01 21:00:00",
    },
    {
        "id": "8007",
        "petId": "5002",
        "petName": "豆豆",
        "date": "2026-09-02",
        "heartRate": 98,
        "sleepHours": 10.5,
        "steps": 7200,
        "calories": 430,
        "weight": 11.2,
        "mood": "平静",
        "createTime": "2026-09-02 21:00:00",
    },
    {
        "id": "8006",
        "petId": "5002",
        "petName": "豆豆",
        "date": "2026-09-01",
        "heartRate": 102,
        "sleepHours": 11.0,
        "steps": 6800,
        "calories": 420,
        "weight": 11.2,
        "mood": "开心",
        "createTime": "2026-09-01 21:00:00",
    },
]

DAYS = ["2026-09-01", "2026-09-02", "2026-09-03", "2026-09-04", "2026-09-05", "2026-09-06", "2026-09-07"]
ACTIVE_USER_COUNTS = [12, 18, 15, 22, 26, 31, 28]


# ---------------------------------------------------------------------------
# VO 组装（补齐真实 Java 接口会带上的 user / pet 关联字段）
# ---------------------------------------------------------------------------


def _user(user_id: Any) -> dict[str, Any] | None:
    return _find(USERS, user_id)


def _public_user(user_id: Any) -> dict[str, Any]:
    user = _user(user_id)
    if not user:
        return {"id": str(user_id or ""), "nickname": "未知用户", "avatar": "", "bio": ""}
    return {key: user.get(key, "") for key in ("id", "nickname", "avatar", "bio")}


def _pet_vo(pet: dict[str, Any]) -> dict[str, Any]:
    row = dict(pet)
    owner = _user(pet.get("userId"))
    if owner:
        row["user"] = owner
    return row


def _post_vo(post: dict[str, Any]) -> dict[str, Any]:
    row = dict(post)
    row["user"] = _public_user(post.get("authorId"))
    return row


def _log_vo(log: dict[str, Any]) -> dict[str, Any]:
    row = dict(log)
    owner = _user(log.get("userId"))
    if owner:
        row["user"] = owner
    return row


def _comment_vo(comment: dict[str, Any]) -> dict[str, Any]:
    row = dict(comment)
    row["user"] = _public_user(comment.get("userId"))
    return row


# ---------------------------------------------------------------------------
# 认证 / 既有 App 端桩（保持原行为）
# ---------------------------------------------------------------------------


@app.get("/api/v1/auth/current")
async def current(request: Request):
    token = request.headers.get("satoken") or ""
    if not token:
        return fail(40100, "未登录")
    # token-<uid> 约定：让端到端测试能造出"另一个用户"；token-admin 是管理员
    suffix = token.rsplit("-", 1)[-1]
    if suffix == "admin":
        return ok({"id": "9001", "role": "admin", "nickname": "管理员"})
    user_id = suffix if suffix.isdigit() else "1001"
    return ok({"id": user_id, "role": "user", "nickname": "测试用户"})


@app.post("/api/v1/auth/login")
async def login(request: Request):
    body = await request.json()
    phone = str(body.get("phone") or "").strip()
    if not phone or not body.get("password"):
        return fail(40000, "手机号或密码不能为空")
    # 139 开头登录管理员，其余按手机尾号区分测试用户，便于端到端构造不同身份
    if phone.startswith("139"):
        return ok({"token": "token-admin"})
    return ok({"token": f"token-{phone[-4:]}"})


@app.post("/api/v1/auth/logout")
async def logout():
    return ok(True)


@app.post("/api/v1/reminder/list/page")
async def reminder_page():
    return ok({"records": [], "total": 0, "current": 1, "pageSize": 50})


@app.post("/api/v1/health/plan/list/page")
async def plan_page():
    return ok({"records": [], "total": 0, "current": 1, "pageSize": 50})


@app.get("/api/v1/notification/unread/count")
async def unread_count():
    return ok(0)


@app.get("/api/v1/pet/list")
async def pet_list():
    return ok([_pet_vo(PET)])


@app.get("/api/v1/pet/get/vo")
async def pet_get(id: str | None = None):
    pet = _find(PETS, id) if id else PET
    if not pet:
        return fail(40400, "宠物不存在")
    return ok(_pet_vo(pet))


@app.get("/api/v1/health/dashboard")
async def health_dashboard(petId: str | None = None):
    return ok({"petId": petId or PET["id"], "heartRate": 92, "sleepHours": 7.5})


@app.get("/api/v1/health/record/weekly")
async def weekly(petId: str | None = None):
    return ok([{"date": "2026-11-05", "heartRate": 90, "steps": 4200}])


# App 端 `/log/list/page/vo` 的既有返回对象（保持原字段，不随管理端 seed 变化）
LOG_FOR_APP = {
    "id": "7001",
    "title": "疫苗记录",
    "type": "vaccine",
    "content": "猫三联，第二针",
    "createTime": "2026-09-01 10:20:00",
}


@app.post("/api/v1/log/list/page/vo")
async def log_page(request: Request):
    body = await request.json()
    keyword = (body.get("searchText") or "").strip()
    records = [LOG_FOR_APP] if keyword in ("", "疫苗", "记录") else []
    return ok({"records": records, "total": len(records), "current": 1, "pageSize": 5})


# ---------------------------------------------------------------------------
# 管理端：用户
# ---------------------------------------------------------------------------


@app.post("/api/v1/admin/user/list/page/vo")
async def admin_user_page(request: Request):
    body = await _json(request)
    rows = list(USERS)
    keyword = _flag(body, "searchText") or _flag(body, "nickname")
    role = _flag(body, "role")
    status = body.get("status")
    if keyword:
        kw = keyword.lower()
        rows = [
            u
            for u in rows
            if kw in str(u.get("nickname", "")).lower() or kw in str(u.get("phone", ""))
        ]
    if role:
        rows = [u for u in rows if u.get("role") == role]
    if status not in (None, ""):
        rows = [u for u in rows if str(u.get("status")) == str(status)]
    return ok(_page(rows, body.get("current"), body.get("pageSize")))


@app.get("/api/v1/admin/user/get/vo")
async def admin_user_detail(id: str | None = None):
    user = _find(USERS, id)
    if not user:
        return fail(40400, "用户不存在")
    pets = [_pet_vo(p) for p in PETS if str(p.get("userId")) == str(user["id"])]
    posts = [_post_vo(p) for p in POSTS if str(p.get("authorId")) == str(user["id"])]
    return ok({"user": user, "pets": pets, "posts": posts})


@app.post("/api/v1/admin/user/add")
async def admin_user_add(request: Request):
    body = await _json(request)
    nickname = _flag(body, "nickname")
    phone = _flag(body, "phone")
    if not nickname or not phone:
        return fail(40000, "昵称和手机号不能为空")
    if any(u.get("phone") == phone for u in USERS):
        return fail(40000, "手机号已存在")
    status = body.get("status")
    user = {
        "id": _next_id(USERS, 1000),
        "phone": phone,
        "email": _flag(body, "email"),
        "nickname": nickname,
        "avatar": body.get("avatar") or "",
        "bio": "",
        "location": "",
        "role": _flag(body, "role") or "user",
        "status": int(status) if status not in (None, "") else 1,
        "createTime": _now(),
    }
    USERS.append(user)
    return ok(user)


@app.post("/api/v1/admin/user/update")
async def admin_user_update(request: Request):
    body = await _json(request)
    user = _find(USERS, body.get("id"))
    if not user:
        return fail(40400, "用户不存在")
    for key in ("phone", "email", "nickname", "avatar", "role"):
        if body.get(key) is not None:
            user[key] = body[key]
    if body.get("status") not in (None, ""):
        user["status"] = int(body["status"])
    return ok(user)


@app.post("/api/v1/admin/user/update/status")
async def admin_user_update_status(request: Request):
    body = await _json(request)
    user = _find(USERS, body.get("id"))
    if not user:
        return fail(40400, "用户不存在")
    user["status"] = int(body.get("status", 1))
    return ok(True)


# ---------------------------------------------------------------------------
# 管理端：宠物
# ---------------------------------------------------------------------------


@app.post("/api/v1/admin/pet/list/page/vo")
async def admin_pet_page(request: Request):
    body = await _json(request)
    rows = [_pet_vo(p) for p in PETS]
    name = _flag(body, "name") or _flag(body, "searchText")
    ptype = _flag(body, "type")
    if name:
        kw = name.lower()
        rows = [
            p
            for p in rows
            if kw in str(p.get("name", "")).lower() or kw in str(p.get("breed", "")).lower()
        ]
    if ptype:
        rows = [p for p in rows if p.get("type") == ptype]
    return ok(_page(rows, body.get("current"), body.get("pageSize")))


@app.post("/api/v1/pet/add")
async def pet_add(request: Request):
    body = await _json(request)
    name = _flag(body, "name")
    if not name:
        return fail(40000, "宠物名称不能为空")
    pet_type = _flag(body, "type") or "cat"
    pet = {
        "id": _next_id(PETS, 5000),
        "userId": str(body.get("userId") or "1001"),
        "name": name,
        "avatar": body.get("avatar") or "",
        "type": pet_type,
        "species": pet_type,
        "breed": body.get("breed") or "",
        "age": body.get("age") or "",
        "birthday": body.get("birthday") or "",
        "weight": body.get("weight") or 0,
        "healthScore": body.get("healthScore") or 80,
        "todaySteps": 0,
        "feedingCount": 0,
        "feedingTotal": 0,
        "notes": body.get("notes") or "",
        "createTime": _now(),
    }
    PETS.append(pet)
    return ok(_pet_vo(pet))


@app.post("/api/v1/pet/edit")
async def pet_edit(request: Request):
    body = await _json(request)
    pet = _find(PETS, body.get("id"))
    if not pet:
        return fail(40400, "宠物不存在")
    for key in ("name", "avatar", "type", "breed", "age", "notes", "weight"):
        if key in body and body[key] is not None:
            pet[key] = body[key]
    if "type" in body and body["type"] is not None:
        pet["species"] = body["type"]
    return ok(_pet_vo(pet))


@app.post("/api/v1/admin/pet/delete")
async def pet_delete(request: Request):
    body = await _json(request)
    pet = _find(PETS, body.get("id"))
    if not pet:
        return fail(40400, "宠物不存在")
    PETS.remove(pet)
    return ok(True)


# ---------------------------------------------------------------------------
# 管理端：帖子 / 评论
# ---------------------------------------------------------------------------


@app.post("/api/v1/admin/post/list/page/vo")
async def admin_post_page(request: Request):
    body = await _json(request)
    rows = [_post_vo(p) for p in POSTS]
    keyword = _flag(body, "searchText")
    category = _flag(body, "category")
    author = _flag(body, "authorName")
    if keyword:
        kw = keyword.lower()
        rows = [p for p in rows if kw in str(p.get("content", "")).lower()]
    if category:
        rows = [p for p in rows if p.get("category") == category]
    if author:
        rows = [p for p in rows if str((p.get("user") or {}).get("nickname", "")) == author]
    return ok(_page(rows, body.get("current"), body.get("pageSize")))


@app.get("/api/v1/post/get/vo")
async def post_detail(id: str | None = None):
    post = _find(POSTS, id)
    if not post:
        return fail(40400, "帖子不存在")
    return ok(_post_vo(post))


@app.post("/api/v1/admin/post/delete")
async def post_delete(request: Request):
    body = await _json(request)
    post = _find(POSTS, body.get("id"))
    if not post:
        return fail(40400, "帖子不存在")
    POSTS.remove(post)
    return ok(True)


@app.post("/api/v1/admin/comment/list/page/vo")
async def admin_comment_page(request: Request):
    body = await _json(request)
    rows = [_comment_vo(c) for c in COMMENTS]
    keyword = _flag(body, "searchText")
    post_id = _flag(body, "postId")
    if keyword:
        kw = keyword.lower()
        rows = [c for c in rows if kw in str(c.get("content", "")).lower()]
    if post_id:
        rows = [c for c in rows if str(c.get("postId")) == post_id]
    return ok(_page(rows, body.get("current"), body.get("pageSize")))


@app.post("/api/v1/admin/comment/delete")
async def comment_delete(request: Request):
    body = await _json(request)
    comment = _find(COMMENTS, body.get("id"))
    if not comment:
        return fail(40400, "评论不存在")
    COMMENTS.remove(comment)
    return ok(True)


# ---------------------------------------------------------------------------
# 管理端：生活记录 / 健康记录
# ---------------------------------------------------------------------------


@app.post("/api/v1/admin/log/list/page/vo")
async def admin_log_page(request: Request):
    body = await _json(request)
    rows = [_log_vo(log) for log in LOGS]
    keyword = _flag(body, "searchText")
    log_type = _flag(body, "type")
    if keyword:
        kw = keyword.lower()
        rows = [
            log
            for log in rows
            if kw in str(log.get("title", "")).lower() or kw in str(log.get("content", "")).lower()
        ]
    if log_type:
        rows = [log for log in rows if log.get("type") == log_type]
    return ok(_page(rows, body.get("current"), body.get("pageSize")))


@app.get("/api/v1/log/get/vo")
async def log_detail(id: str | None = None):
    log = _find(LOGS, id)
    if not log:
        return fail(40400, "记录不存在")
    return ok(_log_vo(log))


@app.post("/api/v1/admin/log/delete")
async def log_delete(request: Request):
    body = await _json(request)
    log = _find(LOGS, body.get("id"))
    if not log:
        return fail(40400, "记录不存在")
    LOGS.remove(log)
    return ok(True)


@app.post("/api/v1/admin/health/record/list/page")
async def admin_health_page(request: Request):
    body = await _json(request)
    rows = list(HEALTH_RECORDS)
    pet_id = _flag(body, "petId")
    mood = _flag(body, "mood")
    if pet_id:
        rows = [r for r in rows if str(r.get("petId")) == pet_id]
    if mood:
        rows = [r for r in rows if r.get("mood") == mood]
    return ok(_page(rows, body.get("current"), body.get("pageSize")))


@app.get("/api/v1/admin/health/record/detail")
async def admin_health_detail(id: str | None = None):
    record = _find(HEALTH_RECORDS, id)
    if not record:
        return fail(40400, "健康记录不存在")
    pet = _find(PETS, record.get("petId"))
    recent = [r for r in HEALTH_RECORDS if str(r.get("petId")) == str(record.get("petId"))]
    recent.sort(key=lambda r: str(r.get("date", "")), reverse=True)
    return ok(
        {
            "record": record,
            "pet": _pet_vo(pet) if pet else {"id": record.get("petId"), "name": record.get("petName", ""), "avatar": "", "type": "cat"},
            "recentRecords": recent,
        }
    )


# ---------------------------------------------------------------------------
# 管理端：话题 / 通知 / 违规 / 仪表盘
# ---------------------------------------------------------------------------


@app.post("/api/v1/admin/topic/list/page/vo")
async def admin_topic_page(request: Request):
    body = await _json(request)
    rows = list(TOPICS)
    keyword = _flag(body, "searchText")
    category = _flag(body, "category")
    if keyword:
        kw = keyword.lower()
        rows = [
            t
            for t in rows
            if kw in str(t.get("title", "")).lower() or kw in str(t.get("description", "")).lower()
        ]
    if category:
        rows = [t for t in rows if t.get("category") == category]
    return ok(_page(rows, body.get("current"), body.get("pageSize")))


@app.post("/api/v1/admin/topic/add")
async def admin_topic_add(request: Request):
    body = await _json(request)
    title = _flag(body, "title")
    if not title:
        return fail(40000, "话题标题不能为空")
    topic = {
        "id": _next_id(TOPICS, 8000),
        "title": title,
        "description": body.get("description") or "",
        "image": body.get("image") or "",
        "category": body.get("category") or "综合",
        "postCount": 0,
        "followerCount": 0,
        "createTime": _now(),
    }
    TOPICS.append(topic)
    return ok(topic)


@app.post("/api/v1/admin/topic/edit")
async def admin_topic_edit(request: Request):
    body = await _json(request)
    topic = _find(TOPICS, body.get("id"))
    if not topic:
        return fail(40400, "话题不存在")
    for key in ("title", "description", "image", "category"):
        if key in body and body[key] is not None:
            topic[key] = body[key]
    return ok(topic)


@app.post("/api/v1/admin/topic/delete")
async def admin_topic_delete(request: Request):
    body = await _json(request)
    topic = _find(TOPICS, body.get("id"))
    if not topic:
        return fail(40400, "话题不存在")
    TOPICS.remove(topic)
    return ok(True)


@app.post("/api/v1/admin/notification/list/page/vo")
async def admin_notification_page(request: Request):
    body = await _json(request)
    rows = list(NOTIFICATIONS)
    keyword = _flag(body, "searchText")
    ntype = _flag(body, "type")
    status = body.get("status")
    if keyword:
        kw = keyword.lower()
        rows = [
            n
            for n in rows
            if kw in str(n.get("title", "")).lower() or kw in str(n.get("content", "")).lower()
        ]
    if ntype:
        rows = [n for n in rows if n.get("type") == ntype]
    if status not in (None, ""):
        rows = [n for n in rows if str(n.get("status")) == str(status)]
    return ok(_page(rows, body.get("current"), body.get("pageSize")))


@app.post("/api/v1/admin/notification/add")
async def admin_notification_add(request: Request):
    body = await _json(request)
    title = _flag(body, "title")
    content = _flag(body, "content")
    if not title or not content:
        return fail(40000, "标题和内容不能为空")
    status = body.get("status")
    item = {
        "id": _next_id(NOTIFICATIONS, 3000),
        "userId": "0",
        "type": _flag(body, "type") or "system",
        "title": title,
        "content": content,
        "status": int(status) if status not in (None, "") else 1,
        "isRead": 0,
        "createTime": _now(),
    }
    NOTIFICATIONS.append(item)
    return ok(item)


@app.post("/api/v1/admin/notification/update")
async def admin_notification_update(request: Request):
    body = await _json(request)
    item = _find(NOTIFICATIONS, body.get("id"))
    if not item:
        return fail(40400, "通知不存在")
    for key in ("title", "content", "type"):
        if key in body and body[key] is not None:
            item[key] = body[key]
    return ok(item)


@app.post("/api/v1/admin/notification/toggle-status")
async def admin_notification_toggle(request: Request):
    body = await _json(request)
    item = _find(NOTIFICATIONS, body.get("id"))
    if not item:
        return fail(40400, "通知不存在")
    status = body.get("status")
    if status is None:
        item["status"] = 0 if int(item.get("status", 1)) == 1 else 1
    else:
        item["status"] = int(status)
    return ok(item)


@app.post("/api/v1/admin/notification/delete")
async def admin_notification_delete(request: Request):
    body = await _json(request)
    item = _find(NOTIFICATIONS, body.get("id"))
    if not item:
        return fail(40400, "通知不存在")
    NOTIFICATIONS.remove(item)
    return ok(True)


@app.post("/api/v1/admin/violation/word/list/page")
async def admin_word_page(request: Request):
    body = await _json(request)
    rows = list(VIOLATION_WORDS)
    keyword = _flag(body, "word") or _flag(body, "searchText")
    category = _flag(body, "category")
    status = body.get("status")
    if keyword:
        kw = keyword.lower()
        rows = [w for w in rows if kw in str(w.get("word", "")).lower()]
    if category:
        rows = [w for w in rows if w.get("category") == category]
    if status not in (None, ""):
        rows = [w for w in rows if str(w.get("status")) == str(status)]
    return ok(_page(rows, body.get("current"), body.get("pageSize")))


@app.post("/api/v1/admin/violation/word/add")
async def admin_word_add(request: Request):
    body = await _json(request)
    word = _flag(body, "word")
    if not word:
        return fail(40000, "敏感词不能为空")
    item = {
        "id": _next_id(VIOLATION_WORDS, 4000),
        "word": word,
        "category": _flag(body, "category") or "other",
        "level": _flag(body, "level") or "low",
        "hitCount": 0,
        "status": int(body.get("status", 1)) if body.get("status") not in (None, "") else 1,
        "createTime": _now(),
    }
    VIOLATION_WORDS.append(item)
    return ok(item)


@app.post("/api/v1/admin/violation/word/update")
async def admin_word_update(request: Request):
    body = await _json(request)
    item = _find(VIOLATION_WORDS, body.get("id"))
    if not item:
        return fail(40400, "敏感词不存在")
    for key in ("word", "category", "level"):
        if key in body and body[key] is not None:
            item[key] = body[key]
    if body.get("status") not in (None, ""):
        item["status"] = int(body["status"])
    return ok(item)


@app.post("/api/v1/admin/violation/word/delete")
async def admin_word_delete(request: Request):
    body = await _json(request)
    item = _find(VIOLATION_WORDS, body.get("id"))
    if not item:
        return fail(40400, "敏感词不存在")
    VIOLATION_WORDS.remove(item)
    return ok(True)


@app.post("/api/v1/admin/violation/record/list/page")
async def admin_record_page(request: Request):
    body = await _json(request)
    rows = list(VIOLATION_RECORDS)
    status = body.get("status")
    target_type = _flag(body, "targetType")
    if status not in (None, ""):
        rows = [r for r in rows if str(r.get("status")) == str(status)]
    if target_type:
        rows = [r for r in rows if r.get("targetType") == target_type]
    return ok(_page(rows, body.get("current"), body.get("pageSize")))


@app.post("/api/v1/admin/violation/record/handle")
async def admin_record_handle(request: Request):
    body = await _json(request)
    record = _find(VIOLATION_RECORDS, body.get("id"))
    if not record:
        return fail(40400, "违规记录不存在")
    record["status"] = 1
    return ok(record)


@app.get("/api/v1/admin/dashboard/stats")
async def admin_dashboard_stats():
    return ok(
        {
            "userTotal": len(USERS),
            "petTotal": len(PETS),
            "postTotal": len(POSTS),
            "commentTotal": len(COMMENTS),
            "topicTotal": len(TOPICS),
            "logTotal": len(LOGS),
            "petTypeDistribution": {"cat": 1, "dog": 1, "other": 1},
            "activeUserTrend": [
                {"date": day, "count": count}
                for day, count in zip(DAYS, ACTIVE_USER_COUNTS, strict=True)
            ],
            "hotPosts": [
                {
                    "id": p["id"],
                    "content": p["content"][:40],
                    "likes": p["likes"],
                    "comments": p["comments"],
                }
                for p in sorted(POSTS, key=lambda x: int(x.get("likes", 0)), reverse=True)
            ],
            "hotTopics": [
                {
                    "id": t["id"],
                    "title": t["title"],
                    "postCount": t["postCount"],
                    "followerCount": t["followerCount"],
                }
                for t in sorted(TOPICS, key=lambda x: int(x.get("postCount", 0)), reverse=True)
            ],
        }
    )


# ---------------------------------------------------------------------------
# 文件上传桩：只回一个可渲染的 URL 占位（不落盘）
# ---------------------------------------------------------------------------


@app.post("/api/v1/file/upload/image")
async def upload_image(category: str | None = None):
    return ok("https://example.com/petlumina-demo.png")


@app.post("/api/v1/file/upload")
async def upload_file():
    return ok("https://example.com/petlumina-demo.png")
