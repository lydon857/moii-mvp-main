"""Issue #50 平台同步预留模块

W3：只落字段 + 搭壳 + 锁签名协议；W4+ 接入平台侧真实端点。
当 PLATFORM_SYNC_ENABLED=false 时，sync_* 函数是 no-op。

不在 main.py 自动注册定时任务，启用需显式开 PLATFORM_SYNC_ENABLED=true。
"""

from apps.moii.platform_sync.client import PlatformSyncClient, sign_request  # noqa: F401
from apps.moii.platform_sync.unresolved import sync_unresolved_batch          # noqa: F401
from apps.moii.platform_sync.profile import sync_profile_batch                # noqa: F401
