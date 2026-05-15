# 认证测试接口

## 说明

认证相关接口当前有 3 个：

1. `POST /api/auth/test-encrypt`
2. `POST /api/auth/login`
3. `POST /api/auth/test-decrypt`

这 3 个接口当前都**不做响应加密**，方便前端联调。  
真正会做响应加密的是业务接口：

- `/api/goods/*`
- `/api/order/*`
- `/api/manager/*`

## 1. 测试加密接口

- 方法：`POST`
- 路径：`/api/auth/test-encrypt`
- 说明：传入用户名和明文密码，返回原样 `username`、二次加密后的 `password` 和 `timestamp`。

### 请求体

```json
{
  "username": "5009992233",
  "password": "123456"
}
```

### 返回体

```json
{
  "code": 200,
  "msg": "success",
  "data": {
    "username": "5009992233",
    "password": "a4b3431192b8189fb48a4b79b81124ec1ff8185cfb2094fb8fc7173aa753ba54",
    "timestamp": 123456789
  }
}
```

### 加密逻辑

1. `username` 不加密，原样返回
2. `password` 先做一次 `SHA-256`
3. 盐值规则为：`username + 时间戳正序13579位 + 时间戳倒序246810位 + ydmy`
4. 将“第一次哈希结果 + 盐值”再做一次 `SHA-256`

示例：

```text
username = 5009992233
timestamp = 123456789
salt = 5009992233135798642ydmy
```

## 2. 登录接口

- 方法：`POST`
- 路径：`/api/auth/login`
- 说明：校验明文用户名、加密后的密码和时间戳，成功后签发原始 token。

### 请求体

```json
{
  "username": "5009992233",
  "password": "a4b3431192b8189fb48a4b79b81124ec1ff8185cfb2094fb8fc7173aa753ba54",
  "timestamp": 123456789
}
```

### 返回体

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

### 登录实现逻辑

1. `username` 不加密，原样传输
2. `password` 按测试加密接口同样规则做二次加密后传入
3. 服务端校验 `timestamp`，默认超过 `20` 秒拒绝登录
4. 服务端当前使用环境变量中的测试账号：
   - `AUTH_TEST_USERNAME=5009992233`
   - `AUTH_TEST_PASSWORD_HASH=8d969eef6ecad3c29a3a629280e686cf0c3f5d5a86aff3ca12020c923adc6c92`
5. 上面的 `AUTH_TEST_PASSWORD_HASH` 是明文密码 `123456` 第一次 `SHA-256` 的结果，不带盐
6. 登录成功后返回原始 `token`
7. 业务接口校验 token 时，会比较 token 中携带的 `site_id` 与请求里的 `site_id`

## 3. 测试解密接口

- 方法：`POST`
- 路径：`/api/auth/test-decrypt`
- 说明：传入业务接口返回的密文信封和解密材料，返回解密后的原始数据。

### 请求体

```json
{
  "envelope": {
    "alg": "HMAC-SHA256-STREAM-V1",
    "ver": "resp-data-v1",
    "nonce": "base64-nonce",
    "ciphertext": "base64-ciphertext",
    "tag": "base64-tag"
  },
  "key_material": "api-response|atk.demo|5009992233",
  "path": "/api/goods/categories",
  "method": "GET"
}
```

### 返回体

```json
{
  "code": 200,
  "msg": "success",
  "data": [
    {
      "id": 1,
      "name": "分类A"
    }
  ]
}
```

## 业务接口响应加密规则

业务接口：

- `/api/goods/*`
- `/api/order/*`
- `/api/manager/*`

它们实际返回的 `data` 会是密文信封：

```json
{
  "alg": "HMAC-SHA256-STREAM-V1",
  "ver": "resp-data-v1",
  "nonce": "base64...",
  "ciphertext": "base64...",
  "tag": "base64..."
}
```

业务接口解密密钥材料：

```text
api-response|<token>|<site_id>
```

说明：

- `<token>` 是登录接口返回的原始 token
- `<site_id>` 是当前请求参数或请求体中的 `site_id`

## Python 密码加密示例

```python
import hashlib
import time


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def build_login_salt(username: str, timestamp: int) -> str:
    timestamp_text = str(timestamp)
    odd_part = timestamp_text[0::2]
    even_part = timestamp_text[1::2][::-1]
    return f"{username}{odd_part}{even_part}ydmy"


def encrypt_password(password: str, username: str, timestamp: int) -> str:
    first_hash = sha256_hex(password)
    salt = build_login_salt(username, timestamp)
    return sha256_hex(f"{first_hash}{salt}")


username = "5009992233"
password = "123456"
timestamp = int(time.time())

login_payload = {
    "username": username,
    "password": encrypt_password(password, username, timestamp),
    "timestamp": timestamp,
}

print(login_payload)
```

## Python 数据解密示例

```python
import base64
import hashlib
import hmac
import json


def sha256_bytes(value: str) -> bytes:
    return hashlib.sha256(value.encode("utf-8")).digest()


def hmac_sha256(key: bytes, data: bytes) -> bytes:
    return hmac.new(key, data, hashlib.sha256).digest()


def build_keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    blocks = bytearray()
    counter = 0
    while len(blocks) < length:
        counter_bytes = counter.to_bytes(4, "big")
        blocks.extend(hmac_sha256(key, nonce + counter_bytes))
        counter += 1
    return bytes(blocks[:length])


def xor_bytes(left: bytes, right: bytes) -> bytes:
    return bytes(a ^ b for a, b in zip(left, right))


def decrypt_api_data(envelope: dict, key_material: str, path: str, method: str):
    if envelope["alg"] != "HMAC-SHA256-STREAM-V1":
        raise ValueError("不支持的响应加密算法")
    if envelope["ver"] != "resp-data-v1":
        raise ValueError("不支持的响应加密版本")

    key = sha256_bytes(key_material)
    nonce = base64.b64decode(envelope["nonce"])
    ciphertext = base64.b64decode(envelope["ciphertext"])
    tag = base64.b64decode(envelope["tag"])
    aad = f"{path}|{method.upper()}|resp-data-v1".encode("utf-8")

    expected_tag = hmac_sha256(key, aad + nonce + ciphertext)
    if not hmac.compare_digest(expected_tag, tag):
        raise ValueError("响应密文校验失败")

    keystream = build_keystream(key, nonce, len(ciphertext))
    plaintext = xor_bytes(ciphertext, keystream)
    return json.loads(plaintext.decode("utf-8"))
```

## Python 联调示例

```python
import requests


BASE_URL = "http://127.0.0.1:8000"


def test_encrypt_and_login():
    username = "5009992233"
    password = "123456"

    encrypt_resp = requests.post(
        f"{BASE_URL}/api/auth/test-encrypt",
        json={
            "username": username,
            "password": password,
        },
        timeout=10,
    )
    encrypt_resp.raise_for_status()
    encrypt_json = encrypt_resp.json()
    encrypt_data = encrypt_json["data"]

    login_resp = requests.post(
        f"{BASE_URL}/api/auth/login",
        json=encrypt_data,
        timeout=10,
    )
    login_resp.raise_for_status()
    login_json = login_resp.json()
    token = login_json["data"]["token"]

    goods_resp = requests.get(
        f"{BASE_URL}/api/goods/categories",
        params={"site_id": "5009992233"},
        headers={"Authorization": f"Bearer {token}"},
        timeout=10,
    )
    goods_resp.raise_for_status()
    goods_json = goods_resp.json()

    goods_data = decrypt_api_data(
        goods_json["data"],
        key_material=f"api-response|{token}|5009992233",
        path="/api/goods/categories",
        method="GET",
    )

    return {
        "encrypt_data": encrypt_data,
        "login_data": login_json["data"],
        "goods_data": goods_data,
    }
```
