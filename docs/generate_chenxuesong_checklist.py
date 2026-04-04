#!/usr/bin/env python3
"""生成陈雪松交付清单Word文档"""

from docx import Document
from docx.shared import Pt, Cm, RGBColor, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn

doc = Document()

# ---- 页面设置 ----
section = doc.sections[0]
section.top_margin = Cm(2.5)
section.bottom_margin = Cm(2.5)
section.left_margin = Cm(2.5)
section.right_margin = Cm(2.5)

# ---- 全局字体默认 ----
style = doc.styles['Normal']
font = style.font
font.name = '微软雅黑'
font.size = Pt(10.5)
style.element.rPr.rFonts.set(qn('w:eastAsia'), '微软雅黑')

# ---- 标题 ----
title = doc.add_heading('陈雪松交付清单 — 文档 / API / 知识库', level=0)
title.alignment = WD_ALIGN_PARAGRAPH.CENTER

# 副标题信息
meta = doc.add_paragraph()
meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
run = meta.add_run('项目：MOII V1.0 电竞馆AI助手  |  版本：V3.2  |  日期：2026年4月3日')
run.font.size = Pt(10)
run.font.color.rgb = RGBColor(0x66, 0x66, 0x66)

meta2 = doc.add_paragraph()
meta2.alignment = WD_ALIGN_PARAGRAPH.CENTER
run2 = meta2.add_run('角色：知识库+API组  |  原则：我方自主完成，8圈仅提供必要API文档')
run2.font.size = Pt(10)
run2.font.color.rgb = RGBColor(0x66, 0x66, 0x66)

doc.add_paragraph('')  # 空行


def add_table(doc, headers, rows, col_widths=None):
    """添加表格"""
    table = doc.add_table(rows=1 + len(rows), cols=len(headers), style='Light Grid Accent 1')
    table.alignment = WD_TABLE_ALIGNMENT.CENTER

    # 表头
    for i, h in enumerate(headers):
        cell = table.rows[0].cells[i]
        cell.text = h
        for p in cell.paragraphs:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            for run in p.runs:
                run.bold = True
                run.font.size = Pt(9)

    # 数据行
    for r_idx, row in enumerate(rows):
        for c_idx, val in enumerate(row):
            cell = table.rows[r_idx + 1].cells[c_idx]
            cell.text = str(val)
            for p in cell.paragraphs:
                for run in p.runs:
                    run.font.size = Pt(9)

    # 列宽
    if col_widths:
        for row in table.rows:
            for i, w in enumerate(col_widths):
                row.cells[i].width = Cm(w)

    return table


# ============================================================
# 一、Custom Tool API
# ============================================================
doc.add_heading('一、Custom Tool API（FastAPI HTTP接口）', level=1)
doc.add_paragraph('陈雪松负责用FastAPI编写HTTP接口，对接8圈计费系统和菜单系统数据。所有接口需提供OpenAPI schema供Dify Custom Tool注册。')

# A. 计费API
doc.add_heading('A. 8圈计费 API（P0，W1交付）', level=2)

add_table(doc,
    ['#', '接口', '功能说明', '对话触发示例', '交付状态'],
    [
        ['1', '余额查询', '查可用余额、卡类型、卡状态', '"我还剩多少钱"', '☐ 未完成'],
        ['2', '消费记录', '查近期消费明细（时间、金额、类型）', '"最近花了多少"', '☐ 未完成'],
        ['3', '套餐查询', '查当前套餐、剩余时长、到期时间', '"我的套餐还有多久"', '☐ 未完成'],
        ['4', '座位状态（仅店长端）', '查某座位当前上机用户、在线时长', '店长"3号机谁在用"', '☐ 未完成'],
    ],
    col_widths=[0.8, 2.5, 4.5, 3.5, 2]
)

doc.add_paragraph('')

# B. 菜单API
doc.add_heading('B. 商品/菜单 API（P0，W1交付）', level=2)

add_table(doc,
    ['#', '接口', '功能说明', '对话触发示例', '交付状态'],
    [
        ['5', '商品列表查询', '按分类返回商品名+价格+图片', '"有什么喝的""零食菜单"', '☐ 未完成'],
        ['6', '热销排行', '近7天销量TOP排行', '"推荐点什么"', '☐ 未完成'],
        ['7', '库存状态', '某商品是否有货', '"还有红牛吗"', '☐ 未完成'],
        ['8', '餐饮订单查询', '今日/近期订单数量及金额统计', '店长"今天餐饮订单多少"', '☐ 未完成'],
    ],
    col_widths=[0.8, 2.8, 4.2, 3.5, 2]
)

doc.add_paragraph('')

# C. 店长端经营数据API
doc.add_heading('C. 店长端经营数据 API（P0，W2交付）', level=2)

add_table(doc,
    ['#', '接口', '功能说明', '对话触发示例', '交付状态'],
    [
        ['9', '上座率/在线数', '全店在线人数、空位数、上座率', '店长"现在上座率多少"', '☐ 未完成'],
        ['10', '营收数据', '日/周/月营收、充值金额、退款', '店长"今天营收多少"', '☐ 未完成'],
        ['11', '会员数据', '会员总数、新增数、充值排行', '店长"本周新增会员"', '☐ 未完成'],
        ['12', '交班数据汇总', '当班营收/充值/退款/异常汇总', '店长"生成交班报告"', '☐ 未完成'],
    ],
    col_widths=[0.8, 2.8, 4.2, 3.5, 2]
)

doc.add_paragraph('')

# D. 店长端配置管理API
doc.add_heading('D. 店长端配置管理 API（P0，W3交付）', level=2)

add_table(doc,
    ['#', '接口', '功能说明', '对话触发示例', '交付状态'],
    [
        ['13', '计费规则查询/修改', '查价格表、修改区域价格', '店长"把VIP包间改15元/小时"', '☐ 未完成'],
        ['14', '活动管理（增删改查）', '创建/下架/查询门店活动', '店长"新增活动：周三充100送20"', '☐ 未完成'],
        ['15', '配置数据修改+推送', '区域价格/通宵场时间，变更推送收银端', '店长"修改普通区价格为5元"', '☐ 未完成'],
    ],
    col_widths=[0.8, 3.2, 4.2, 3.5, 2]
)

doc.add_paragraph('')

# API 技术要求
doc.add_heading('API 技术要求', level=2)

add_table(doc,
    ['要求', '标准'],
    [
        ['协议', 'HTTP REST API，JSON格式'],
        ['框架', 'FastAPI（自动生成OpenAPI schema）'],
        ['鉴权', 'API Key（Header: X-API-Key）'],
        ['响应时间', '< 500ms'],
        ['错误格式', '{"error": "错误码", "message": "错误描述"}'],
        ['文档', '每个接口提供OpenAPI schema + 请求/响应示例'],
        ['部署', 'Docker容器，纳入docker-compose统一管理'],
    ],
    col_widths=[3, 10.5]
)

doc.add_paragraph('')

# ============================================================
# 二、知识库文档
# ============================================================
doc.add_heading('二、知识库文档（QA-pair格式，导入Dify RAG）', level=1)
doc.add_paragraph('陈雪松负责整理所有知识库原始数据，按QA-pair格式提交。陈洪印负责导入Dify并验证检索效果。每家门店需单独提供一份门店个性化数据。')

# A. P0
doc.add_heading('A. 必须提供（P0，W1-W2交付）', level=2)

add_table(doc,
    ['#', '知识库', '内容要求', '数量', '格式/模板', '交付状态'],
    [
        ['16', '计费规则', '各区域价格、会员等级权益、包时规则、充值优惠、通宵场规则', '5店×1份', 'billing/_template.md', '☐ 未完成'],
        ['17', '电竞馆FAQ', 'WiFi密码、营业时间、地址交通、停车信息、入场规则、年龄限制', '5店×1份', 'faq/ 格式', '☐ 未完成'],
        ['18', '门店基础信息', '店名、地址、电话、区域划分（电竞区/VIP/包间）、座位数、设备配置', '5店×1份', 'stores/_template.md', '☐ 未完成'],
        ['19', '菜单/商品', '饮品、零食、外设租赁，含价格和分类', '5店×1份', 'menu/_template.md', '☐ 未完成'],
        ['20', '活动与优惠', '常驻活动、限时活动、会员日、新人优惠', '5店×1份', 'promotions/_template.md', '☐ 未完成'],
    ],
    col_widths=[0.8, 2.2, 4.5, 1.5, 2.8, 1.5]
)

doc.add_paragraph('')

# B. P1
doc.add_heading('B. 应该提供（P1，W3交付）', level=2)

add_table(doc,
    ['#', '知识库', '内容要求', '格式/模板', '交付状态'],
    [
        ['21', '业务操作指南', '充值流程、退款流程、外设租赁流程、开机/下机操作', 'operations/_template.md', '☐ 未完成'],
        ['22', '团购核销规则', '美团/抖音/大众点评各平台核销流程、限制条件、常见问题', 'coupon/_template.md', '☐ 未完成'],
    ],
    col_widths=[0.8, 2.5, 5, 3.5, 1.5]
)

doc.add_paragraph('')

# C. P2
doc.add_heading('C. 优先级较低（P2，W4后按需补充）', level=2)

add_table(doc,
    ['#', '知识库', '内容要求', '格式/模板', '交付状态'],
    [
        ['23', '故障排查指南', '常见故障（蓝屏/掉线/鼠标键盘失灵/耳机无声）→ AI自查步骤 → 转人工条件', 'troubleshooting/_template.md', '☐ 未完成'],
    ],
    col_widths=[0.8, 2.5, 5, 3.5, 1.5]
)

doc.add_paragraph('')

# 格式要求
doc.add_heading('知识库文档格式要求', level=2)

p = doc.add_paragraph()
p.add_run('所有知识库文档统一使用 QA-pair 格式，示例：').bold = False

code = doc.add_paragraph()
code.style = doc.styles['Normal']
run = code.add_run(
    'Q: WiFi密码是多少？无线网密码？WIFI怎么连？\n'
    'A: 本店WiFi密码是 MOII2026。\n'
    '   连接步骤：打开手机设置→WiFi→选择"XX电竞馆"→输入密码。\n'
    '---\n'
    'Q: 营业时间是什么时候？几点开门？几点关门？\n'
    'A: 本店营业时间为 9:00 - 次日2:00（周末通宵至次日8:00）。'
)
run.font.size = Pt(9)
run.font.name = 'Consolas'

p2 = doc.add_paragraph()
p2.add_run('格式要点：').bold = True
doc.add_paragraph('Q 中预埋同义词/俗称（提升检索命中率）', style='List Bullet')
doc.add_paragraph('A 使用结构化格式（列表/表格），便于模型提取', style='List Bullet')
doc.add_paragraph('每个 QA 块 200-500 字，用 --- 分隔', style='List Bullet')
doc.add_paragraph('5家门店个性化数据（WiFi/价格/菜单等）必须每店单独一份', style='List Bullet')

doc.add_paragraph('')

# ============================================================
# 三、前置依赖
# ============================================================
doc.add_heading('三、前置依赖 — 需8圈提供给陈雪松', level=1)
doc.add_paragraph('以下是陈雪松开发API的前置依赖，需8圈技术团队配合提供。我方原则：自主完成所有可获取的内容，8圈仅提供必要API文档。')

add_table(doc,
    ['#', '需8圈提供', '用途', '紧急程度', '获取状态'],
    [
        ['24', '8圈计费系统API文档\n（接口地址、鉴权方式、请求/响应格式）', '陈雪松写FastAPI Adapter对接真实数据', '🔴 立刻要', '☐ 未获取'],
        ['25', '8圈测试环境\n（内网地址 + 测试账号）', '开发联调，验证真实数据', '🔴 立刻要', '☐ 未获取'],
        ['26', '数据库表结构/数据字典（可选）', '理解数据关系，写更准确的API', '🟡 尽快', '☐ 未获取'],
        ['27', '收银系统推送接口文档', '店长改价格后推送到收银端实时生效', '🟡 W2前', '☐ 未获取'],
        ['28', '趣上网APP IM对接文档/SDK', '何建峰做用户端APP对话入口对接', '🟡 W2前', '☐ 未获取'],
        ['29', '掌上8圈APP IM对接文档/SDK', '何建峰做店长端APP对话入口对接', '🟡 W2前', '☐ 未获取'],
    ],
    col_widths=[0.8, 3.8, 4, 1.8, 1.8]
)

doc.add_paragraph('')

# ============================================================
# 四、交付时间线
# ============================================================
doc.add_heading('四、交付时间线', level=1)

add_table(doc,
    ['阶段', '时间', '交付内容', '完成标准'],
    [
        ['W1', '4/4前\n（本周五）', '#1-4 计费API + #5-7 菜单API\n（先Mock跑通，8圈文档到了切真实数据）', 'Dify Agent调用API返回正确数据\n陈洪印的计费Agent能端到端跑通'],
        ['W2', '4/11前', '#16-20 五店知识库文档（计费/FAQ/门店/菜单/活动）\n#9-12 店长端经营数据API\n配合陈洪印调通RAG检索', '知识库导入Dify后检索准确\n店长问"今天营收"返回真实数据'],
        ['W3', '4/18前', '#13-15 店长端配置管理API\n#21-22 操作指南/核销知识库\nAPI健壮性加固（异常处理、超时重试）', '店长改价格能推送收银端\n全部API P95 < 500ms'],
        ['W4', '4/21-25', '驻场部署（A组：陈雪松+邓晖）\n5店本地数据配置 + API联调', '5店全部跑通真实数据'],
    ],
    col_widths=[1.2, 2, 5, 5]
)

doc.add_paragraph('')

# ============================================================
# 五、汇总
# ============================================================
doc.add_heading('五、交付汇总', level=1)

add_table(doc,
    ['类别', '数量', '说明'],
    [
        ['Custom Tool API接口', '15个', '#1-15，涵盖计费/菜单/经营数据/配置管理（#4座位状态仅店长端）'],
        ['知识库文档（P0+P1）', '7类 × 5店', '#16-22，QA-pair格式，含计费/FAQ/门店/菜单/活动/操作/核销'],
        ['知识库文档（P2）', '1类', '#23 故障排查指南，优先级较低，W4后按需补充'],
        ['前置依赖（需8圈提供）', '6项', '#24-29，API文档+测试环境+SDK'],
    ],
    col_widths=[3.5, 2.5, 7.5]
)

doc.add_paragraph('')

# 备注
doc.add_heading('备注', level=2)
doc.add_paragraph('知识库不懂的网吧行业知识问夏总（行业顾问，随时可咨询）。', style='List Bullet')
doc.add_paragraph('API先用Mock数据开发联调，8圈真实API文档到手后切换为Adapter模式对接。', style='List Bullet')
doc.add_paragraph('每个API必须提供OpenAPI schema（FastAPI自动生成），供Dify Custom Tool注册。', style='List Bullet')
doc.add_paragraph('知识库文档模板已在仓库 knowledge-base/ 目录下，按模板填写即可。', style='List Bullet')
doc.add_paragraph('交付后由陈洪印验证API可用性和知识库检索效果，有问题及时反馈修正。', style='List Bullet')

# 保存
output_path = '/Users/xiao/Documents/8pclaw/docs/陈雪松交付清单_文档API知识库.docx'
doc.save(output_path)
print(f'文档已生成: {output_path}')
