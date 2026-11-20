import asyncio, base64, io, time, uuid, os, sys
sys.path.insert(0, '/app/backend')
from dotenv import load_dotenv; load_dotenv('/app/backend/.env')
from PIL import Image, ImageDraw, ImageFont
from emergentintegrations.llm.chat import ImageContent, LlmChat, UserMessage
import video
im=Image.new('RGB',(560,240),(25,27,35)); d=ImageDraw.Draw(im); f=ImageFont.load_default(size=22)
d.text((15,10),"Balance: $1,000.00",fill=(230,230,230),font=f); d.text((15,60),"GBP/JPY OTC  LOWER  $20  00:00:14",fill=(255,70,70),font=f)
b=io.BytesIO(); im.save(b,'JPEG'); b64=base64.b64encode(b.getvalue()).decode()
async def main():
    for m in sys.argv[1:]:
        for i in range(2):
            t=time.time()
            try:
                chat=LlmChat(api_key=os.environ["EMERGENT_LLM_KEY"], session_id=str(uuid.uuid4()), system_message=video.SYS).with_model("gemini", m)
                r=await chat.send_message(UserMessage(text="Open trades on this screen?", file_contents=[ImageContent(image_base64=b64)]))
                print(m, round(time.time()-t,2), r[:140].replace("\n"," "), flush=True)
            except Exception as e: print(m,'ERR',str(e)[:100], flush=True)
asyncio.run(main())
