# AI HTTP 接口文档

> **服务端口**: 4544  
> **请求方式**: POST  
> **Content-Type**: application/json  
> **基础地址**: `http://{server_ip}:4544`

---

## 通用说明

### 响应状态码

| code | 说明                   |
| ---- | ---------------------- |
| 200  | 请求成功               |
| 400  | 请求参数错误或业务异常 |

### 金额单位

所有金额字段单位为 **分**（例如 3000 = 30.00 元）。

---

## 1. 查询用户余额

### 接口地址

```
POST /queryBalance
```

### 功能说明

查询在线用户的现金余额、网费余额及所在区域信息。用户必须处于在线状态，否则返回失败。

### 请求参数

| 字段     | 类型   | 必填 | 说明   |
| -------- | ------ | ---- | ------ |
| paper_id | string | 是   | 会员ID |

**请求示例**:

```json
{
    "paper_id": "Y-68314235B4DCD1CB09A792CFF918FBC8-UC"
}
```

### 响应参数

| 字段              | 类型   | 说明                             |
| ----------------- | ------ | -------------------------------- |
| code              | int    | 状态码                           |
| msg               | string | 状态描述                         |
| data              | object | 响应数据                         |
| data.status       | string | 查询状态：`"0"` 成功，`"1"` 失败 |
| data.cash_balance | int64  | 现金余额（分）                   |
| data.fee_balance  | int64  | 网费余额（分）                   |
| data.area_id      | string | 区域ID                           |
| data.area_name    | string | 区域名称                         |

**成功响应示例**:

```json
{
    "code": 200,
    "msg": "ok",
    "data": {
        "status": "0",
        "cash_balance": 3000,
        "fee_balance": 0,
        "area_id": "5k6wpk6nn7zx",
        "area_name": "钻石区"
    }
}
```

**失败响应示例（用户不在线）**:

```json
{
    "code": 400,
    "msg": "用户不在线",
    "data": {
        "status": "1"
    }
}
```

---

## 2. 查询消费流水

### 接口地址

```
POST /queryConsumeLog
```

### 功能说明

查询指定会员的消费流水记录，按创建时间倒序排列。

### 请求参数

| 字段     | 类型   | 必填 | 说明                        |
| -------- | ------ | ---- | --------------------------- |
| paper_id | string | 是   | 会员ID                      |
| limit    | int    | 否   | 查询条数，默认 50，最大 200 |

**请求示例**:

```json
{
    "paper_id": "Y-68314235B4DCD1CB09A792CFF918FBC8-UC"
}
```

### 响应参数

| 字段 | 类型   | 说明         |
| ---- | ------ | ------------ |
| code | int    | 状态码       |
| msg  | string | 状态描述     |
| data | array  | 消费流水列表 |

**data 数组元素**:

| 字段          | 类型   | 说明                         |
| ------------- | ------ | ---------------------------- |
| bill_id       | string | 单据ID                       |
| account_type  | int    | 账户类型：`0` 现金，`2` 网费 |
| busi_type     | int    | 业务类型（见下方枚举说明）   |
| amount        | int    | 变动金额（分）               |
| before_amount | int    | 变动前金额（分）             |
| after_amount  | int    | 变动后金额（分）             |
| note          | string | 备注说明                     |
| create_time   | int64  | 创建时间（Unix 时间戳，秒）  |
| operator_name | string | 操作人                       |

**业务类型 busi_type 参考值**:

| 值   | 说明 |
| ---- | ---- |
| 6    | 充值 |

> 其他业务类型值请参考项目内业务定义。

**成功响应示例**:

```json
{
    "code": 200,
    "msg": "ok",
    "data": [
        {
            "bill_id": "B3CF5B80-3E60-412a-94BB-5A59B9ADB548",
            "account_type": 0,
            "busi_type": 6,
            "amount": 3000,
            "before_amount": 400,
            "after_amount": 3400,
            "note": "",
            "create_time": 1774861114,
            "operator_name": "5009990123"
        },
        {
            "bill_id": "855BF5AA-F74D-412f-84C0-A78CA5ED0F80",
            "account_type": 0,
            "busi_type": 6,
            "amount": 400,
            "before_amount": 0,
            "after_amount": 400,
            "note": "",
            "create_time": 1774860872,
            "operator_name": ""
        }
    ]
}
```

---

## 3. 查询套餐列表

### 接口地址

```
POST /queryPackageList
```

### 功能说明

根据会员等级和区域ID查询可用的套餐列表。通过 `paper_id` 获取会员等级，再结合 `area_id` 筛选套餐。

### 请求参数

| 字段     | 类型   | 必填 | 说明                                             |
| -------- | ------ | ---- | ------------------------------------------------ |
| paper_id | string | 否   | 会员ID，用于确定会员等级（为空则按默认等级查询） |
| area_id  | string | 否   | 区域ID，用于筛选特定区域的套餐                   |

**请求示例**:

```json
{
    "paper_id": "Y-68314235B4DCD1CB09A792CFF918FBC8-UC",
    "area_id": "141v3d3az9zm"
}
```

### 响应参数

| 字段 | 类型   | 说明     |
| ---- | ------ | -------- |
| code | int    | 状态码   |
| msg  | string | 状态描述 |
| data | array  | 套餐列表 |

**data 数组元素**:

| 字段              | 类型   | 说明                                         |
| ----------------- | ------ | -------------------------------------------- |
| id                | string | 套餐ID                                       |
| combo_name        | string | 套餐名称                                     |
| combo_type        | int    | 套餐模式：`0` 包时时段，`1` 机时包时         |
| minute            | int    | 时长（分钟）                                 |
| money             | int    | 套餐价格（分）                               |
| start_time_str    | string | 包时时段开始时间（格式 `HH:MM`）             |
| end_time_str      | string | 包时时段结束时间（格式 `HH:MM`）             |
| package_time_type | int    | 包时方式：`1` 时长，`2` 时段                 |
| package_pay_type  | int    | 支付限制：`1` 不限，`2` 仅本金，`3` 强收现金 |

**成功响应示例**:

```json
{
    "code": 200,
    "msg": "ok",
    "data": [
        {
            "id": "345",
            "combo_name": "测试",
            "combo_type": 0,
            "minute": 60,
            "money": 3000,
            "start_time_str": "19:07",
            "end_time_str": "21:08",
            "package_time_type": 1,
            "package_pay_type": 1
        },
        {
            "id": "371",
            "combo_name": "套餐",
            "combo_type": 0,
            "minute": 1356,
            "money": 3000,
            "start_time_str": "00:00",
            "end_time_str": "22:36",
            "package_time_type": 1,
            "package_pay_type": 1
        }
    ]
}
```

---

## 4. 查询客户机用户信息

### 接口地址

```
POST /queryClientUser
```

### 功能说明

根据客户机ID查询当前在该客户机上机的用户信息，包括姓名、证件号、性别、年龄等。用户必须在该客户机上处于在线状态，否则返回失败。

### 请求参数

| 字段      | 类型   | 必填 | 说明     |
| --------- | ------ | ---- | -------- |
| client_id | string | 是   | 客户机ID |

**请求示例**:

```json
{
    "client_id": "PC017"
}
```

### 响应参数

| 字段               | 类型   | 说明                                   |
| ------------------ | ------ | -------------------------------------- |
| code               | int    | 状态码                                 |
| msg                | string | 状态描述                               |
| data               | object | 响应数据                               |
| data.real_name     | string | 姓名                                   |
| data.paper_id      | string | 证件号                                 |
| data.is_male       | int    | 性别：`0` 女，`1` 男                   |
| data.birthday      | string | 生日                                   |
| data.age           | int    | 年龄（根据生日计算）                   |
| data.account_level | int    | 会员级别：`0` 临时卡，`1` 及以上为会员 |
| data.area_name     | string | 所在区域名称                           |
| data.client_name   | string | 客户机名称                             |
| data.online_status | int    | 在线状态：`0` 激活，`1` 上机，`2` 挂机 |

**成功响应示例**:

```json
{
    "code": 200,
    "msg": "ok",
    "data": {
        "real_name": "张三",
        "paper_id": "Y-68314235B4DCD1CB09A792CFF918FBC8-UC",
        "is_male": 1,
        "birthday": "1995-06-15",
        "age": 30,
        "account_level": 1,
        "area_name": "钻石区",
        "client_name": "PC-001",
        "online_status": 1
    }
}
```

**失败响应示例（客户机无在线用户）**:

```json
{
    "code": 400,
    "msg": "该客户机没有在线用户"
}
```