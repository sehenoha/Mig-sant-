import keyboard
import os
import base64
import numpy as np
import sounddevice as sd
from scipy.io.wavfile import write
from mistralai.client import Mistral
from mistralai.client.models import (
    AudioFormat,
    RealtimeTranscriptionError,
    TranscriptionStreamDone,
    TranscriptionStreamTextDelta,
)

import subprocess, sys
import asyncio
import wave

import threading
from mutagen.mp3 import MP3

#print(1)

client = Mistral(api_key="mstrl_JuPlHcO4P4I4Lf1qRAzt1gZK0oEQICow_3cGOe2")
SAMPLE_RATE = 16000
CHUNK_MS = 100


class AsyncTimedIterable:
    def __init__(self, iterable, timeout=0):
        class AsyncTimedIterator:
            def __init__(self):
                self._iterator = iterable.__aiter__()
                
            async def __anext__(self):
                try:
                    result = await asyncio.wait_for(self._iterator.__anext__(),int(timeout))
                    if not result:
                        raise StopAsyncIteration
                    return result
                except asyncio.TimeoutError as e:
                    raise e
        self._factory = AsyncTimedIterator
    
    def __aiter__(self):
        return self._factory()

#print(2)
def mutagen_length(path):
    try:
        audio = MP3(path)
        length = audio.info.length
        return length
    except:
        return None

async def mic_chunks(stop_event):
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
        while not stop_event.is_set():
            try:
                yield await asyncio.wait_for(queue.get(), timeout=0.1)
            except asyncio.TimeoutError:
                continue

#print(3)

async def main(qui_parle):
    input(f"\nAppuyez sur Entrée pour parler ({qui_parle})")
    phrase = ""
    # Crée un signal d'arrêt déclenché par la prochaine touche Entrée
    stop_event = asyncio.Event()
    async def attendre_arret():
        await asyncio.to_thread(input)
        stop_event.set()

    asyncio.create_task(attendre_arret())
    print(f"{qui_parle} (Entrée pour arrêter) : ", end="", flush=True)

    timed_iter = AsyncTimedIterable(client.audio.realtime.transcribe_stream(
                    mic_chunks(stop_event),
                    model="voxtral-mini-transcribe-realtime-3",
                    audio_format=AudioFormat(encoding="pcm_s16le", sample_rate=SAMPLE_RATE),),4)
    
    
    async for event in timed_iter:
        if isinstance(event, TranscriptionStreamTextDelta):
            print(event.text, end="", flush=True)
                            
            if event.text[-1]=="." or event.text[-1]=="?":
                phrase += event.text
                yield phrase
                print(len(phrase))
                phrase = ""
            else:
                phrase += event.text
        elif isinstance(event, TranscriptionStreamDone):
            print(f"\n\nFinal transcript: {event.text}")
        elif isinstance(event, RealtimeTranscriptionError):
            print(f"\nError: {event.error.message}")
        


while True :
    print(1)
    #Speech to text victime et traduction
    audios=asyncio.Queue()
    async def consume_main_vic(qui_parle):
        traducting=""
        texte_final=""
        async for phrase_victime in main(qui_parle):
            texte_final+=phrase_victime
            trad_fr = client.chat.complete(
                model="mistral-small-latest",
                messages=[
                    {"role": "system", "content": "Tu es un traducteur. Traduis en français sans commentaire."},
                    {"role": "user", "content": "Translate what I'm saying"},
                    {"role": "assistant", "content": "Traduis ce que je suis en train de dire"},
                    {"role": "user", "content": phrase_victime}
                ]
            )
            phrase_fr = trad_fr.choices[0].message.content
            print("\n")
            
            print(f"Traduction : {phrase_fr}")
            traducting+=phrase_fr
            
            #TTS pour médecin

            audio_fr = client.audio.speech.complete(
            model="voxtral-mini-tts-3",
            input=f"[pace=very-fast]{phrase_fr}",
            voice_id="voice_3137",
            response_format="mp3",
            stream=False,
            )
            await audios.put(audio_fr)
            print(audios.qsize())
        
            while not audios.empty():
                print("témoin")
                audio=await asyncio.wait_for(audios.get(), timeout=0.1)
                with open("pour_med.mp3", "wb") as f:
                    f.write(base64.b64decode(audio.audio_data))
                opener = "open" if sys.platform == "darwin" else "xdg-open"
                subprocess.call([opener, "pour_med.mp3"])
                await asyncio.sleep(mutagen_length("pour_med.mp3"))
        

        return texte_final,traducting 


    text_victime_original, trad_victime = asyncio.run(consume_main_vic("Victime"))
    print(f"Traduction (victime):{trad_victime}")

#Speech to text med
    detect_langue = client.chat.complete(
        model="mistral-small-latest",
        messages=[
            {"role": "system", "content": "Réponds uniquement par le code de la langue du texte (ex: en, fr, de, ). Un seul mot, sans ponctuation."},
            {"role": "user", "content": text_victime_original}
        ]
    )
    langue_victime = detect_langue.choices[0].message.content.strip()
    print(langue_victime)
    
    page = client.audio.voices.search(
        language=[langue_victime],
        )
    id_v=(page.result.data[0]).id
    
    
    async def consume_main_med(qui_parle):
        traducting=""
        async for phrase_med in main(qui_parle):
            trad = client.chat.complete(
                model="mistral-small-latest",
                messages=[
                    {"role": "system", "content": f"Tu es un traducteur. Traduis le texte de l'utilisateur en la langue dont le code iso639-1 {langue_victime}. Ne renvoie que la traduction, sans commentaire."},
                    {"role": "user", "content": phrase_med}
                ],
                temperature=0
            )
            phrase_trad = trad.choices[0].message.content
            print("\n")
            print(f"Traduction : {phrase_trad}")
            traducting+=phrase_trad

            audio_etranger = client.audio.speech.complete(
            model="voxtral-mini-tts-3",
            input=f"[pace=fast]{phrase_trad}",
            voice_id=id_v,
            response_format="mp3",
            stream=False,
        )

            await audios.put(audio_etranger)
            print(audios.qsize())
            
            while not audios.empty():
                print("témoin")
                audio=await asyncio.wait_for(audios.get(), timeout=0.1)
                with open("pour_victime.mp3", "wb") as f:
                    f.write(base64.b64decode(audio.audio_data))
                opener = "open" if sys.platform == "darwin" else "xdg-open"
                subprocess.call([opener, "pour_victime.mp3"])
                await asyncio.sleep(mutagen_length("pour_victime.mp3"))
        return traducting 


    trad_med = asyncio.run(consume_main_med("Médecin"))
    print(f"Traduction (médecin):{trad_med}")