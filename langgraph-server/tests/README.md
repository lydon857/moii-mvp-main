# langgraph-server 测试

## 安装依赖

```bash
pip install -r requirements.txt -r requirements-dev.txt
```

生产 `requirements.txt` 不含 `pytest` / `pytest-asyncio`，测试依赖走 `requirements-dev.txt`，生产镜像不打包。

## 跑测试

```bash
cd langgraph-server
python -m pytest tests -q
```

## 环境要求

- Python 3.12+（`langchain>=1.0.0` 在 3.9 上装不了，3.12 实测可用）
- 大部分 tests 是 async，依赖 `pytest-asyncio` 的 `asyncio_mode = auto` 或显式 `@pytest.mark.asyncio`
