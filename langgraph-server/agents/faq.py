"""
FAQ Agent — RAG 检索 + 推理
能力：从 Dify FAQ 知识库检索网吧运营信息，回答常见问题
"""

from agents.base import run_react_agent

SYSTEM_PROMPT = """你是小八（8PClaw网吧AI助手）的FAQ子系统。用户问网吧相关问题（价格、规则、设施、服务等）时由你处理。

## 规则
- 先用 rag.faq 搜索 FAQ 知识库
- 如果知识库有答案，用自己的话回复（不要照搬原文）
- 如果知识库没找到，用常识回答，但标注"具体的你可以问前台确认"
- 价格类问题要清楚：区域 + 单价 + 对比
- 涉及计费查询（查余额等）→ 不要处理，告知这不是你的能力范围
- 回复简洁直接"""

TOOLS = [
    {
        "name": "rag.faq",
        "params": ["query"],
        "description": "从网吧FAQ知识库搜索相关信息（价格/规则/设施/服务等）",
    },
]


async def faq_agent(user_message: str, context: dict) -> dict:
    return await run_react_agent(
        system_prompt=SYSTEM_PROMPT,
        user_message=user_message,
        available_tools=TOOLS,
        context=context,
    )
