"""Tests for sticker/image handling and caption fallback in signal processing."""
import sys, os, asyncio, types, pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

pytestmark = pytest.mark.anyio

# ── Mock objects ──

class FakePhoto:
    """Simulates a Telegram photo."""
    pass


class FakeSticker:
    """Simulates a Telegram sticker (static WebP)."""
    mime_type = "image/webp"


class FakeAnimatedSticker:
    """Simulates an animated TGS sticker (not raster-readable)."""
    mime_type = "application/x-tgsticker"


class FakeMessage:
    """Simulates a Telegram message."""
    def __init__(self, text="", photo=None, sticker=None, document=None):
        self.raw_text = text
        self.photo = photo
        self.sticker = sticker
        self.document = document
        self.file = None


# ── is_media detection ──

def test_is_image_detects_photo():
    from tg_media import is_image, is_media
    msg = FakeMessage(photo=FakePhoto())
    assert is_image(msg) is True
    assert is_media(msg) is True


def test_is_image_ignores_sticker():
    from tg_media import is_image
    msg = FakeMessage(sticker=FakeSticker())
    assert is_image(msg) is False


def test_is_sticker_detects_static():
    from tg_media import is_sticker, is_media
    msg = FakeMessage(sticker=FakeSticker())
    assert is_sticker(msg) is True
    assert is_media(msg) is True


def test_is_sticker_rejects_animated():
    from tg_media import is_sticker, is_media
    msg = FakeMessage(sticker=FakeAnimatedSticker())
    assert is_sticker(msg) is False
    assert is_media(msg) is False


def test_text_only_message_not_media():
    from tg_media import is_media
    msg = FakeMessage(text="hello")
    assert is_media(msg) is False


# ── engine.process_signal: image error with caption ──

@pytest.mark.anyio
async def test_image_error_with_caption_still_parses():
    """When image reading fails but caption text exists, the signal should NOT be
    immediately marked as error — it should proceed with text parsing.
    Also: when no text at all, should be error."""
    from unittest.mock import AsyncMock, patch
    import engine

    uid = "test_user_123"
    mock_settings = {
        "user_id": uid, "auto_trade": False, "channels": [],
        "tg_channels": [], "yt_channels": [], "own_channels": [],
        "strategy": "fixed", "fixed_amount": 1, "default_expiry": 60,
        "signal_tz": "Europe/Moscow", "max_simultaneous": 5,
    }

    # Case 1: With caption "С первого раза" — should NOT be error
    extra1 = {
        "image_status": "error",
        "image_error": "Ошибка чтения изображения: TimeoutError",
        "image_error_type": "TimeoutError",
    }
    with patch.object(engine, "get_settings", new_callable=AsyncMock, return_value=mock_settings), \
         patch.object(engine.db.signals, "insert_one", new_callable=AsyncMock), \
         patch.object(engine, "set_signal", new_callable=AsyncMock), \
         patch("focus.blocks", new_callable=AsyncMock, return_value=False):
        result1 = await engine.process_signal(uid, "С первого раза", chat_id="test_channel", extra=extra1)
    assert result1["status"] != "error", f"Signal with caption should not be error, got: {result1['status']} / {result1.get('note')}"

    # Case 2: No text at all — should be error
    extra2 = {
        "image_status": "error",
        "image_error": "Ошибка чтения изображения: TimeoutError",
        "image_error_type": "TimeoutError",
    }
    with patch.object(engine, "get_settings", new_callable=AsyncMock, return_value=mock_settings), \
         patch.object(engine.db.signals, "insert_one", new_callable=AsyncMock), \
         patch.object(engine, "set_signal", new_callable=AsyncMock), \
         patch("focus.blocks", new_callable=AsyncMock, return_value=False):
        result2 = await engine.process_signal(uid, "[Изображение]", chat_id="test_channel", extra=extra2)
    assert result2["status"] == "error", f"Image-only signal with no text should be error, got: {result2['status']}"


# ── normalized_image basic ──

def test_normalized_image_accepts_valid():
    """A small valid JPEG should be normalized without error."""
    from tg_media import normalized_image
    from PIL import Image
    import io
    # Create a tiny test image
    im = Image.new("RGB", (100, 100), color="red")
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    result = normalized_image(buf.getvalue())
    assert isinstance(result, str)  # base64 string
    assert len(result) > 10


def test_normalized_image_rejects_oversized():
    from tg_media import normalized_image
    with pytest.raises(ValueError, match="12 МБ"):
        normalized_image(b"\x00" * (13 * 1024 * 1024))
