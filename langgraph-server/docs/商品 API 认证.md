# 登录接口

## 接口信息

- 方法：`POST`
- 路径：`/api/auth/login`
- 说明：校验明文用户名、加密后的密码和时间戳，成功后签发原始 token。

## 请求参数

请求体为 JSON 对象。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `username` | `string` | 是 | 用户名明文，当前测试阶段传站点 ID |
| `password` | `string` | 是 | 二次加密后的密码 |
| `timestamp` | `integer` | 是 | 秒级时间戳，默认允许误差 `20` 秒 |

示例：

```json
{
  "username": "5009992233",
  "password": "a4b3431192b8189fb48a4b79b81124ec1ff8185cfb2094fb8fc7173aa753ba54",
  "timestamp": 123456789
}
```

说明：

- `username` 传明文即可
- `password` 需先调用 `/api/auth/test-encrypt` 获取二次加密结果
- 当前后端会使用环境变量中的测试账号：
  - `AUTH_TEST_USERNAME=5009992233`
  - `AUTH_TEST_PASSWORD_HASH=8d969eef6ecad3c29a3a629280e686cf0c3f5d5a86aff3ca12020c923adc6c92`
- 其中 `AUTH_TEST_PASSWORD_HASH` 是明文密码 `123456` 做第一次 `SHA-256` 后的结果，不带盐

## 返回值描述

说明：

- 实际接口返回时，`data` 字段会被统一加密成密文信封
- 下方字段说明和成功示例表示的是“解密后的数据结构”
- 解密代码见 [API_AUTH_TEST_ENCRYPT.md](/D:/Repo/8p-claw-api/API_AUTH_TEST_ENCRYPT.md)

顶层字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `code` | `integer` | 业务状态码 |
| `msg` | `string` | 业务提示信息 |
| `data` | `object \| null` | 登录结果 |

`data` 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `token` | `string` | 原始 token 字符串，不包含 `Bearer ` 前缀 |
| `expires_in` | `integer` | 令牌有效期，单位秒，当前为 `43200` |
| `enc_version` | `string` | 返回字段加密版本 |
| `enc_salt` | `string` | 返回字段加密密钥派生盐值 |

成功示例：

```json
{
  "code": 200,
  "msg": "success",
  "data": {
    "token": "atk.NTAwOTk5MjIzMw.4f6cbd3b0c294a8d.q6fvF9D8N5v9XfGKvLh5O9K3o9Rk2hZ5I3Jm-g",
    "expires_in": 43200,
    "enc_version": "resp-v1",
    "enc_salt": "tWJgTCnljYfwh2iA8nmvkg=="
  }
}
```

失败示例：

```json
{
  "code": -1,
  "msg": "登录时间戳已过期。",
  "data": null
}
```
