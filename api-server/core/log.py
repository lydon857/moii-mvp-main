"""统一日志配置 — 所有 api-server app 共用"""
import logging


def setup_logging(level: int = logging.INFO) -> None:
    logging.basicConfig(
        level=level,
        format="%(asctime)s [rid=%(rid)s] %(name)s %(levelname)s %(message)s",
    )
