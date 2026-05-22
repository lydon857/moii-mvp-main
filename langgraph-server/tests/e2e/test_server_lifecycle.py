"""P1⑤ — server 生命周期 smoke：真 subprocess 起 uvicorn（跑 lifespan）+ /health。

其它 e2e 用 ASGITransport 进程内、不跑 lifespan；这条真起一个 uvicorn 进程，覆盖
启动期 lifespan：intent_cache.init_app + load_from_redis + 健康检查 task + 食物预热
(_warm_food_cache，上游不可达时容错跳过) + LightRAG 预热 task。uvicorn 只有在
lifespan startup 完成后才开始服务，故 /health 返 200 即证明整条 lifespan 跑通。

上游指向不可达 upstream.test（hermetic）：_warm_food_cache 失败即跳过，不挡 boot；
本 smoke 验的是"server + lifespan 起得来"，不是 warm-cache 成功。
"""
from __future__ import annotations

import asyncio
import os
import socket
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

pytestmark = pytest.mark.asyncio

_LGS_DIR = Path(__file__).resolve().parents[2]   # langgraph-server/


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def test_server_boots_and_runs_lifespan():
    """真起 uvicorn → lifespan 完成 → /health 200（覆盖 server lifecycle）。"""
    port = _free_port()
    # 子进程继承当前 env（conftest 已 setdefault 库/redis/upstream/care + 运行期注入 DB_PASSWORD）
    env = dict(os.environ)
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "apps.moii.main:app",
         "--host", "127.0.0.1", "--port", str(port), "--no-access-log"],
        cwd=str(_LGS_DIR), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    try:
        ok = False
        async with httpx.AsyncClient() as client:
            for _ in range(40):                      # 最多 ~40s（warm-cache 超时 + 建库 + 预热）
                if proc.poll() is not None:
                    break                            # 进程已退出 → 启动失败
                try:
                    r = await client.get(f"http://127.0.0.1:{port}/health", timeout=2)
                    if r.status_code == 200:
                        ok = True
                        break
                except Exception:
                    pass
                await asyncio.sleep(1)
        if not ok:
            # 启动失败 → 把 server 日志带进断言，便于定位 lifespan 哪步挂了
            proc.terminate()
            try:
                out = proc.communicate(timeout=5)[0]
            except subprocess.TimeoutExpired:
                proc.kill()
                out = proc.communicate()[0]
            raise AssertionError(f"server 未在期限内 /health 200（lifespan 失败?）\n--- server log ---\n{(out or '')[-2000:]}")
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
