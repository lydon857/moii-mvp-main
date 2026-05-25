"""bot8p L3 注入：店长侧 IntakeConfig（删 user.info / memory.get / demographics 链路）"""
from typing import Any, Mapping
from engine.intake_base import IntakeBase, IntakeConfig, JsonScalar

def bot8p_auth_level(state: dict[str, Any]) -> str:
    if state.get("operator_id") and state.get("store_id"):
        return "identified"
    return "unauth"

async def bot8p_facts_loader(state: dict[str, Any]) -> Mapping[str, JsonScalar]:
    """M1: 返回 {} 不接入 shop_facts；M3 启用 shop_profile_generator"""
    return {}

bot8p_intake = IntakeBase(IntakeConfig(
    app="bot8p",
    auth_level_resolver=bot8p_auth_level,
    facts_loader=bot8p_facts_loader,
))

async def bot8p_intake_node(state: dict[str, Any]) -> dict[str, Any]:
    return await bot8p_intake.intake(state)
