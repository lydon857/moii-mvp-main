# API 总览

## 说明

- 当前共提供 `13` 个 HTTP 接口。
- 商品端：`3` 个接口。
- 订单端：`4` 个接口。
- 店长端：`6` 个接口。
- 除 `8+` 下单透传接口外，其余接口统一返回：

```json
{
  "code": 200,
  "msg": "success",
  "data": {}
}
```

## 协议分流

- 商品端和订单端共用同一套路由。
- 服务端通过 `DATABASE_URL_MAIN` 指向的主库 `t_site_info.server_ver` 判断站点走 `8+` 还是 `953`。
- 版本号会先归一化为前三段，例如 `9.5.4.2614 -> 9.5.4`。
- 归一化后等于 `9.5.3` 时走 `953` 分支，否则走 `8+` 分支。
- 店长端当前接口均不区分 `953`，直接查询独立业务库。

## 环境变量

| 变量名 | 说明 |
| --- | --- |
| `DATABASE_URL` | `8+` 业务库连接 |
| `DATABASE_URL_953` | `953` 业务库连接 |
| `DATABASE_URL_MAIN` | 协议判断主库连接 |
| `DATABASE_URL_LOG` | 店长端日志库连接 |
| `DATABASE_URL_DRDS` | 店长端 DRDS 业务库连接 |
| `DATABASE_URL_FEE_NEW_8QUAN` | 业务类型/会员业务库连接 |
| `ORDER_CREATE_URL` | `8+` 下单透传地址 |

---

## 1. 获取商品分类

- 方法：`GET`
- 路径：`/api/goods/categories`
- 说明：根据站点返回商品分类列表。

### 请求参数

| 参数名 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `site_id` | `string` | 是 | 站点 ID |

### 返回值描述

顶层字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `code` | `integer` | 业务状态码 |
| `msg` | `string` | 业务提示信息 |
| `data` | `array` | 商品分类列表 |

`data` 单项字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | `integer` | 商品分类 ID |
| `name` | `string \| null` | 商品分类名称 |
| `sort` | `integer` | 排序值 |
| `parent_id` | `integer` | 父级分类 ID |
| `type_id` | `integer` | 分类类型 ID |
| `type` | `integer` | 分类类型编码 |
| `type_value` | `integer` | 分类类型值 |

---

## 2. 获取商品库存

- 方法：`GET`
- 路径：`/api/goods/stock`
- 说明：根据商品 ID 返回库存信息。

### 请求参数

| 参数名 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `site_id` | `string` | 是 | 站点 ID |
| `goods_id` | `integer` | 是 | 商品 ID |
| `type_id` | `integer` | 否 | 商品类型编码，默认 `1` |
| `warehouse_id` | `integer` | 否 | 仓库 ID，默认 `1` |

### 返回值描述

顶层字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `code` | `integer` | 业务状态码 |
| `msg` | `string` | 业务提示信息 |
| `data` | `object` | 商品库存信息 |

`data` 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `goods_id` | `integer` | 商品 ID |
| `goods_name` | `string \| null` | 商品名称 |
| `type_id` | `integer` | 商品类型编码 |
| `total_inventory_num` | `integer` | 总库存数量 |
| `warehouse_stocks` | `array` | 各仓库库存明细 |

`warehouse_stocks` 单项字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `warehouse_id` | `integer` | 仓库 ID |
| `inventory_num` | `integer` | 当前仓库库存数量 |

---

## 3. 获取商品列表

- 方法：`GET`
- 路径：`/api/goods/list`
- 说明：根据站点和分类返回商品列表，并附带规格、属性、小料和活动信息。

### 请求参数

| 参数名 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `site_id` | `string` | 是 | 站点 ID |
| `category_id` | `integer` | 否 | 分类 ID，`0` 表示全部 |
| `area_id` | `string \| null` | 否 | 区域 ID |
| `level_id` | `string \| null` | 否 | 会员等级 ID |

### 返回值描述

顶层字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `code` | `integer` | 业务状态码 |
| `msg` | `string` | 业务提示信息 |
| `data` | `array` | 商品列表 |

`data` 单项字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | `integer` | 商品 ID |
| `goods_name` | `string` | 商品名称 |
| `goods_images` | `string \| null` | 商品图片地址 |
| `type_id` | `integer` | 商品类型编码 |
| `select_num` | `integer` | 套餐商品必选数量 |
| `category_info` | `object \| null` | 分类信息 |
| `sale_address` | `string \| null` | 支持的销售地址编码 |
| `is_hote` | `integer` | 是否热销 |
| `is_recomme` | `integer` | 是否推荐 |
| `sale_price` | `integer \| null` | 默认销售价格，单位分 |
| `price_info` | `array` | 规格价格列表 |
| `feature_info` | `array` | 属性列表 |
| `material_infos` | `array` | 可选小料列表 |
| `goods_infos` | `array` | 套餐内商品列表 |
| `activity_info` | `object \| null` | 商品活动信息 |

`category_info` 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | `integer` | 分类 ID |
| `name` | `string \| null` | 分类名称 |

`price_info` 单项字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | `integer` | 规格价格 ID |
| `specification` | `string` | 规格名称 |
| `sale_price` | `integer \| null` | 销售价格，单位分 |
| `activity_info` | `object \| null` | 该规格的活动信息 |

`feature_info` 单项字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `_id` | `integer` | 属性 ID |
| `name` | `string` | 属性名称 |
| `nature_list` | `array` | 属性选项列表 |

`feature_info.nature_list` 单项字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `_id` | `integer` | 属性选项 ID |
| `nature` | `string` | 属性选项名称 |

`material_infos` 单项字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | `integer` | 小料 ID |
| `name` | `string \| null` | 小料名称 |
| `price` | `integer \| null` | 小料价格，单位分 |

`goods_infos` 单项字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `goods_id` | `integer` | 套餐内商品 ID |
| `goods_name` | `string` | 套餐内商品名称 |
| `goods_images` | `string \| null` | 商品图片地址 |
| `price_id` | `integer \| null` | 规格价格 ID |
| `specification` | `string \| null` | 规格名称 |
| `num` | `integer` | 套餐内商品数量 |
| `sale_price` | `integer \| null` | 销售价格，单位分 |

`activity_info` 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `activity_text` | `string \| null` | 活动摘要文本 |
| `activity_detail` | `array` | 活动明细列表 |

`activity_detail` 单项字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `activity_text` | `string \| null` | 活动说明文本 |
| `num` | `integer \| null` | 活动门槛数量 |
| `ratio` | `number \| null` | 折扣比例 |
| `total_price` | `integer \| null` | 活动总价，单位分 |
| `sub_price` | `integer \| null` | 优惠金额，单位分 |
| `promotion_price` | `integer \| null` | 活动单价，单位分 |

---

## 4. 计算订单价格

- 方法：`POST`
- 路径：`/api/order/calc-price`
- 说明：在当前服务内计算订单价格。

### 请求参数

请求体为 JSON 对象。

顶层字段：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `site_id` | `string` | 是 | 站点 ID |
| `sale_address` | `string` | 否 | 销售地址 |
| `goods` | `array` | 否 | 普通商品列表 |
| `packages` | `array` | 否 | 套餐列表 |
| `user_name` | `string` | 否 | 用户名称 |
| `client_id` | `string` | 否 | 客户端 ID |
| `area_id` | `string` | 否 | 区域 ID |
| `user_card_md5` | `string` | 否 | 会员卡标识 |
| `shift_id` | `string` | 否 | 班次 ID |
| `operator_name` | `string` | 否 | 操作人 |
| `user_level` | `string` | 否 | 会员等级名称 |
| `level_id` | `string` | 否 | 会员等级 ID |
| `from_type` | `integer` | 否 | 来源类型 |
| `order_type` | `integer` | 否 | 订单类型 |

### 返回值描述

顶层字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `code` | `integer` | 业务状态码 |
| `msg` | `string` | 业务提示信息 |
| `data` | `object \| null` | 计价结果数据 |

`data` 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `goods_details` | `array` | 商品试算明细 |
| `packages` | `array` | 套餐试算明细 |
| `original_total_price` | `integer` | 原始总价，单位分 |
| `total_discount` | `integer` | 活动优惠总额，单位分 |
| `total_price` | `integer` | 最终总价，单位分 |

`goods_details` 单项字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `goods_id` | `integer` | 商品 ID |
| `goods_name` | `string` | 商品名称 |
| `num` | `integer` | 商品数量 |
| `price_id` | `integer \| null` | 规格价格 ID |
| `original_sale_price` | `integer` | 原始单价，单位分 |
| `sale_price` | `integer` | 当前单价，单位分 |
| `goods_amount` | `integer` | 商品金额，单位分 |
| `material_amount` | `integer` | 小料金额，单位分 |
| `activity_discount` | `integer` | 优惠金额，单位分 |
| `subtotal` | `integer` | 商品小计，单位分 |
| `goods_materials` | `array` | 已选小料明细 |
| `activity_info` | `object \| null` | 商品活动信息 |

`goods_materials` 单项字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `_id` | `integer` | 小料记录 ID |
| `goods_id` | `integer` | 商品 ID |
| `material_id` | `integer` | 小料 ID |
| `name` | `string \| null` | 小料名称 |
| `num` | `integer` | 小料数量 |
| `sale_price` | `integer` | 小料单价，单位分 |
| `total_price` | `integer` | 小料总价，单位分 |

`packages` 单项字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `package_id` | `integer` | 套餐 ID |
| `package_name` | `string` | 套餐名称 |
| `type_id` | `integer` | 套餐类型编码 |
| `select_num` | `integer` | 套餐必选商品数量 |
| `num` | `integer` | 套餐数量 |
| `original_sale_price` | `integer` | 套餐原价，单位分 |
| `sale_price` | `integer` | 套餐现价，单位分 |
| `package_amount` | `integer` | 套餐金额，单位分 |
| `activity_discount` | `integer` | 套餐优惠金额，单位分 |
| `subtotal` | `integer` | 套餐小计，单位分 |
| `goods_infos` | `array` | 套餐内商品明细 |

`goods_infos` 单项字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `goods_id` | `integer` | 商品 ID |
| `goods_name` | `string` | 商品名称 |
| `price_id` | `integer \| null` | 规格价格 ID |
| `specification` | `string \| null` | 规格名称 |
| `num` | `integer` | 套餐内商品数量 |
| `sale_price` | `integer` | 销售价格，单位分 |
| `features` | `array` | 套餐内商品已选属性 |

---

## 5. 查询订单列表

- 方法：`GET`
- 路径：`/api/order/list`
- 说明：根据站点返回订单列表。

### 请求参数

| 参数名 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `site_id` | `string` | 是 | 站点 ID |
| `limit` | `integer` | 否 | 返回记录数，默认 `10` |

### 返回值描述

顶层字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `code` | `integer` | 业务状态码 |
| `msg` | `string` | 业务提示信息 |
| `data` | `array \| null` | 订单列表数据 |

`data` 单项字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `order_code` | `string` | 订单编号 |
| `order_status` | `integer` | 订单状态，`1` 未完成，`2` 已完成 |
| `total_price` | `integer` | 订单总价，单位分 |
| `pay_time` | `string \| null` | 支付时间 |
| `user_name` | `string \| null` | 用户名称 |
| `goods` | `array` | 普通商品列表 |
| `packages` | `array` | 套餐列表 |

`goods` 单项字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `goods_id` | `integer \| string` | 商品 ID |
| `goods_name` | `string` | 商品名称 |
| `goods_images` | `string \| null` | 商品图片地址 |
| `price_id` | `integer \| string \| null` | 规格价格 ID |
| `num` | `integer` | 商品数量 |
| `sale_price` | `integer` | 销售价格，单位分 |
| `total_price` | `integer` | 总价，单位分 |

`packages` 单项字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `package_id` | `string \| null` | 套餐 ID |
| `package_name` | `string` | 套餐名称 |
| `num` | `integer` | 套餐数量 |
| `total_price` | `integer` | 套餐总价，单位分 |
| `goods` | `array` | 套餐内商品明细 |

---

## 6. 查询订单详情

- 方法：`GET`
- 路径：`/api/order/detail`
- 说明：根据订单编号返回订单详情。

### 请求参数

| 参数名 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `site_id` | `string` | 是 | 站点 ID |
| `order_code` | `string` | 是 | 订单编号 |

### 返回值描述

顶层字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `code` | `integer` | 业务状态码 |
| `msg` | `string` | 业务提示信息 |
| `data` | `object \| null` | 订单详情数据 |

`data` 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `order_code` | `string` | 订单编号 |
| `order_status` | `integer` | 订单状态，`1` 未完成，`2` 已完成 |
| `total_price` | `integer` | 订单总价，单位分 |
| `pay_time` | `string \| null` | 支付时间 |
| `user_name` | `string \| null` | 用户名称 |
| `goods` | `array` | 普通商品列表 |
| `packages` | `array` | 套餐列表 |

`goods` 和 `packages` 的单项字段与“查询订单列表”一致。

---

## 7. 创建订单

- 方法：`POST`
- 路径：`/api/order/create`
- 说明：创建新订单。

### 请求参数

请求体为 JSON 对象。

顶层字段：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `site_id` | `string` | 是 | 站点 ID |
| `sale_address` | `string` | 否 | 销售地址 |
| `goods` | `array` | 否 | 普通商品列表 |
| `packages` | `array` | 否 | 套餐列表 |
| `user_name` | `string` | 否 | 用户名称 |
| `client_id` | `string` | 否 | 客户端 ID |
| `area_id` | `string` | 否 | 区域 ID |
| `user_card_md5` | `string` | 否 | 会员卡标识 |
| `shift_id` | `string` | 否 | 班次 ID |
| `operator_name` | `string` | 否 | 操作人 |
| `user_level` | `string` | 否 | 会员等级名称 |
| `level_id` | `string` | 否 | 会员等级 ID |
| `from_type` | `integer` | 否 | 来源类型 |
| `order_type` | `integer` | 否 | 订单类型 |

### 返回值描述

- `8+` 分支：
  - 直接透传第三方接口的 HTTP 状态码、响应体和 `Content-Type`
- `953` 分支：
  - 返回统一结构 `{code, msg, data}`

`953` 分支 `data` 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `order_id` | `string` | 创建后的订单 ID |
| `order_code` | `string` | 创建后的订单编号 |

---

## 8. 健康检查

- 方法：`GET`
- 路径：`/api/manager/health`
- 说明：返回店长端模块状态、站点编号和协议识别结果。

### 请求参数

| 参数名 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `site_id` | `string` | 是 | 网吧编号 |

### 返回值描述

顶层字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `code` | `integer` | 业务状态码 |
| `msg` | `string` | 业务提示信息 |
| `data` | `object` | 健康检查结果 |

`data` 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `module` | `string` | 模块标识 |
| `site_id` | `string` | 网吧编号 |
| `protocol` | `string` | 识别出的协议版本 |
| `status` | `string` | 当前模块状态 |

---

## 9. 当前班次汇总

- 方法：`GET`
- 路径：`/api/manager/current-shift-summary`
- 说明：返回当前进行中的班次汇总。

### 请求参数

| 参数名 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `site_id` | `string` | 是 | 网吧编号 |

### 返回值描述

顶层字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `code` | `integer` | 业务状态码 |
| `msg` | `string` | 业务提示信息 |
| `data` | `object \| null` | 当前班次汇总数据 |

`data` 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `site_id` | `string` | 网吧编号 |
| `shift_count` | `integer` | 当前进行中的班次数量 |
| `current_shifts` | `array` | 当前进行中的班次列表 |
| `settlement_summary` | `object` | 交班结算汇总 |
| `income_summary` | `object` | 收入分类汇总 |
| `channel_summary` | `object` | 支付渠道汇总 |
| `payment_source_summary` | `object` | 支付来源汇总 |

`current_shifts` 单项字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `shift_id` | `string` | 当前班次 ID |
| `cashier_id` | `string` | 收银端 ID |
| `operator` | `string` | 当班操作人 |
| `operator_id` | `string` | 当班操作人 ID |
| `next_operator` | `string \| null` | 下一个接班人 |
| `next_operator_id` | `string` | 下一个接班人 ID |
| `next_shift_id` | `string \| null` | 下一个班次 ID |
| `shift_second_num` | `integer` | 班次时长，单位秒 |
| `shift_date_time` | `string` | 交班时间 |
| `create_date_time` | `string` | 记录创建时间 |
| `note` | `string` | 备注 |
| `order_sn` | `string \| null` | 关联商品清点订单号 |

`settlement_summary` 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `current_shift_revenue_amount` | `integer` | 本班收入，单位分 |
| `current_shift_actual_paid_amount` | `integer` | 本班实交金额，单位分 |
| `previous_shift_carryover_amount` | `integer` | 上班留下金额，单位分 |
| `current_shift_carryover_amount` | `integer` | 本班留下金额，单位分 |
| `submitted_cash_amount` | `integer` | 交班上缴现金，单位分 |

`income_summary` 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `internet_fee_amount` | `integer` | 网费收入金额，单位分 |
| `merchandise_amount` | `integer` | 商品收入金额，单位分 |
| `quda_group_buy_amount` | `integer` | 去哒团购收入金额，单位分 |
| `douyin_tuangou_amount` | `integer` | 抖音团购收入金额，单位分 |
| `coupon_amount` | `integer` | 券售卖收入金额，单位分 |
| `seat_reservation_amount` | `integer` | 订座收入金额，单位分 |
| `zulin_amount` | `integer` | 租赁收入金额，单位分 |
| `staff_tip_amount` | `integer` | 员工打赏金额，单位分 |
| `other_income_amount` | `integer` | 其他收入金额，单位分 |

`channel_summary` 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `cash_amount` | `integer` | 现金收入金额，单位分 |
| `online_amount` | `integer` | 在线收入金额，单位分 |
| `third_party_channel_amount` | `integer` | 三方渠道收入金额，单位分 |
| `member_account_amount` | `integer` | 会员账户收入金额，单位分 |

`payment_source_summary` 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `cashier_amount` | `integer` | 收银端金额，单位分 |
| `client_amount` | `integer` | 客户机金额，单位分 |
| `robot_amount` | `integer` | 机器人金额，单位分 |
| `mobile_app_amount` | `integer` | 8加移动端金额，单位分 |
| `official_account_amount` | `integer` | 公众号金额，单位分 |
| `quda_amount` | `integer` | 去哒金额，单位分 |
| `alipay_mini_program_amount` | `integer` | 支付宝小程序金额，单位分 |
| `wechat_mini_program_amount` | `integer` | 微信小程序金额，单位分 |

---

## 10. 全店在线概览

- 方法：`GET`
- 路径：`/api/manager/store-overview`
- 说明：返回全店在线人数、空位数、上座率以及各区域统计信息。

### 返回值描述

顶层字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `code` | `integer` | 业务状态码 |
| `msg` | `string` | 业务提示信息 |
| `data` | `object \| null` | 全店在线概览数据 |

`data` 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `site_id` | `string` | 网吧编号 |
| `total_clients` | `integer` | 全店总终端数 |
| `online_clients` | `integer` | 全店在线终端数 |
| `online_users` | `integer` | 全店在线人数 |
| `empty_seats` | `integer` | 全店空位数 |
| `seat_occupancy_rate` | `integer` | 全店上座率，放大 10000 倍 |
| `seat_occupancy_rate_percent` | `number` | 全店上座率百分比 |
| `terminal_online_rate` | `integer` | 全店终端在线率，放大 10000 倍 |
| `terminal_online_rate_percent` | `number` | 全店终端在线率百分比 |
| `upclient_num` | `integer` | 全店新增上机人次 |
| `area_count` | `integer` | 区域数量 |
| `last_create_time` | `integer \| null` | 最新统计时间戳 |
| `last_create_datetime` | `string \| null` | 最新统计时间 |
| `areas` | `array` | 各区域统计数据 |

`areas` 单项字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `area_id` | `string` | 区域 ID |
| `area_name` | `string` | 区域名称 |
| `area_type` | `integer \| null` | 区域类型 |
| `total_clients` | `integer` | 区域总终端数 |
| `online_clients` | `integer` | 区域在线终端数 |
| `online_users` | `integer` | 区域在线人数 |
| `empty_seats` | `integer` | 区域空位数 |
| `seat_occupancy_rate` | `integer` | 区域上座率，放大 10000 倍 |
| `seat_occupancy_rate_percent` | `number` | 区域上座率百分比 |
| `terminal_online_rate` | `integer` | 区域终端在线率，放大 10000 倍 |
| `terminal_online_rate_percent` | `number` | 区域终端在线率百分比 |
| `upclient_num` | `integer` | 区域新增上机人次 |
| `create_time` | `integer \| null` | 区域最新统计时间戳 |
| `create_datetime` | `string \| null` | 区域最新统计时间 |

---

## 11. 营收数据统计

- 方法：`GET`
- 路径：`/api/manager/revenue-stats`
- 说明：返回本天、本周、本月或指定时间段内的营收统计。

### 请求参数

| 参数名 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `site_id` | `string` | 是 | 网吧编号 |
| `range_type` | `string` | 是 | 统计范围类型，可选值：`today`、`week`、`month`、`custom` |
| `start_datetime` | `string \| null` | 否 | 自定义开始时间 |
| `end_datetime` | `string \| null` | 否 | 自定义结束时间 |

### 返回值描述

顶层字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `code` | `integer` | 业务状态码 |
| `msg` | `string` | 业务提示信息 |
| `data` | `object \| null` | 营收统计数据 |

`data` 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `site_id` | `string` | 网吧编号 |
| `range_type` | `string` | 统计范围类型 |
| `start_datetime` | `string` | 实际统计开始时间 |
| `end_datetime` | `string` | 实际统计结束时间 |
| `sales_amount` | `integer` | 收入总金额，单位分 |
| `expend_amount` | `integer` | 支出总金额，单位分 |
| `net_revenue` | `integer` | 净营收，单位分 |
| `sales_count` | `integer` | 收入记录数 |
| `expend_count` | `integer` | 支出记录数 |
| `business_type_count` | `integer` | 命中的业务类型数量 |
| `sales_by_type` | `array` | 按业务类型汇总的收入数据 |
| `expend_by_type` | `array` | 按业务类型汇总的支出数据 |

`sales_by_type` / `expend_by_type` 单项字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `business_type_id` | `string` | 业务类型 ID |
| `business_type_name` | `string` | 业务类型名称 |
| `amount` | `integer` | 金额，单位分 |
| `transaction_count` | `integer` | 记录数量 |

---

## 12. 会员等级统计

- 方法：`GET`
- 路径：`/api/manager/member-level-stats`
- 说明：返回会员等级统计，不包含 `account_level = 0`。

### 请求参数

| 参数名 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `site_id` | `string` | 是 | 网吧编号 |
| `range_type` | `string` | 是 | 统计范围类型，可选值：`today`、`week`、`month`、`custom` |
| `start_datetime` | `string \| null` | 否 | 自定义开始时间 |
| `end_datetime` | `string \| null` | 否 | 自定义结束时间 |

### 返回值描述

顶层字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `code` | `integer` | 业务状态码 |
| `msg` | `string` | 业务提示信息 |
| `data` | `object \| null` | 会员等级统计数据 |

`data` 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `site_id` | `string` | 网吧编号 |
| `range_type` | `string` | 统计范围类型 |
| `start_datetime` | `string` | 实际统计开始时间 |
| `end_datetime` | `string` | 实际统计结束时间 |
| `total_member_count` | `integer` | 全部等级会员总数，不包含等级 0 |
| `new_member_count` | `integer` | 时间范围内新增会员总数，不包含等级 0 |
| `levels` | `array` | 各等级统计数据 |

`levels` 单项字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `account_level` | `integer` | 会员等级值 |
| `level_name` | `string` | 会员等级名称 |
| `total_member_count` | `integer` | 当前等级会员总数 |
| `new_member_count` | `integer` | 当前等级新增会员数 |

---

## 13. 会员充值排行

- 方法：`GET`
- 路径：`/api/manager/member-recharge-ranking`
- 说明：返回会员充值排行。

### 请求参数

| 参数名 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `site_id` | `string` | 是 | 网吧编号 |
| `range_type` | `string` | 是 | 统计范围类型，可选值：`today`、`week`、`month`、`custom` |
| `start_datetime` | `string \| null` | 否 | 自定义开始时间 |
| `end_datetime` | `string \| null` | 否 | 自定义结束时间 |
| `limit` | `integer` | 否 | 返回排行数量，默认 `10`，最大 `100` |

### 返回值描述

顶层字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `code` | `integer` | 业务状态码 |
| `msg` | `string` | 业务提示信息 |
| `data` | `object \| null` | 会员充值排行数据 |

`data` 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `site_id` | `string` | 网吧编号 |
| `range_type` | `string` | 统计范围类型 |
| `start_datetime` | `string` | 实际统计开始时间 |
| `end_datetime` | `string` | 实际统计结束时间 |
| `limit` | `integer` | 返回排行数量 |
| `recharge_user_count` | `integer` | 命中的充值会员人数 |
| `total_recharge_amount` | `integer` | 总充值金额，单位分 |
| `total_recharge_count` | `integer` | 总充值次数 |
| `rankings` | `array` | 会员充值排行列表 |

`rankings` 单项字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `rank` | `integer` | 排行名次 |
| `user_id` | `integer` | 会员用户 ID |
| `user_name` | `string` | 会员姓名 |
| `card_no` | `string \| null` | 会员卡号 |
| `user_card_last6` | `string \| null` | 证件号后 6 位 |
| `account_level` | `integer \| null` | 当前会员等级值 |
| `level_name` | `string \| null` | 当前会员等级名称 |
| `recharge_amount` | `integer` | 充值总金额，单位分 |
| `recharge_count` | `integer` | 充值次数 |
| `last_recharge_datetime` | `string \| null` | 最后一次充值时间 |
