# Current image integration verification
- Use base64-encoded PNG/JPEG/WEBP containing real visual features; never blank images or SVG.
- Re-detect format after conversion; extract the first frame of animated images and resize oversized images.
- Test Telegram captionless photo, image document, first session image, album ordering, duplicate delivery, OCR failure and caption+image.
- Never submit broker orders in these tests. Mock broker reads explicitly; verify genuine AI image/text recognition separately when the configured integration is available.
# Image integration testing rules
- Always use base64-encoded images (JPEG/PNG/WEBP only), never blank/solid-colour images; images must contain real visual features (text, edges).
- Re-detect MIME after transforms; resize large images; first frame only for animations.
- For /api/youtube/video/frame: generate a JPEG with PIL showing a trade row like "EUR/USD OTC  HIGHER  $25  00:00:27" (use ImageFont.load_default(size=22)).
