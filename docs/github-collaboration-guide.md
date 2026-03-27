# 8claw MVP — GitHub 团队协同指南

> **版本:** v1.0 | **日期:** 2026-03-24 | **仓库:** `Michael00911/8claw-mvp`
>
> 面向首次使用 GitHub 协同的团队成员，从零讲解日常工作流。

---

## 一、当前仓库现状

```mermaid
flowchart TB
    subgraph 仓库["Michael00911/8claw-mvp (private)"]
        direction TB
        B["分支: main (唯一)"]
        I["Issue: 19 个 (18 open / 1 closed)"]
        L["Labels: W0-W4, P0-P2, feature, infra, bug..."]
        M["Milestones: W0-W4 共5个"]
        C["协作者: 4 人"]
    end

    subgraph 待完善["⚠️ 待完善"]
        X1["Issue 未分配 Assignee"]
        X2["没有分支保护规则"]
        X3["没有 PR 流程"]
        X4["W1-W4 的 Issue 未创建"]
        X5["Projects 看板未关联 Issue"]
    end

    仓库 --> 待完善

    style 待完善 fill:#ffa94d,color:#000
```

---

## 二、5 分钟理解 GitHub 协同核心概念

```mermaid
flowchart LR
    subgraph 概念["GitHub 核心概念"]
        A["Issue\n= 任务卡片"]
        B["Branch\n= 独立工作空间"]
        C["PR (Pull Request)\n= 代码审核"]
        D["Milestone\n= 阶段目标"]
        E["Projects\n= 看板视图"]
    end

    A -->|"开始做时\n创建分支"| B
    B -->|"做完后\n提交PR"| C
    C -->|"Review通过\n合并到main"| F["main 分支\n= 稳定代码"]
    A -->|"归属于"| D
    A -->|"显示在"| E

    style F fill:#69db7c,color:#000
```

**一句话总结：** Issue 记录要做什么 → Branch 上去做 → PR 让人 Review → 合并到 main。

---

## 三、立即要做的配置（产品 Leader 执行）

### 3.1 给现有 Issue 分配负责人

当前 19 个 Issue 都没有 Assignee，需要立即分配。以下命令可批量操作：

```bash
# === 肖仕华的 Issue ===
gh issue edit 1 --repo Michael00911/8claw-mvp --add-assignee Michael00911
gh issue edit 2 --repo Michael00911/8claw-mvp --add-assignee Michael00911
gh issue edit 4 --repo Michael00911/8claw-mvp --add-assignee Michael00911
gh issue edit 5 --repo Michael00911/8claw-mvp --add-assignee Michael00911

# === 邓晖的 Issue ===
gh issue edit 6 --repo Michael00911/8claw-mvp --add-assignee MouXiaoJun
gh issue edit 7 --repo Michael00911/8claw-mvp --add-assignee MouXiaoJun
gh issue edit 8 --repo Michael00911/8claw-mvp --add-assignee MouXiaoJun
gh issue edit 9 --repo Michael00911/8claw-mvp --add-assignee MouXiaoJun

# === 陈洪印的 Issue ===
gh issue edit 10 --repo Michael00911/8claw-mvp --add-assignee feiyu9090
gh issue edit 11 --repo Michael00911/8claw-mvp --add-assignee feiyu9090
gh issue edit 12 --repo Michael00911/8claw-mvp --add-assignee feiyu9090
gh issue edit 13 --repo Michael00911/8claw-mvp --add-assignee feiyu9090
gh issue edit 14 --repo Michael00911/8claw-mvp --add-assignee feiyu9090

# === 何建峰的 Issue ===
gh issue edit 15 --repo Michael00911/8claw-mvp --add-assignee asd4040
gh issue edit 16 --repo Michael00911/8claw-mvp --add-assignee asd4040
gh issue edit 17 --repo Michael00911/8claw-mvp --add-assignee asd4040
gh issue edit 18 --repo Michael00911/8claw-mvp --add-assignee asd4040

# === 产品组 ===
gh issue edit 19 --repo Michael00911/8claw-mvp --add-assignee Michael00911
```

> **注意：** 需要将 `<用户名>` 替换为实际的 GitHub 账号。当前仓库的 4 个协作者是：
> `Michael00911`, `MouXiaoJun`, `asd4040`, `feiyu9090`

### 3.2 设置分支保护规则

保护 `main` 分支，防止直接推送未经 Review 的代码：

```bash
# 通过 GitHub API 设置分支保护
gh api repos/Michael00911/8claw-mvp/branches/main/protection \
  --method PUT \
  --field required_pull_request_reviews='{"required_approving_review_count":1}' \
  --field enforce_admins=false \
  --field required_status_checks=null \
  --field restrictions=null
```

设置后的效果：
- ✅ 所有人必须通过 PR 才能合并到 main
- ✅ PR 至少需要 1 人 Approve
- ✅ 管理员不受限（方便紧急修复）

### 3.3 补充缺失的 Label

```bash
# 补充 W3 标签（当前缺失）
gh label create W3 --repo Michael00911/8claw-mvp \
  --color "D876E3" --description "Week 3 - 打磨测试"
```

---

## 四、日常协作工作流

### 4.1 完整流程图

```mermaid
flowchart TB
    A["1️⃣ 在看板找到\n自己的 Issue"] --> B["2️⃣ 创建分支\n(从 main 拉出)"]
    B --> C["3️⃣ 在分支上\n写代码 & 提交"]
    C --> D["4️⃣ 推送分支\n到 GitHub"]
    D --> E["5️⃣ 创建 PR\n关联 Issue"]
    E --> F["6️⃣ 等待 Review\n(至少1人Approve)"]
    F --> G{"Review\n通过?"}
    G -->|"通过 ✅"| H["7️⃣ 合并 PR\n到 main"]
    G -->|"需修改 ❌"| I["修改代码\n再次提交"]
    I --> F
    H --> J["8️⃣ Issue 自动关闭\n看板状态更新"]

    style A fill:#4dabf7,color:#fff
    style H fill:#69db7c,color:#000
    style J fill:#69db7c,color:#000
```

### 4.2 每一步的具体命令

#### 第 1 步：克隆仓库（只需做一次）

```bash
git clone git@github.com:Michael00911/8claw-mvp.git
cd 8claw-mvp
```

#### 第 2 步：开始一个任务 — 创建分支

**分支命名规范：** `<类型>/<issue编号>-<简短描述>`

```bash
# 先确保 main 是最新的
git checkout main
git pull origin main

# 创建并切换到新分支
git checkout -b feature/6-setup-dify-ollama
```

分支类型：

| 前缀 | 用途 | 例子 |
|------|------|------|
| `feature/` | 新功能 | `feature/7-dify-custom-tool` |
| `fix/` | Bug 修复 | `fix/23-intent-misroute` |
| `docs/` | 文档 | `docs/19-skill-prd` |
| `infra/` | 基础设施 | `infra/8-fastapi-scaffold` |

#### 第 3 步：写代码 & 提交

```bash
# 查看修改了哪些文件
git status

# 添加修改的文件（不要用 git add .，逐个添加）
git add mock-api/main.py
git add mock-api/dify-tools-openapi.json

# 提交，写清楚做了什么
git commit -m "feat(mock-api): 添加 balance_query 和 consume_records 接口

- 实现余额查询 /api/balance/{card_id}
- 实现消费记录 /api/consume/{card_id}
- 添加对应的 OpenAPI Schema

Closes #7"
```

**Commit 消息规范：**

```
<类型>(<范围>): <简短描述>

<详细说明（可选）>

Closes #<Issue编号>
```

| 类型 | 说明 |
|------|------|
| `feat` | 新功能 |
| `fix` | Bug 修复 |
| `docs` | 文档 |
| `refactor` | 重构 |
| `test` | 测试 |
| `chore` | 杂项（配置、脚本等） |

#### 第 4 步：推送分支

```bash
git push origin feature/6-setup-dify-ollama
```

#### 第 5 步：创建 PR（Pull Request）

```bash
gh pr create \
  --repo Michael00911/8claw-mvp \
  --title "feat: 本地跑通 Dify + Ollama 环境" \
  --body "$(cat <<'EOF'
## 关联 Issue
Closes #6

## 改动内容
- docker-compose.yaml 添加 Dify 全套服务
- 配置 Ollama qwen2.5:7b 模型
- 验证 Dify 对接 Ollama 对话正常

## 测试方式
1. `docker compose up -d`
2. 访问 http://localhost:80 进入 Dify
3. 配置 Ollama 模型，发送测试消息
EOF
)"
```

> **关键点：** PR 描述中写 `Closes #6`，合并后 Issue #6 会自动关闭。

#### 第 6 步：Code Review

**作为 Reviewer（审核人）：**
```bash
# 查看待审核的 PR
gh pr list --repo Michael00911/8claw-mvp

# 查看某个 PR 的变更
gh pr diff 1 --repo Michael00911/8claw-mvp

# 通过审核
gh pr review 1 --repo Michael00911/8claw-mvp --approve --body "LGTM，已验证"

# 请求修改
gh pr review 1 --repo Michael00911/8claw-mvp --request-changes --body "balance 字段应该用 Decimal 类型"
```

**Review 规范：**

| 谁 Review 谁 | 说明 |
|--------------|------|
| 邓晖的代码 → 陈洪印 Review | 互为 Backup |
| 陈洪印的代码 → 邓晖 Review | 互为 Backup |
| 何建峰的代码 → 邓晖 Review | Tech Lead 把关前端 |
| 新人的代码 → 何建峰 Review | 前辈带新人 |

#### 第 7 步：合并 PR

```bash
# Review 通过后，合并到 main
gh pr merge 1 --repo Michael00911/8claw-mvp --squash --delete-branch
```

- `--squash`：把分支上多次提交压缩成一条，保持 main 历史干净
- `--delete-branch`：合并后自动删除分支

#### 第 8 步：同步最新代码

```bash
# 合并后，所有人拉取最新 main
git checkout main
git pull origin main
```

---

## 五、Issue 管理规范

### 5.1 Issue 模板

创建新 Issue 时使用以下格式：

```markdown
## 任务
[一句话描述要做什么]

## 背景
[为什么要做这个]

## 技术方案
[怎么做，涉及哪些文件/模块]

## 完成标准
- [ ] [标准1]
- [ ] [标准2]
- [ ] [标准3]

## 协作
[需要谁配合]

## 目标日期
[截止时间]
```

### 5.2 Issue 生命周期

```mermaid
flowchart LR
    A["Open\n(新建)"] -->|"分配 Assignee\n开始做"| B["In Progress\n(进行中)"]
    B -->|"提交 PR\n等待 Review"| C["In Review\n(审核中)"]
    C -->|"PR 合并"| D["Done\n(已完成)"]
    C -->|"Review 不通过"| B

    style A fill:#4dabf7,color:#fff
    style B fill:#ffa94d,color:#000
    style C fill:#9775fa,color:#fff
    style D fill:#69db7c,color:#000
```

### 5.3 用命令行管理 Issue

```bash
# 查看自己的 Issue
gh issue list --repo Michael00911/8claw-mvp --assignee @me

# 查看某个阶段的 Issue
gh issue list --repo Michael00911/8claw-mvp --label W0

# 查看高优先级
gh issue list --repo Michael00911/8claw-mvp --label P0

# 创建新 Issue
gh issue create --repo Michael00911/8claw-mvp \
  --title "[W1][邓晖] 开发8圈计费 Custom Tool API" \
  --label "W1,P0,feature" \
  --milestone "W1 - 计费Skill端到端跑通" \
  --assignee MouXiaoJun \
  --body "$(cat <<'EOF'
## 任务
实现8圈计费系统的 Custom Tool API（先Mock，后对接真实API）。

## 完成标准
- [ ] balance_query 接口可用
- [ ] consume_records 接口可用
- [ ] package_query 接口可用
- [ ] Dify 能成功调用这 3 个工具
- [ ] 自动化测试通过

## 目标日期
4/1-4/3
EOF
)"

# 关闭 Issue（一般通过 PR 自动关闭）
gh issue close 6 --repo Michael00911/8claw-mvp --comment "已完成，见 PR #1"
```

---

## 六、Projects 看板使用

### 6.1 看板视图

GitHub Projects 提供看板视图，类似 Trello/飞书多维表格：

```mermaid
flowchart LR
    subgraph Board["Claw MVP Sprint Board"]
        subgraph Todo["📋 Todo"]
            I1["#12 无盘系统摸底"]
            I2["#13 硬件采购清单"]
        end
        subgraph InProgress["🔨 In Progress"]
            I3["#6 跑通Dify+Ollama"]
            I4["#7 验证Custom Tool"]
        end
        subgraph InReview["👀 In Review"]
            I5["#8 FastAPI脚手架"]
        end
        subgraph Done["✅ Done"]
            I6["#3 搭建看板"]
        end
    end

    style Todo fill:#4dabf7,color:#fff
    style InProgress fill:#ffa94d,color:#000
    style InReview fill:#9775fa,color:#fff
    style Done fill:#69db7c,color:#000
```

### 6.2 Projects 操作

在 GitHub 网页上操作更直观：

1. 进入仓库 → `Projects` 标签页
2. 打开 "Claw MVP Sprint Board"
3. 把 Issue 拖拽到对应列（Todo → In Progress → In Review → Done）

也可以用命令行给 Issue 添加到 Project：
```bash
# 列出项目
gh project list --owner Michael00911

# 将 Issue 添加到项目（需要 project number）
gh project item-add <PROJECT_NUMBER> --owner Michael00911 \
  --url https://github.com/Michael00911/8claw-mvp/issues/6
```

### 6.3 看板使用规范

| 列 | 含义 | 谁移动 |
|------|------|--------|
| **Todo** | 待开始 | 产品 Leader 创建时放入 |
| **In Progress** | 正在做 | 开发者开始做时移入 |
| **In Review** | 等待审核 | 开发者提 PR 后移入 |
| **Done** | 已完成 | PR 合并后自动移入 |

---

## 七、多人协作防冲突指南

### 7.1 避免冲突的原则

```mermaid
flowchart TB
    A["原则1\n一个人一个分支"] --> D["减少冲突"]
    B["原则2\n频繁 pull main"] --> D
    C["原则3\n小步提交，不攒大PR"] --> D
    E["原则4\n不同模块不同人"] --> D

    style D fill:#69db7c,color:#000
```

### 7.2 文件分工（避免同时改同一个文件）

| 文件/目录 | Owner | 其他人修改需沟通 |
|-----------|-------|----------------|
| `mock-api/main.py` | 邓晖 | 陈洪印 |
| `mock-api/dify-tools-openapi.json` | 邓晖 | 陈洪印 |
| `dify/dsl/*.yml` | 陈洪印 | 邓晖 |
| `knowledge-base/**` | 陈洪印 | 产品组 |
| `docker-compose.yaml` | 新人 | 邓晖 |
| `docs/**` | 所有人 | 无需沟通 |
| LobeChat 相关 | 何建峰 | 邓晖 |

### 7.3 遇到冲突怎么办

```bash
# 场景：你的 PR 提示有冲突

# 1. 先更新本地 main
git checkout main
git pull origin main

# 2. 回到你的分支，合并 main
git checkout feature/7-dify-custom-tool
git merge main

# 3. 如果提示冲突，打开冲突文件，手动解决
#    冲突标记长这样：
#    <<<<<<< HEAD (你的改动)
#    ...
#    =======
#    ... (main 上别人的改动)
#    >>>>>>> main

# 4. 解决完后
git add <冲突文件>
git commit -m "merge: 解决与 main 的冲突"
git push origin feature/7-dify-custom-tool

# PR 会自动更新，冲突解除
```

---

## 八、每日/每周协作节奏

### 8.1 每日流程

```mermaid
flowchart LR
    A["9:30\n站会"] --> B["领任务\n移到 In Progress"]
    B --> C["写代码\n在自己分支上"]
    C --> D["17:30\n提交 & push"]
    D --> E["18:00\n提 PR 或\n更新 Issue 进度"]

    style A fill:#4dabf7,color:#fff
    style E fill:#69db7c,color:#000
```

### 8.2 每周流程

```mermaid
flowchart TB
    MON["周一\n需求对齐会\n- 创建本周 Issue\n- 分配 Assignee"] --> WED["周三\n中间检查\n- 看板更新\n- 阻塞项处理"]
    WED --> FRI["周五\n全员 Demo\n- 合并本周 PR\n- 关闭完成的 Issue\n- 创建下周 Issue"]
    FRI --> MON2["下周一\n..."]

    style MON fill:#4dabf7,color:#fff
    style WED fill:#ffa94d,color:#000
    style FRI fill:#69db7c,color:#000
```

### 8.3 Issue 更新规范

每天下班前在 Issue 中 comment 进度：

```markdown
### 进度更新 (3/25)
- ✅ docker-compose.yaml 配置完成
- ✅ Dify 启动成功
- 🔄 Ollama 模型下载中（7GB，预计明天上午完成）
- ⬜ Dify 对接 Ollama（明天）
```

---

## 九、常用命令速查卡

### Issue 操作

```bash
# 查看所有 Issue
gh issue list --repo Michael00911/8claw-mvp

# 查看我的 Issue
gh issue list --repo Michael00911/8claw-mvp --assignee @me

# 按标签筛选
gh issue list --repo Michael00911/8claw-mvp --label "P0,W0"

# 查看 Issue 详情
gh issue view 6 --repo Michael00911/8claw-mvp

# 创建 Issue
gh issue create --repo Michael00911/8claw-mvp --title "..." --label "..." --assignee "..."

# 关闭 Issue
gh issue close 6 --repo Michael00911/8claw-mvp

# 添加评论
gh issue comment 6 --repo Michael00911/8claw-mvp --body "进度更新..."
```

### 分支 & PR 操作

```bash
# 创建分支
git checkout -b feature/6-setup-dify

# 推送分支
git push origin feature/6-setup-dify

# 创建 PR
gh pr create --repo Michael00911/8claw-mvp --title "..." --body "..."

# 查看 PR 列表
gh pr list --repo Michael00911/8claw-mvp

# 查看 PR 变更
gh pr diff 1 --repo Michael00911/8claw-mvp

# Review PR
gh pr review 1 --repo Michael00911/8claw-mvp --approve
gh pr review 1 --repo Michael00911/8claw-mvp --request-changes --body "..."

# 合并 PR
gh pr merge 1 --repo Michael00911/8claw-mvp --squash --delete-branch
```

### Git 常用操作

```bash
# 查看状态
git status

# 查看改动
git diff

# 添加文件
git add <文件名>

# 提交
git commit -m "feat: 描述"

# 拉取最新
git pull origin main

# 切换分支
git checkout main
git checkout feature/xxx

# 查看所有分支
git branch -a

# 删除本地分支（合并后清理）
git branch -d feature/xxx
```

---

## 十、团队成员 GitHub 账号对应

> ⚠️ 请补充完整后分发给团队。

| 姓名 | 角色 | GitHub 用户名 | 备注 |
|------|------|--------------|------|
| 肖仕华 | 项目负责人 | `Michael00911` | 仓库 Owner |
| 邓晖 | Tech Lead | `MouXiaoJun` | |
| 何建峰 | 前端 | `asd4040` | |
| 陈洪印 | 业务 | `feiyu9090` | |
| 新人 | DevOps | 待到岗 | |

---

## 附录：GitHub 网页端操作图解

对于不习惯命令行的同事，以下操作在 GitHub 网页上也能完成：

| 操作 | 网页路径 |
|------|----------|
| 查看 Issue | 仓库页面 → `Issues` 标签页 |
| 创建 Issue | `Issues` → `New issue` 按钮 |
| 查看看板 | 仓库页面 → `Projects` 标签页 |
| 查看 PR | 仓库页面 → `Pull requests` 标签页 |
| Review PR | 打开 PR → `Files changed` → 点行号添加评论 → `Review changes` |
| 合并 PR | PR 页面底部 → `Squash and merge` 按钮 |
| 分配 Assignee | Issue/PR 右侧 → `Assignees` → 选择人 |
| 添加 Label | Issue/PR 右侧 → `Labels` → 选择标签 |
| 设置 Milestone | Issue/PR 右侧 → `Milestone` → 选择里程碑 |
