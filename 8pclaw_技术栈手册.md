# 8pclaw V1.0 技术栈手册

> **一句话概括**：基于 Dify + Ollama + 开源工具链，8 人团队 5 周交付电竞馆 AI 助手（用户端 + 店长端）。
>
> 版本：V1.0 | 更新日期：2026-03-27

---

## 一、架构总览

```
玩家说话 → FunASR 转文字 → GPTCache 查缓存 → Dify Agent 路由
  → Ollama 本地推理（或云端 fallback）→ RAG 检索知识库
  → 返回结果 → ChatTTS 语音播放 → Langfuse 记录全链路 → 店长端看数据
```

---

## 二、技术栈详解

### 🧠 AI 大脑层

#### 1. Dify（134k stars）
- **是什么**：开源 Agent 编排平台，可视化配置 Agent / Workflow / Tool / RAG
- **我们怎么用**：配置 6 个 Agent（1 个路由 + 5 个子 Agent：计费查询、故障报障、游戏推荐、点餐、场馆咨询），所有 Prompt、工作流、知识库都在 Dify 里管理
- **为什么选它**：最成熟的开源 Agent 平台，Docker 自部署，中文社区活跃，不写代码就能调整 AI 行为
- **替代方案**：FastGPT（27k stars）、MaxKB（20k stars，企业客服专用）
- **官网**：https://dify.ai
- **仓库**：https://github.com/langgenius/dify

#### 2. Ollama + Qwen2.5-7B
- **是什么**：Ollama 是本地大模型运行引擎，Qwen2.5-7B 是阿里通义千问开源模型
- **我们怎么用**：每家电竞馆的本地服务器上跑 Ollama，加载 Qwen2.5-7B 模型，所有 AI 推理在内网完成，不依赖外网
- **为什么选它**：内网直连，响应快（秒级），不产生 API 费用，数据不出电竞馆
- **推荐参数**：temperature=0.3, top_p=0.85, max_tokens=256
- **硬件要求**：GPU 16GB+ 显存（推荐 RTX 3090/4090 24GB）
- **官网**：https://ollama.com
- **仓库**：https://github.com/ollama/ollama

#### 3. 通义千问 API / DeepSeek API（云端 fallback）
- **是什么**：云端大模型 API 服务
- **我们怎么用**：Dify 模型管理中配置为 fallback，当本地 Ollama 过载或故障时自动切换到云端，保证 AI 服务不中断
- **为什么选它**：中文能力强，价格合理，作为应急兜底
- **官网**：https://dashscope.aliyun.com （通义千问）/ https://platform.deepseek.com （DeepSeek）

---

### 🎯 用户接入层

#### 4. Qt + WebUI 桌面客户端
- **是什么**：Qt 原生客户端壳 + 内嵌 Dify WebApp
- **我们怎么用**：玩家 PC 上安装桌面客户端，系统托盘常驻 + 快捷键呼出聊天气泡，嵌入定制版 webapp-conversation（电竞黑金主题），不用切出游戏就能和 AI 对话
- **核心功能**：系统托盘、快捷键唤醒、聊天气泡、快捷操作栏、主动推送通知（余额不足/订单完成/即将到期）
- **负责人**：刘洋（C++ 客户端）
- **官网**：https://www.qt.io

#### 5. webapp-conversation（Dify WebApp）
- **是什么**：Dify 官方开源的对话式 Web 应用前端
- **我们怎么用**：何建峰做品牌定制（电竞黑金主题、8pclaw Logo、自定义欢迎语），嵌入桌面客户端中作为聊天界面
- **技术栈**：Next.js 15 + Tailwind CSS + TypeScript
- **仓库**：https://github.com/langgenius/webapp-conversation

#### 6. NapCatQQ（8k stars）
- **是什么**：基于最新 NTQQ 协议的 QQ 机器人框架
- **我们怎么用**：对接 Dify API，玩家在 QQ 群里 @机器人就能查余额、报故障、点餐
- **负责人**：何建峰
- **仓库**：https://github.com/NapNeko/NapCatQQ

#### 7. chatgpt-on-wechat（42k stars）
- **是什么**：支持多平台（微信/QQ/钉钉）的聊天机器人框架，原生支持 Dify 后端
- **我们怎么用**：配置 Dify 作为后端，微信扫码加好友即可使用 AI 服务。支持私聊和群聊
- **为什么选它**：原生支持 Dify，多平台一套代码
- **替代方案**：AstrBot
- **仓库**：https://github.com/zhayujie/chatgpt-on-wechat

---

### 🎤 语音交互层

#### 8. FunASR（15k stars）
- **是什么**：阿里开源语音识别引擎，支持流式识别
- **我们怎么用**：玩家按住说话 → FunASR 实时转文字 → 发送给 Dify。本地部署，支持 VAD（语音活动检测），电竞馆嘈杂环境也能准确隔离人声
- **为什么选它**：中文识别准确率高，支持流式，VAD 适合嘈杂环境
- **替代方案**：whisper.cpp
- **负责人**：陈雪松
- **仓库**：https://github.com/modelscope/FunASR

#### 9. ChatTTS（39k stars）
- **是什么**：中文对话式文本转语音引擎，100k+ 小时对话数据训练
- **我们怎么用**：AI 回复的文字通过 ChatTTS 转成自然语音，通过玩家耳机播报。语气自然像真人聊天，不是机械朗读
- **为什么选它**：中文对话语气最自然，本地部署
- **替代方案**：Qwen3-TTS
- **仓库**：https://github.com/2noise/ChatTTS

---

### 📚 知识库 & 缓存层

#### 10. Dify 内置 RAG + BGE-M3
- **是什么**：Dify 自带的检索增强生成系统 + BGE-M3 中文向量模型
- **我们怎么用**：
  - 把收费标准、WiFi 密码、游戏列表、餐饮菜单等录入 Dify 知识库
  - 用 BGE-M3 替换默认 embedding（中文效果更好）
  - 启用混合检索（BM25 关键词 + 向量语义双路）
  - 配合 reranker 提升检索精度
- **知识库格式**：统一 QA-pair 格式，Q 中预埋同义词/俗称
- **V2 升级方向**：RAGFlow（76k stars，文档解析最强）
- **BGE-M3 仓库**：https://huggingface.co/BAAI/bge-m3

#### 11. GPTCache（8k stars）
- **是什么**：LLM 语义缓存框架
- **我们怎么用**："余额多少"和"我还剩多少钱"是同一个意思，GPTCache 识别语义相似的问题后直接返回缓存结果，不再跑 GPU 推理，减轻 50-70% 负载
- **为什么选它**：对高频重复问题场景效果显著（电竞馆场景大量重复咨询）
- **替代方案**：LiteLLM
- **负责人**：邓晖
- **仓库**：https://github.com/zilliztech/GPTCache

#### 12. Weaviate / Qdrant（向量数据库）
- **是什么**：存储知识库文本 embedding 向量的数据库
- **我们怎么用**：Dify Docker Compose 自带，存储 RAG 的向量索引，支撑语义检索
- **不需要额外配置**：Dify 安装后即用

#### 13. PostgreSQL
- **是什么**：关系型数据库
- **我们怎么用**：Dify 自带，同时给 Custom Tool API（8 圈计费、菜单、无盘系统）存储业务数据
- **不需要额外安装**：Dify Docker Compose 包含

---

### 🔤 中文 NLP 工具链

#### 14. jieba（35k stars）
- **是什么**：中文分词工具
- **我们怎么用**：
  - 构建自定义词典 `userdict.txt`，包含所有游戏名、俗称、设备型号
  - RAG 预处理时加载自定义词典，避免"绝地求生"被切成"绝地/求生"
  - 用于意图增强和知识库检索优化
- **自定义词典示例**：
  ```
  绝地求生 5 game
  PUBG 5 game
  吃鸡 5 game
  英雄联盟 5 game
  LOL 5 game
  RTX3090 5 device
  ```
- **替代方案**：pkuseg
- **负责人**：陈洪印
- **仓库**：https://github.com/fxsjy/jieba

#### 15. SnowNLP（7k stars）
- **是什么**：中文情感分析库
- **我们怎么用**：分析玩家对话中的满意度倾向（正面/负面），输出评分数据到店长端"会员洞察"模块，帮店长发现哪些环节服务体验差
- **负责人**：吴自云（集成到店长端后台）
- **仓库**：https://github.com/isnowfy/snownlp

#### 16. JioNLP
- **是什么**：中文文本清洗工具
- **我们怎么用**：RAG 预处理阶段，去除特殊字符、标准化标点、提取关键信息
- **仓库**：https://github.com/dongrixinyu/JioNLP

---

### 🏪 店长端管理层

#### 17. vue-pure-admin（17k stars）
- **是什么**：开箱即用的 Vue3 管理后台模板
- **我们怎么用**：作为店长端 Web 后台的框架骨架，自带权限系统（店长全权限/网管受限）、菜单路由、暗色模式，快速搭建管理界面
- **为什么选它**：Vue3 + TypeScript，权限系统成熟，暗色模式开箱即用
- **替代方案**：Ant Design Pro
- **负责人**：吴自云 + 庞杰
- **仓库**：https://github.com/pure-admin/vue-pure-admin

#### 18. Naive UI（16k stars）
- **是什么**：Vue3 原生 UI 组件库
- **我们怎么用**：店长端表单、表格、弹窗、标签页等交互组件全部用 Naive UI，保持统一视觉风格
- **为什么选它**：Vue3 原生，TypeScript 支持好，组件丰富
- **替代方案**：Element Plus
- **官网**：https://www.naiveui.com
- **仓库**：https://github.com/tusen-ai/naive-ui

#### 19. ECharts（64k stars）
- **是什么**：Apache 开源数据可视化库
- **我们怎么用**：店长端经营看板的所有图表——营收趋势折线图、上座率面积图、设备状态饼图、高频问题柱状图、游戏偏好雷达图
- **官网**：https://echarts.apache.org
- **仓库**：https://github.com/apache/echarts

#### 20. dompdf（12k stars）
- **是什么**：PHP 原生 HTML-to-PDF 生成器
- **我们怎么用**：AI 交班报告和日报/周报生成 PDF 文件，店长一键下载打印
- **为什么选它**：PHP 原生，无需额外系统依赖（如 wkhtmltopdf 需要安装 headless browser）
- **替代方案**：wkhtmltopdf
- **仓库**：https://github.com/dompdf/dompdf

---

### 📊 监控 & 质量保障层

#### 21. Langfuse（24k stars）
- **是什么**：LLM 全链路可观测平台，Dify 原生集成
- **我们怎么用**：
  - **开发阶段**：追踪每次对话的 token 用量、延迟、工具调用链路、模型选择
  - **生产阶段**：店长端"对话质量管理"模块的数据源，差评对话可回放
  - **AI 交班报告**：Langfuse 数据汇总，生成班次 AI 处理量统计
- **为什么选它**：Dify 原生集成，一键开启，不需要额外开发
- **替代方案**：Uptime Kuma（仅做服务存活监控）
- **负责人**：邓晖
- **官网**：https://langfuse.com
- **仓库**：https://github.com/langfuse/langfuse

#### 22. promptfoo（5k stars）+ dify-promptfoo
- **是什么**：自动化 Prompt 评估框架 + Dify 专用插件
- **我们怎么用**：
  - 为每个 Agent 定义 20+ 条测试用例（输入 → 期望输出）
  - 每次 Prompt 修改后自动跑回归测试，确保不翻车
  - YAML 格式定义用例，CI 集成
- **测试用例示例**：
  ```yaml
  tests:
    - vars: { query: "我还剩多少钱" }
      assert:
        - type: contains
          value: "余额"
    - vars: { query: "电脑卡了" }
      assert:
        - type: contains-any
          value: ["报障", "重启", "网管"]
  ```
- **负责人**：陈洪印 + 测试组
- **仓库**：https://github.com/promptfoo/promptfoo

#### 23. deepeval（4k stars）
- **是什么**：LLM 评估指标框架
- **我们怎么用**：线上对话质量持续监控，14 项评估指标包括：幻觉检测、回答相关性、上下文利用率
- **仓库**：https://github.com/confident-ai/deepeval

#### 24. ragas（8k stars）
- **是什么**：RAG 专项评估框架
- **我们怎么用**：评估知识库检索效果——检索准确率、回答忠实度、上下文精度，指导调优分段策略/Top-K/reranker 参数
- **仓库**：https://github.com/explodinggradients/ragas

---

### 📖 知识库数据源

#### 25. Steam Games Dataset（Kaggle）
- **是什么**：120k+ Steam 游戏数据集，含名称、分类、评分、系统配置要求
- **我们怎么用**：从中筛选本电竞馆已安装的游戏（约 200-500 款），按 QA-pair 格式整理后导入 Dify 知识库
- **格式**：CSV，可直接用 Python 处理

#### 26. RAWG API（50 万+ 游戏）
- **是什么**：免费游戏元数据 API
- **我们怎么用**：补充 Steam Dataset 没有的游戏数据，获取截图、评分、热度排序
- **官网**：https://rawg.io/apidocs

#### 27. FunNLP 中文缩写词典
- **是什么**：2.3k+ 中文缩写到全称的映射表
- **我们怎么用**：生成游戏别名同义词表（"吃鸡→绝地求生"、"LOL→英雄联盟"），导入 jieba 自定义词典和知识库
- **仓库**：https://github.com/fighting41love/funNLP

#### 28. iFixit API + PCGamingWiki
- **是什么**：iFixit 是开源硬件维修指南，PCGamingWiki 是游戏故障排查百科
- **我们怎么用**：
  - iFixit：覆盖显示器/键鼠/耳机等外设故障排查步骤，导入知识库辅助故障报障 Agent
  - PCGamingWiki：游戏闪退/掉帧/不兼容等常见问题修复方案
- **官网**：https://www.ifixit.com / https://www.pcgamingwiki.com

---

### 🔧 Prompt 工程

#### 29. LangGPT（6.5k stars）
- **是什么**：结构化 Prompt 模板框架
- **我们怎么用**：所有 Dify Agent 的 Prompt 统一采用 LangGPT 格式（Role → Profile → Skills → Rules → Workflow → Init），确保团队协作一致性
- **Prompt 模板**：
  ```
  # Role: [角色名称]
  ## Profile
  - author: 8pclaw
  - version: 1.0
  ## Skills / Rules / Workflow / Init
  ```
- **负责人**：陈洪印编写，肖仕华审核
- **仓库**：https://github.com/EmbraceAGI/LangGPT

---

### 🐳 部署 & 基础设施

#### 30. Docker Compose
- **我们怎么用**：一键部署全部组件到每家电竞馆的本地服务器：Dify + Ollama + Custom Tool API + Langfuse + FunASR + ChatTTS + PostgreSQL + Weaviate
- **部署模式**：每店一台本地服务器，内网直连 8 圈/无盘系统，免去内网穿透
- **负责人**：陈雪松

#### 31. 本地服务器推荐配置

| 项目 | 最低要求 | 推荐配置 |
|------|----------|----------|
| GPU | 16GB 显存 | RTX 4090 / RTX 3090 24GB |
| CPU | 8 核 | 12 核+ |
| 内存 | 16GB | 32GB |
| 硬盘 | 100GB SSD | 256GB SSD |
| 系统 | Ubuntu 22.04 LTS | Ubuntu 22.04 LTS |
| 网络 | 内网千兆 + 可访问外网 | 同左 |

---

## 三、技术栈一览表（快速查阅）

| # | 工具 | Stars | 用途 | 层级 |
|---|------|-------|------|------|
| 1 | Dify | 134k | Agent 编排平台 | AI 大脑 |
| 2 | Ollama + Qwen2.5-7B | — | 本地推理引擎 | AI 大脑 |
| 3 | 通义千问/DeepSeek API | — | 云端模型 fallback | AI 大脑 |
| 4 | Qt + WebUI | — | 桌面客户端 | 用户接入 |
| 5 | webapp-conversation | — | 聊天界面 WebApp | 用户接入 |
| 6 | NapCatQQ | 8k | QQ 机器人 | 用户接入 |
| 7 | chatgpt-on-wechat | 42k | 微信机器人 | 用户接入 |
| 8 | FunASR | 15k | 语音识别（STT） | 语音交互 |
| 9 | ChatTTS | 39k | 语音合成（TTS） | 语音交互 |
| 10 | BGE-M3 | — | 中文向量 embedding | 知识库 |
| 11 | GPTCache | 8k | 语义缓存 | 知识库 |
| 12 | jieba | 35k | 中文分词 | NLP 工具 |
| 13 | SnowNLP | 7k | 情感分析 | NLP 工具 |
| 14 | JioNLP | — | 文本清洗 | NLP 工具 |
| 15 | vue-pure-admin | 17k | 店长端框架 | 店长端 |
| 16 | Naive UI | 16k | Vue3 组件库 | 店长端 |
| 17 | ECharts | 64k | 数据可视化 | 店长端 |
| 18 | dompdf | 12k | PDF 报表导出 | 店长端 |
| 19 | Langfuse | 24k | LLM 监控 | 监控 |
| 20 | promptfoo | 5k | Prompt 回归测试 | 质量保障 |
| 21 | deepeval | 4k | LLM 评估 | 质量保障 |
| 22 | ragas | 8k | RAG 评估 | 质量保障 |
| 23 | LangGPT | 6.5k | Prompt 模板 | Prompt 工程 |
| 24 | Steam Dataset | — | 游戏数据 | 数据源 |
| 25 | RAWG API | — | 游戏元数据 | 数据源 |
| 26 | FunNLP | — | 中文缩写词典 | 数据源 |
| 27 | iFixit / PCGamingWiki | — | 故障排查知识 | 数据源 |

---

*8pclaw = 电竞馆专属 AI 助手（用户端 + 店长端）。不造轮子，用最成熟的开源方案快速交付。*
