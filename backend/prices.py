import logging
import httpx

log = logging.getLogger("prices")

CRYPTO = {"BTC", "ETH", "LTC", "XRP", "SOL", "DOGE", "BNB", "ADA", "DOT", "TRX", "LINK", "AVAX", "MATIC", "TON", "BCH", "DASH"}


FUTURES = {"XAUUSD": "GC=F", "XAGUSD": "SI=F", "UKBRENT": "BZ=F", "USCRUDE": "CL=F", "XNGUSD": "NG=F", "XPTUSD": "PL=F", "XPDUSD": "PA=F"}


def yahoo_symbol(asset: str) -> str:
    if asset in FUTURES:
        return FUTURES[asset]
    if asset.startswith("#"):
        return asset[1:]
    base = asset[:-3]
    if asset.endswith("USD") and base in CRYPTO:
        return f"{base}-USD"
    if len(asset) == 6 and asset.isalpha():
        return f"{asset}=X"
    return asset


async def market_price(asset: str):
    base = asset[:-3]
    async with httpx.AsyncClient(timeout=10, headers={"User-Agent": "Mozilla/5.0"}) as c:
        if asset.endswith("USD") and base in CRYPTO:
            r = await c.get(f"https://api.coinbase.com/v2/prices/{base}-USD/spot")
            if r.status_code == 200:
                return float(r.json()["data"]["amount"]), "coinbase"
        r = await c.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{yahoo_symbol(asset)}?interval=1m&range=1d")
        r.raise_for_status()
        return float(r.json()["chart"]["result"][0]["meta"]["regularMarketPrice"]), "yahoo"


async def get_price(po, po_asset: str, plain_asset: str):
    """Returns (price, source)."""
    if po.connected:
        try:
            p = await po.last_price(po_asset)
            if p:
                return p, "pocket"
        except Exception as e:
            log.warning("PO price failed %s: %s", po_asset, e)
    try:
        return await market_price(plain_asset)
    except Exception as e:
        log.warning("market price failed %s: %s", plain_asset, e)
        return None, None


async def get_payout(po, po_asset: str, default: int) -> int:
    if po.connected:
        try:
            p = await po.payout(po_asset)
            if p:
                return int(p)
        except Exception:
            pass
    return default
