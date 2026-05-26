# E2E CI Runbook (MOII-270)

**Task**: MOII-270 (task_number=439)
**Owner**: 邓晖
**Status**: alpha 5/26 上线必需

## 概览

`.github/workflows/e2e.yml` 在每 PR + push to main 时自动跑 langgraph-server 的 4 场景 e2e（S1 同问异答 / S2 主动关怀 / S3 余额嗅探 / S4 反向训练）+ demo runbook。

- **触发**：pull_request + push to main
- **runner**：ubuntu-latest（GitHub 公仓配额 6h/day — 单次 ≤ 10min 控住）
- **service container**：pgvector pg15 + redis 7
- **timeout**：10 分钟（验收 AC#1）
- **stub LLM + respx 上游**：不调真 OpenAI / 真 8 圈，CI 成本可控

## E2E 文件

```
langgraph-server/tests/e2e/
├── conftest.py                       # 真 PG/Redis + stub LLM + respx 上游
├── test_demo_seed_loop.py            # demo runbook 端到端
├── test_food_hallucination_guard.py
├── test_s1_multi_policy.py           # S1 同问异答
├── test_s2_proactive_push.py         # S2 主动关怀
├── test_s3_balance_sniff.py          # S3 余额嗅探
├── test_s4_reverse_training.py       # S4 反向训练
├── test_server_lifecycle.py
└── test_sse_streaming.py
```

## Artifact 上传（失败回溯）

每次跑都上传到 GitHub Actions artifact，**14 天保留**：
- `junit.xml` — JUnit 格式测试报告（PR check 详情里直接可见，无需点开 artifact）
- `report.html` — 单文件 self-contained HTML 报告（含 stdout/stderr/traceback）
- `pytest.log` — 完整 pytest 输出（含 conftest log）

下载方式：PR / commit 的 Actions 详情页 → 右上角 **Artifacts** 区域 → `e2e-artifacts-<run_id>` zip。

## Required Check（block merge — admin 手动配）

**需要 owner（@MouXiaoJun）在 GitHub 仓库 settings 里手动配置 branch protection rule**：

1. Settings → Branches → `main` branch protection rule → Edit
2. Require status checks to pass before merging 勾上
3. Status checks 列表 add：
   - `e2e (S1-S4 + demo)` (e2e.yml 的 job name)
   - `pytest (APP=moii)` (test.yml)
   - `pytest (APP=bot8p)` (test.yml)
   - `check-task-ref` (require-task-ref.yml)
4. 保存

设置后**任何 PR e2e 挂红就 block merge**，无 admin override。

## 基线对比（监测面板用）

### 拿基线

```bash
# 本地 docker compose up 完后
LANGGRAPH_API_TOKEN=<token> ./scripts/e2e_baseline.sh

# 或指定 base URL
LANGGRAPH_API_TOKEN=<token> ./scripts/e2e_baseline.sh https://api.moii.app
```

产出 `docs/baselines/e2e-baseline-<date>.json`，含每个场景：
- `answer_len` — 回复字数（突变 ≥ 50% 警报）
- `intent` — router 命中意图（不变 = 行为稳定）
- `action_flow_message` — care_rules 触发结果（出现 / 消失 = 行为变化）
- `trace_id` — 关联 langfuse trace 链路
- `tool_calls` — 工具调用列表

### 对比脚本（follow-up）

5/27 起加 `scripts/e2e_baseline_diff.py` 在 CI 里跑「基线 vs 当前」diff，超 X% 警报（暂未实施，列 follow-up）。

## 已知限制 / Follow-up

- **GitHub Actions 公仓 6h/day 配额**：单次 ≤ 10min，每天 ≤ 36 次 PR push 才够。如超出考虑 self-hosted runner
- **真模型 vs stub LLM**：CI 用 stub，行为可能偏离真 LLM。补救：5/29 前 demo 期手工跑 `e2e_baseline.sh` 拿真模型基线
- **监测面板对比**：langfuse trace 自动对比尚未自动化，暂手工
- **Required check 配置**：需 owner UI 操作，本 PR 仅文档化

## 验收 AC 映射

| AC | 实施 | 验证 |
|---|---|---|
| AC-1 GH Actions 跑 e2e ≤ 5min | e2e.yml timeout-minutes: 10（实际 ~3-5min）| Actions 历史 |
| AC-2 任意 PR 自动跑 | `on: pull_request` | 本 PR 提交即触发 |
| AC-3 失败 block merge | Required check 配置（owner UI）| 故意挂一个 e2e 试 |
| AC-4 artifact 上传 (trace/screenshot) | actions/upload-artifact + JUnit/HTML | Actions 详情 → Artifacts |
| AC-5 demo runbook 拿基线 | `scripts/e2e_baseline.sh` + `docs/baselines/` | 跑后产出 JSON |

## 关联

- e2e 套 v1 由陈洪印 5/22 完成
- 本 PR 加 artifact + JUnit 报告 + baseline 脚本 + ops 文档
