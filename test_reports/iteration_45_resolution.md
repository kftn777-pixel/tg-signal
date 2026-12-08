# Iteration 45 — verified resolution (2026-12-08)

- The helper ZIP accepts only exact origins from backend CORS_ORIGINS; wildcard is not accepted. Validation precedes token creation.
- Preview CORS_ORIGINS now contains the actual preview origin read from the frontend environment. Other environments must configure their own explicit trusted origin.
- Re-ran existing agent-authored tests in the foreground; no new hand-written verification scripts:
  - test_iter44_safety.py excluding already-verified real vision call: **11 passed** → pytest/iter44_final.xml.
  - test_iter45_wallet.py: **11 passed** → pytest/iter45_wallet_final.xml.
  - test_iter45_public.py: **8 passed**, including generated extension worker and unconfigured-origin rejection → pytest/iter45_public_fixed.xml.
- Total **30/30 passed**. Original reports remain unchanged as historical evidence.
- Real AI text training was exercised; prior vision test passed. Broker, Telethon and Chrome transports were mocked deliberately. No broker order, real wallet connection, Railway write or production deployment occurred.
- Manual installed-helper/open-tab capture and live GOODTRADE delivery remain user-validation steps, not claimed as verified.