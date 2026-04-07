"""MCP Server 配置"""

import os

# -- 下游服务地址 --
BILLING_API = os.getenv("BILLING_API", "http://localhost:8001")
MAINTENANCE_API = os.getenv("MAINTENANCE_API", "http://localhost:8002")
MENU_API = os.getenv("MENU_API", "http://localhost:8003")
MEMORY_API = os.getenv("MEMORY_API", "http://localhost:8004")
SHOPKEEPER_API = os.getenv("SHOPKEEPER_API", "http://localhost:8005")

# -- Dify 对话 API --
DIFY_API_URL = os.getenv("DIFY_API_URL", "http://localhost/v1")
DIFY_API_KEY = os.getenv("DIFY_API_KEY", "")

# -- MCP Server --
MCP_HOST = os.getenv("MCP_HOST", "0.0.0.0")
MCP_PORT = int(os.getenv("MCP_PORT", "8007"))
