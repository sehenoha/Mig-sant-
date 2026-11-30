import keyboard
import asyncio
import sounddevice as sd
from mistralai.client import Mistral
from mistralai.client.models import (
    AudioFormat,
    RealtimeTranscriptionError,
    TranscriptionStreamDone,
    TranscriptionStreamTextDelta,
)
import os, certifi
os.environ["SSL_CERT_FILE"] = certifi.where()


client = Mistral(api_key="mstrl_XdxCqJ9552muPOywIoYt90vmgt7PkChd_3Htu1r")


SAMPLE_RATE = 16000
CHUNK_MS = 100 


async def mic_chunks():
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[bytes] = asyncio.Queue()

    def callback(indata, frames, time_info, status):
        loop.call_soon_threadsafe(queue.put_nowait, indata.tobytes())

    with sd.InputStream(
        samplerate=SAMPLE_RATE,
        channels=1,
        dtype="int16",
        blocksize=int(SAMPLE_RATE * CHUNK_MS / 1000),
        callback=callback,
    ):
        while not keyboard.is_pressed("esc"):
            yield await queue.get()


async def main():
    input("Appuyez sur Entrée pour parler")
    phrase = ""
    
    async for event in client.audio.realtime.transcribe_stream(
        mic_chunks(),
        model="voxtral-mini-transcribe-realtime-3",
        audio_format=AudioFormat(encoding="pcm_s16le", sample_rate=SAMPLE_RATE),
    ):
        if isinstance(event, TranscriptionStreamTextDelta):
            
            if event.text[-1] == '.' or event.text[-1] == '?' or len(phrase.split()) > 15 :
                phrase += event.text
                yield phrase
                phrase = ""
            else :
                phrase += event.text
        elif isinstance(event, TranscriptionStreamDone):
            print(f"\n\nFinal transcript: {event.text}")
        elif isinstance(event, RealtimeTranscriptionError):
            print(f"\nError: {event.error.message}")


async def consume_main():
    async for phrase_victime in main():
        trad_fr = client.chat.complete(
            model="mistral-medium-latest",
            messages=[
                {"role": "system", "content": "Tu es un traducteur. Traduis en français sans commentaire."},
                {"role": "user", "content": phrase_victime}
            ]
        )
        phrase_fr = trad_fr.choices[0].message.content
        print(f"Phrase complète : {phrase_fr}")

asyncio.run(consume_main())

#print(event.text, end="", flush=True)
#event.text == "." or event.text == "?" :