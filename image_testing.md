# Image integration testing rules
- Always use base64-encoded images (JPEG/PNG/WEBP only), never blank/solid-colour images; images must contain real visual features (text, edges).
- Re-detect MIME after transforms; resize large images; first frame only for animations.
- For /api/youtube/video/frame: generate a JPEG with PIL showing a trade row like "EUR/USD OTC  HIGHER  $25  00:00:27" (use ImageFont.load_default(size=22)).
