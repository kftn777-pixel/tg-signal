import asyncio, json, os, re, uuid
from dotenv import load_dotenv
from emergentintegrations.llm.chat import LlmChat, UserMessage

load_dotenv("/app/backend/.env")
OUT = "/app/backend/i18n_en.json"
SYS = ("You translate UI strings of a trading-signals web app (Telegram signals, Pocket Option binary options, "
       "martingale 'перекрытие' = 'overlap', 'сигнал' = 'signal', 'сд' = 'tr' (trades), 'с' after numbers = 's' seconds, "
       "'демо' = 'demo', 'реал' = 'real') from Russian to concise natural English. Fragments may start/end mid-sentence "
       "(other values are inserted around them) — keep leading/trailing punctuation, symbols, emoji, spaces and casing style "
       "(UPPERCASE stays UPPERCASE). Return ONLY a JSON object mapping each input string to its English translation.")


async def batch(items):
    chat = LlmChat(api_key=os.environ["EMERGENT_LLM_KEY"], session_id=f"i18n-{uuid.uuid4()}", system_message=SYS).with_model("openai", "gpt-5.4-mini")
    raw = await chat.send_message(UserMessage(text=json.dumps(items, ensure_ascii=False)))
    m = re.search(r"\{.*\}", raw, re.S)
    return json.loads(m.group(0)) if m else {}


async def main():
    frags = json.load(open("/tmp/frags.json"))
    done = json.load(open(OUT)) if os.path.exists(OUT) else {}
    todo = [f for f in frags if f not in done and len(f) > 1]
    chunks = [todo[i:i + 60] for i in range(0, len(todo), 25)]
    for res in await asyncio.gather(*(batch(c) for c in chunks), return_exceptions=True):
        if isinstance(res, dict):
            done.update({k: v for k, v in res.items() if k in frags and isinstance(v, str)})
    json.dump(dict(sorted(done.items())), open(OUT, "w"), ensure_ascii=False, indent=1)
    print(len(done), "of", len(frags))

asyncio.run(main())
