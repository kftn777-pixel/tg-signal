"""Tests for all Telegram media types: sticker, GIF, video, voice, audio, documents."""
import sys, os, io, pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

pytestmark = pytest.mark.anyio

# ── Mock Telegram message objects ──

class FakePhoto:
    pass

class FakeSticker:
    mime_type = "image/webp"

class FakeAnimatedSticker:
    mime_type = "application/x-tgsticker"

class FakeVideoSticker:
    mime_type = "video/webm"

class FakeVoice:
    pass

class FakeAudio:
    pass

class FakeGif:
    pass

class FakeVideo:
    pass

class FakeVideoNote:
    pass

class FakeDoc:
    def __init__(self, mime="application/pdf"):
        self.mime_type = mime

class Msg:
    def __init__(self, text="", photo=None, sticker=None, document=None,
                 voice=None, audio=None, gif=None, video=None, video_note=None):
        self.raw_text = text
        self.photo = photo
        self.sticker = sticker
        self.document = document
        self.voice = voice
        self.audio = audio
        self.gif = gif
        self.video = video
        self.video_note = video_note
        self.file = None


# ── classify() tests ──

def test_classify_photo():
    from tg_media import classify
    assert classify(Msg(photo=FakePhoto())) == "visual"

def test_classify_static_sticker():
    from tg_media import classify
    assert classify(Msg(sticker=FakeSticker())) == "visual"

def test_classify_animated_sticker():
    from tg_media import classify
    assert classify(Msg(sticker=FakeAnimatedSticker())) == "visual"

def test_classify_video_sticker():
    from tg_media import classify
    assert classify(Msg(sticker=FakeVideoSticker())) == "visual"

def test_classify_gif():
    from tg_media import classify
    assert classify(Msg(gif=FakeGif())) == "visual"

def test_classify_video():
    from tg_media import classify
    assert classify(Msg(video=FakeVideo())) == "visual"

def test_classify_video_note():
    from tg_media import classify
    assert classify(Msg(video_note=FakeVideoNote())) == "visual"

def test_classify_voice():
    from tg_media import classify
    assert classify(Msg(voice=FakeVoice())) == "audio"

def test_classify_audio():
    from tg_media import classify
    assert classify(Msg(audio=FakeAudio())) == "audio"

def test_classify_pdf_doc():
    from tg_media import classify
    assert classify(Msg(document=FakeDoc("application/pdf"))) == "other"

def test_classify_video_doc():
    from tg_media import classify
    assert classify(Msg(document=FakeDoc("video/mp4"))) == "visual"

def test_classify_audio_doc():
    from tg_media import classify
    assert classify(Msg(document=FakeDoc("audio/mpeg"))) == "audio"

def test_classify_text_only():
    from tg_media import classify
    assert classify(Msg(text="hello")) is None

def test_has_media():
    from tg_media import has_media
    assert has_media(Msg(photo=FakePhoto())) is True
    assert has_media(Msg(voice=FakeVoice())) is True
    assert has_media(Msg(sticker=FakeAnimatedSticker())) is True
    assert has_media(Msg(text="hello")) is False


# ── normalized_image ──

def test_normalized_image_valid():
    from tg_media import normalized_image
    from PIL import Image
    im = Image.new("RGB", (100, 100), color="red")
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    result = normalized_image(buf.getvalue())
    assert isinstance(result, str) and len(result) > 10

def test_normalized_image_rejects_oversized():
    from tg_media import normalized_image
    with pytest.raises(ValueError, match="12 МБ"):
        normalized_image(b"\x00" * (13 * 1024 * 1024))


# ── extract_frame (ffmpeg) ──

async def test_extract_frame_from_gif():
    """Create a minimal GIF and extract first frame."""
    from tg_media import extract_frame
    from PIL import Image
    buf = io.BytesIO()
    frames = [Image.new("RGB", (10, 10), c) for c in ("red", "blue")]
    frames[0].save(buf, format="GIF", save_all=True, append_images=frames[1:], duration=100, loop=0)
    png_data = await extract_frame(buf.getvalue())
    assert len(png_data) > 0
    im = Image.open(io.BytesIO(png_data))
    assert im.format == "PNG"


# ── engine: image error with caption still parses ──

async def test_image_error_with_caption_still_parses():
    """Image error + caption text → signal should NOT be hard error; text parses."""
    from unittest.mock import AsyncMock, patch
    import engine
    uid = "test_user_123"
    mock_settings = {
        "user_id": uid, "auto_trade": False, "channels": [],
        "tg_channels": [], "yt_channels": [], "own_channels": [],
        "strategy": "fixed", "fixed_amount": 1, "default_expiry": 60,
        "signal_tz": "Europe/Moscow", "max_simultaneous": 5,
    }
    extra = {"image_status": "error", "image_error": "Timeout", "image_error_type": "TimeoutError"}
    with patch.object(engine, "get_settings", new_callable=AsyncMock, return_value=mock_settings), \
         patch.object(engine.db.signals, "insert_one", new_callable=AsyncMock), \
         patch.object(engine, "set_signal", new_callable=AsyncMock), \
         patch("focus.blocks", new_callable=AsyncMock, return_value=False):
        # With caption → not error
        r1 = await engine.process_signal(uid, "С первого раза", chat_id="ch", extra=extra)
        assert r1["status"] != "error"
        # No text → error
        r2 = await engine.process_signal(uid, "[Медиа]", chat_id="ch", extra=extra)
        assert r2["status"] == "error"
