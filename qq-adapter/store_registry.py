"""
多租户门店注册表 — 管理 QQ 机器人 → 门店 的映射

MVP 版本用内存 + JSON 文件存储，后续切数据库。

每个门店注册信息:
  - store_id: 门店 ID
  - store_name: 门店名称
  - bot_qq: 机器人 QQ 号
  - allowed_groups: 允许响应的 QQ 群列表
  - dify_api_key: 该门店对应的 Dify App Key
  - status: enabled / disabled
"""

import json
import logging
from pathlib import Path
from dataclasses import dataclass, field, asdict

logger = logging.getLogger("registry")

DATA_FILE = Path(__file__).parent / "data" / "stores.json"


@dataclass
class StoreConfig:
    store_id: str
    store_name: str
    bot_qq: str
    allowed_groups: list[str] = field(default_factory=list)
    dify_api_key: str = ""
    bot_name: str = "小助手"
    status: str = "enabled"  # enabled / disabled


class StoreRegistry:
    """门店注册表 — 线程安全的单例"""

    def __init__(self):
        # bot_qq → StoreConfig
        self._by_bot: dict[str, StoreConfig] = {}
        # group_id → StoreConfig
        self._by_group: dict[str, StoreConfig] = {}
        # store_id → StoreConfig
        self._by_store: dict[str, StoreConfig] = {}

        self._load()

    # ── 查找 ──────────────────────────────────────────

    def find_by_bot(self, bot_qq: str) -> StoreConfig | None:
        """通过机器人 QQ 号找到对应门店"""
        cfg = self._by_bot.get(bot_qq)
        return cfg if cfg and cfg.status == "enabled" else None

    def find_by_group(self, group_id: str) -> StoreConfig | None:
        """通过群号找到对应门店"""
        cfg = self._by_group.get(group_id)
        return cfg if cfg and cfg.status == "enabled" else None

    def find_by_store(self, store_id: str) -> StoreConfig | None:
        return self._by_store.get(store_id)

    def list_all(self) -> list[StoreConfig]:
        return list(self._by_store.values())

    # ── 注册/更新/删除 ───────────────────────────────

    def register(self, config: StoreConfig):
        """注册或更新门店配置"""
        # 清理旧的索引
        old = self._by_store.get(config.store_id)
        if old:
            self._by_bot.pop(old.bot_qq, None)
            for g in old.allowed_groups:
                self._by_group.pop(g, None)

        # 写入新索引
        self._by_store[config.store_id] = config
        self._by_bot[config.bot_qq] = config
        for g in config.allowed_groups:
            self._by_group[g] = config

        self._save()
        logger.info(f"Registered store {config.store_id} ({config.store_name}) with bot {config.bot_qq}")

    def remove(self, store_id: str):
        cfg = self._by_store.pop(store_id, None)
        if cfg:
            self._by_bot.pop(cfg.bot_qq, None)
            for g in cfg.allowed_groups:
                self._by_group.pop(g, None)
            self._save()

    # ── 持久化 ────────────────────────────────────────

    def _load(self):
        if not DATA_FILE.exists():
            DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
            DATA_FILE.write_text("[]")
            return

        try:
            items = json.loads(DATA_FILE.read_text())
            for item in items:
                cfg = StoreConfig(**item)
                self._by_store[cfg.store_id] = cfg
                self._by_bot[cfg.bot_qq] = cfg
                for g in cfg.allowed_groups:
                    self._by_group[g] = cfg
            logger.info(f"Loaded {len(items)} store configs")
        except Exception as e:
            logger.error(f"Failed to load store configs: {e}")

    def _save(self):
        DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
        items = [asdict(cfg) for cfg in self._by_store.values()]
        DATA_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=2))


# 全局单例
registry = StoreRegistry()
