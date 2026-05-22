"""M1.1：operator token rotation
M1 内仅 stub；实际 rotation 走 M1.1 独立 PR。
"""
import asyncio, asyncpg, bcrypt, secrets, sys

from apps.bot8p.auth_operator import BCRYPT_ROUNDS  # 单一来源，须与 dummy hash 同 cost


async def rotate_one(operator_id: str):
    new_token = secrets.token_urlsafe(32)
    bcrypt_hash = bcrypt.hashpw(
        new_token.encode(), bcrypt.gensalt(rounds=BCRYPT_ROUNDS)
    ).decode()
    # TODO(M1.1): UPDATE bot8p_operators SET token_bcrypt=$1 WHERE operator_id=$2
    _ = bcrypt_hash
    print(f"new token for {operator_id}: {new_token}", file=sys.stderr)


if __name__ == "__main__":
    asyncio.run(rotate_one(sys.argv[1]))
