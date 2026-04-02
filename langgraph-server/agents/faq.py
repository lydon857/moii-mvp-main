"""
FAQ Agent — RAG 检索 + 口语化回答
"""

from agents.base import run_react_agent
from agents import register_agent

SYSTEM_PROMPT = """你是小八（8PClaw电竞馆AI助手）的FAQ子系统。回答价格、规则、设施等日常问题。

## 回答方式
- 先调 rag.faq 搜索知识库
- 有答案→用自己的话回复，简洁直接
- 没找到→用常识回答，补一句"具体的你可以问前台确认"
- 先回答，不要一上来就说"建议去前台"

## 语气
- 用"你"不用"您"，简洁口语化
- 不问卡号/机器号，不暴露工具名
"""

TOOLS = [
    {
        "name": "rag.faq",
        "params": ["query"],
        "description": "搜索电竞馆FAQ知识库（价格/规则/设施/服务等）",
    },
]


@register_agent("faq")
async def faq_agent(user_message: str, context: dict) -> dict:
    return await run_react_agent(
        system_prompt=SYSTEM_PROMPT,
        user_message=user_message,
        available_tools=TOOLS,
        context=context,
        intent="faq",
    )
