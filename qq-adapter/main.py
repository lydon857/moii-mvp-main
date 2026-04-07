"""
MOII QQ 机器人适配层 — 多租户版

核心流程：
  go-cqhttp 消息 → 识别是哪家店的机器人 → 路由到对应后端 → 回复

管理 API（供管理后台调用）：
  GET    /api/stores          — 列出所有已接入门店
  POST   /api/stores          — 注册新门店
  PUT    /api/stores/{id}     — 更新门店配置
  DELETE /api/stores/{id}     — 移除门店
"""

import re
import html as _html
import logging

from fastapi import FastAPI, Request, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, HTMLResponse
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel

from config import HOST, PORT, CORS_ORIGINS, ADMIN_TOKEN
from dify_client import BackendClient
from cqhttp import send_private_msg, send_group_msg
from store_registry import registry, StoreConfig

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")
logger = logging.getLogger("main")

app = FastAPI(
    title="MOII QQ Adapter",
    description="多租户 QQ 机器人适配层",
    version="0.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

# ── 管理 API 鉴权 ────────────────────────────────────
_bearer = HTTPBearer()


async def require_admin(
    credentials: HTTPAuthorizationCredentials = Depends(_bearer),
):
    if not ADMIN_TOKEN:
        raise HTTPException(503, "ADMIN_TOKEN not configured")
    if credentials.credentials != ADMIN_TOKEN:
        raise HTTPException(403, "Invalid admin token")


# 每个门店一个独立的 BackendClient 实例（独立会话管理）
_clients: dict[str, BackendClient] = {}


def _get_client(store_id: str, dify_api_key: str = "") -> BackendClient:
    if store_id not in _clients:
        _clients[store_id] = BackendClient(dify_api_key=dify_api_key)
    return _clients[store_id]


def _extract_text(raw_message: str) -> str:
    text = re.sub(r"\[CQ:[^\]]+\]", "", raw_message)
    return text.strip()


def _find_store_for_event(event: dict) -> StoreConfig | None:
    """根据消息事件找到对应的门店配置"""
    # 1. 私聊 → 通过 self_id（机器人 QQ 号）匹配
    self_id = str(event.get("self_id", ""))
    if self_id:
        store = registry.find_by_bot(self_id)
        if store:
            return store

    # 2. 群聊 → 通过群号匹配
    group_id = str(event.get("group_id", ""))
    if group_id:
        store = registry.find_by_group(group_id)
        if store:
            return store

    # 3. 回退：只有一个门店时直接用
    stores = registry.list_all()
    if len(stores) == 1:
        return stores[0]

    return None


# ── go-cqhttp 事件上报 ────────────────────────────────

@app.post("/cqhttp/event")
async def handle_event(request: Request):
    event = await request.json()

    if event.get("post_type") != "message":
        return JSONResponse(content={}, status_code=200)

    message_type = event.get("message_type")
    user_id = event.get("user_id", 0)
    raw_message = event.get("raw_message", "")

    # 找到对应门店
    store = _find_store_for_event(event)
    if not store:
        logger.warning(f"No store found for event: self_id={event.get('self_id')}, group={event.get('group_id')}")
        return JSONResponse(content={}, status_code=200)

    # 忽略机器人自己的消息
    if str(user_id) == store.bot_qq:
        return JSONResponse(content={}, status_code=200)

    client = _get_client(store.store_id, dify_api_key=store.dify_api_key)

    # ── 私聊 ──
    if message_type == "private":
        text = _extract_text(raw_message)
        if not text:
            return JSONResponse(content={}, status_code=200)

        logger.info(f"[{store.store_name}][私聊] {user_id}: {text}")
        reply = await client.chat(user_id=str(user_id), message=text)
        await send_private_msg(user_id, reply)
        return JSONResponse(content={}, status_code=200)

    # ── 群聊 ──
    if message_type == "group":
        group_id = event.get("group_id", 0)

        # 检查是否 @了机器人或包含触发词
        is_at = f"[CQ:at,qq={store.bot_qq}]" in raw_message
        text = _extract_text(raw_message)
        triggers = [store.bot_name, "小助手", "AI", "ai"]
        should_respond = is_at or any(text.startswith(t) for t in triggers)

        if not should_respond or not text:
            return JSONResponse(content={}, status_code=200)

        logger.info(f"[{store.store_name}][群:{group_id}] {user_id}: {text}")
        reply = await client.chat(user_id=str(user_id), message=text)
        await send_group_msg(group_id, reply, at_user=user_id)
        return JSONResponse(content={}, status_code=200)

    return JSONResponse(content={}, status_code=200)


# ── 门店管理 API（供管理后台调用）────────────────────

class StoreRegisterRequest(BaseModel):
    store_id: str
    store_name: str
    bot_qq: str
    allowed_groups: list[str] = []
    dify_api_key: str = ""
    bot_name: str = "小助手"


@app.get("/api/stores", dependencies=[Depends(require_admin)])
async def list_stores():
    """列出所有已接入的门店"""
    stores = registry.list_all()
    return {
        "total": len(stores),
        "stores": [
            {
                "store_id": s.store_id,
                "store_name": s.store_name,
                "bot_qq": s.bot_qq,
                "bot_name": s.bot_name,
                "allowed_groups": s.allowed_groups,
                "status": s.status,
                "active_sessions": len(_get_client(s.store_id).sessions) if s.store_id in _clients else 0,
            }
            for s in stores
        ],
    }


@app.post("/api/stores", dependencies=[Depends(require_admin)])
async def register_store(req: StoreRegisterRequest):
    """注册新门店（店长在后台提交 QQ 号后调用）"""
    config = StoreConfig(
        store_id=req.store_id,
        store_name=req.store_name,
        bot_qq=req.bot_qq,
        allowed_groups=req.allowed_groups,
        dify_api_key=req.dify_api_key,
        bot_name=req.bot_name,
    )
    registry.register(config)
    return {"status": "ok", "message": f"门店 {req.store_name} 已注册"}


@app.put("/api/stores/{store_id}", dependencies=[Depends(require_admin)])
async def update_store(store_id: str, req: StoreRegisterRequest):
    """更新门店配置"""
    config = StoreConfig(
        store_id=store_id,
        store_name=req.store_name,
        bot_qq=req.bot_qq,
        allowed_groups=req.allowed_groups,
        dify_api_key=req.dify_api_key,
        bot_name=req.bot_name,
    )
    registry.register(config)
    return {"status": "ok", "message": f"门店 {req.store_name} 已更新"}


@app.delete("/api/stores/{store_id}", dependencies=[Depends(require_admin)])
async def remove_store(store_id: str):
    """移除门店"""
    registry.remove(store_id)
    _clients.pop(store_id, None)
    return {"status": "ok", "message": "已移除"}


# ── C 端顾客引导页 ────────────────────────────────────

@app.get("/connect/{store_id}")
async def connect_page(store_id: str):
    """
    顾客引导页 — 返回 HTML，展示加好友二维码和使用说明。
    店长把这个链接设为桌面快捷方式或打印二维码贴桌面。
    """
    store = registry.find_by_store(store_id)
    if not store:
        return HTMLResponse("<h1>门店不存在</h1>", status_code=404)

    # 转义所有用户可控字段，防止 XSS
    safe_store_name = _html.escape(store.store_name)
    safe_bot_name = _html.escape(store.bot_name)
    safe_bot_qq = _html.escape(store.bot_qq)
    safe_group_0 = _html.escape(store.allowed_groups[0]) if store.allowed_groups else ""

    # QQ 加好友链接（移动端打开直接跳转 QQ 加好友）
    qq_add_link = f"https://qm.qq.com/cgi-bin/qm/qr?k=&jump=1&uin={safe_bot_qq}"
    # QQ 群链接（如果有群）
    group_link = f"https://qm.qq.com/cgi-bin/qm/qr?k=&jump=1&chat_type=group&uin={safe_group_0}" if store.allowed_groups else ""

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{safe_store_name} · AI 小助手</title>
<style>
  * {{ margin: 0; padding: 0; box-sizing: border-box; }}
  body {{
    min-height: 100vh;
    background: #0c1322;
    color: #dce2f7;
    font-family: -apple-system, "HarmonyOS Sans SC", sans-serif;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 20px;
  }}
  .card {{
    max-width: 380px;
    width: 100%;
    background: rgba(25, 31, 47, 0.8);
    border: 1px solid rgba(99, 102, 241, 0.15);
    border-radius: 20px;
    padding: 40px 32px;
    text-align: center;
    backdrop-filter: blur(20px);
  }}
  .logo {{ font-size: 48px; margin-bottom: 8px; }}
  .title {{ font-size: 20px; font-weight: 900; background: linear-gradient(135deg, #6366F1, #8B5CF6); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }}
  .store {{ font-size: 13px; color: #8b8ea3; margin-top: 4px; }}
  .divider {{ height: 1px; background: rgba(99, 102, 241, 0.1); margin: 24px 0; }}
  .section-title {{ font-size: 12px; font-weight: 700; color: #8b8ea3; margin-bottom: 12px; letter-spacing: 1px; }}
  .qr-area {{
    width: 180px; height: 180px;
    margin: 0 auto 16px;
    background: white;
    border-radius: 12px;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 8px;
  }}
  .qr-area img {{ width: 100%; height: 100%; object-fit: contain; }}
  .qq-number {{
    font-family: monospace;
    font-size: 22px;
    font-weight: 900;
    color: #dce2f7;
    letter-spacing: 2px;
    margin: 16px 0 8px;
  }}
  .hint {{ font-size: 11px; color: #8b8ea3; line-height: 1.6; }}
  .btn {{
    display: inline-block;
    margin-top: 20px;
    padding: 12px 32px;
    background: linear-gradient(135deg, #6366F1, #8B5CF6);
    color: white;
    font-weight: 700;
    font-size: 14px;
    border: none;
    border-radius: 12px;
    text-decoration: none;
    cursor: pointer;
  }}
  .btn:hover {{ opacity: 0.9; }}
  .methods {{ display: flex; gap: 12px; margin-top: 24px; }}
  .method {{
    flex: 1;
    padding: 14px 8px;
    background: rgba(99, 102, 241, 0.05);
    border: 1px solid rgba(99, 102, 241, 0.1);
    border-radius: 12px;
  }}
  .method-icon {{ font-size: 24px; margin-bottom: 6px; }}
  .method-label {{ font-size: 11px; font-weight: 700; color: #dce2f7; }}
  .method-desc {{ font-size: 10px; color: #8b8ea3; margin-top: 2px; }}
  .examples {{ margin-top: 24px; text-align: left; }}
  .example {{
    background: rgba(99, 102, 241, 0.06);
    border-radius: 10px;
    padding: 10px 14px;
    margin-bottom: 8px;
    font-size: 12px;
    color: #c7c4d7;
  }}
  .example span {{ color: #8b8ea3; font-size: 10px; }}
</style>
</head>
<body>
<div class="card">
  <div class="logo">🤖</div>
  <div class="title">{safe_bot_name}</div>
  <div class="store">{safe_store_name} · AI 智能助手</div>

  <div class="divider"></div>

  <div class="section-title">QQ 搜索添加好友</div>
  <div class="qq-number">{safe_bot_qq}</div>
  <div class="hint">打开 QQ → 搜索上方号码 → 添加好友 → 直接发消息</div>

  <a href="{qq_add_link}" class="btn">一键添加好友</a>

  {f'''
  <div class="divider"></div>
  <div class="section-title">或扫码加入顾客群</div>
  <div class="hint">群里 @{safe_bot_name} 即可对话，也能看到其他人的问答</div>
  ''' if group_link else ''}

  <div class="divider"></div>
  <div class="section-title">我能帮你做什么</div>

  <div class="methods">
    <div class="method">
      <div class="method-icon">💰</div>
      <div class="method-label">查余额</div>
      <div class="method-desc">查费用、套餐</div>
    </div>
    <div class="method">
      <div class="method-icon">🍜</div>
      <div class="method-label">点餐</div>
      <div class="method-desc">送到座位</div>
    </div>
    <div class="method">
      <div class="method-icon">🎮</div>
      <div class="method-label">推荐游戏</div>
      <div class="method-desc">热门好玩的</div>
    </div>
    <div class="method">
      <div class="method-icon">🔧</div>
      <div class="method-label">报修</div>
      <div class="method-desc">电脑有问题</div>
    </div>
  </div>

  <div class="examples">
    <div class="section-title" style="margin-top:20px">试试这样问</div>
    <div class="example"><span>💬</span> 我还有多少钱？</div>
    <div class="example"><span>💬</span> 来份泡面加可乐</div>
    <div class="example"><span>💬</span> 推荐几个好玩的 FPS 游戏</div>
    <div class="example"><span>💬</span> 电脑蓝屏了怎么办</div>
  </div>
</div>
</body>
</html>"""
    return HTMLResponse(html)


# ── 测试端点 ──────────────────────────────────────────

@app.post("/test", dependencies=[Depends(require_admin)])
async def test_chat(store_id: str = "", user_id: str = "test_user", message: str = "你好"):
    """模拟对话测试"""
    stores = registry.list_all()
    if store_id:
        store = registry.find_by_store(store_id)
    elif stores:
        store = stores[0]
    else:
        # 没有注册门店时用默认 client
        client = BackendClient()
        reply = await client.chat(user_id=user_id, message=message)
        return {"user_id": user_id, "message": message, "reply": reply}

    if not store:
        return {"error": f"门店 {store_id} 不存在"}

    client = _get_client(store.store_id, dify_api_key=store.dify_api_key)
    reply = await client.chat(user_id=user_id, message=message)
    return {"store": store.store_name, "user_id": user_id, "message": message, "reply": reply}


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "qq-adapter",
        "version": "0.2.0",
        "registered_stores": len(registry.list_all()),
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host=HOST, port=PORT, reload=True)
