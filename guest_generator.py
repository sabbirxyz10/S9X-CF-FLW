# guest_generator.py
"""
তোমার account_generator.py-কে কল করে গেস্ট অ্যাকাউন্ট জেনারেট করে।
"""
import asyncio
from account_generator import AccountGenerator


async def generate_guest_accounts(count: int, prefix: str = "S9X", region: str = "BD"):
    """
    AccountGenerator.generate_batch() কল করে count টা অ্যাকাউন্ট বানায়।
    ব্লকিং কল, তাই executor-এ চালাই।
    """
    loop = asyncio.get_running_loop()

    def _run_batch():
        return AccountGenerator.generate_batch(
            count=count,
            region=region,
            prefix=prefix,
            active_mode=True,
            max_workers=50,
        )

    results = await loop.run_in_executor(None, _run_batch)

    out = []
    for r in results:
        if not isinstance(r, dict):
            continue
        out.append({
            "uid": str(r.get("uid")),
            "password": r.get("password", ""),
            "name": r.get("Account_name", ""),
            "region": (r.get("region") or region).upper(),
            "jwt_token": r.get("jwt_token", ""),
        })
    return out