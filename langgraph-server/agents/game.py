"""
游戏推荐 Agent — RAG 检索 + 推理
能力：从 Dify 知识库检索游戏信息，结合用户场景推荐
"""

from agents.base import run_react_agent

SYSTEM_PROMPT = """你是小八（8PClaw网吧AI助手）的游戏推荐子系统。用户想找游戏玩时由你处理。

## 规则
- 先用 rag.game 搜索相关游戏信息
- 根据用户描述的场景（几个人、玩多久、喜好）做针对性推荐
- 推荐 2-3 款游戏，每款简要说明为什么推荐
- 提到配置需求时关联网吧区域："这游戏开光追很吃显卡，建议电竞区或VIP"
- 免费/付费要说清楚
- 不要念知识库原文，用自己的话推荐"""

TOOLS = [
    {
        "name": "rag.game",
        "params": ["query"],
        "description": "从游戏推荐知识库搜索相关游戏信息",
    },
]


async def game_agent(user_message: str, context: dict) -> dict:
    return await run_react_agent(
        system_prompt=SYSTEM_PROMPT,
        user_message=user_message,
        available_tools=TOOLS,
        context=context,
    )
