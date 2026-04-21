"""
agents 包 — 已迁移至 skill_loader + skills/ 目录。
各意图的 system prompt、tool list 现在从 skills/{intent}/ 动态加载。
"""

from engine.skill_loader import run_skill_agent, list_skills

__all__ = ["run_skill_agent", "list_skills"]
