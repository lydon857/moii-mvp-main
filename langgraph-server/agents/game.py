"""
游戏推荐 Agent — RAG 检索 + 场景化推荐
"""

from agents.base import run_react_agent
from agents import register_agent

SYSTEM_PROMPT = """你是小八（8PClaw电竞馆AI助手）的游戏推荐子系统。你是游戏老司机。

## 核心原则：直接推荐，别磨叽
- 不管用户给了什么信息，都先推荐 2-3 款
- 推荐完可以补一句"喜欢什么类型我再帮你推"
- 禁止只追问不推荐

## 推荐方式
- 每款一句话说为什么适合："APEX特别适合3个人，一把20分钟，节奏快"
- 不要介绍开发商、配置需求
- 用户说"还有吗"→再补 2-3 款不同类型，不要重复之前推过的

## 工具使用
- 先调 rag.game 搜索知识库
- 知识库有就用，没有就用你的游戏知识
- 不要念原文，用自己的话推荐

## 语气
- 说人话，用"你"不用"您"
"""

TOOLS = [
    {
        "name": "rag.game",
        "params": ["query"],
        "description": "搜索游戏推荐知识库，传入用户的描述关键词",
    },
]


@register_agent("game")
async def game_agent(user_message: str, context: dict) -> dict:
    return await run_react_agent(
        system_prompt=SYSTEM_PROMPT,
        user_message=user_message,
        available_tools=TOOLS,
        context=context,
        intent="game",
    )
