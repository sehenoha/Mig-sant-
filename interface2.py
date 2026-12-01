import gradio as gr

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


client = Mistral("mstrl_qVm8onxQnvTOIFtousbs6IF87Gt1MBD4_1gQNUu")
SAMPLE_RATE = 16000
CHUNK_MS = 100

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
stop_event = asyncio.Event()

def arret():
    stop_event.set()


async def main(qui_parle):
    phrase = ""
    # Crée un signal d'arrêt déclenché par la prochaine touche Entrée

    print(f"{qui_parle} (Cliquer stop pour arrêter) : ", end="", flush=True)

    async for event in client.audio.realtime.transcribe_stream(
        mic_chunks(stop_event),
        model="voxtral-mini-transcribe-realtime-3",
        audio_format=AudioFormat(encoding="pcm_s16le", sample_rate=SAMPLE_RATE),
    ):
        if isinstance(event, TranscriptionStreamTextDelta):
            print(event.text, end="", flush=True)
            if event.text[-1]=="." or event.text[-1]=="?" :
                phrase += event.text
                yield phrase
                #print(len(phrase))
                phrase = ""
            else :
                phrase += event.text
        elif isinstance(event, TranscriptionStreamDone):
            print(f"\n\nFinal transcript: {event.text}")
        elif isinstance(event, RealtimeTranscriptionError):
            print(f"\nError: {event.error.message}")
   

    
audios=asyncio.Queue()

    #Victime parle

async def consume_main_vic(qui_parle):
    global langue_victime, id_v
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
            audio_path = "pour_med.mp3"
            text_victime_original = texte_final
            detect_langue = client.chat.complete(
                    model="mistral-small-latest",
                    messages=[
                        {"role": "system", "content": "Réponds uniquement par le code de la langue du texte (ex: en, fr, de, ). Un seul mot, sans ponctuation."},
                        {"role": "user", "content": text_victime_original}
                    ]
                )
            langue_victime = detect_langue.choices[0].message.content.strip() 
            page = client.audio.voices.search(
                    language=[langue_victime],
                    )
            id_v=(page.result.data[0]).id         
    return (texte_final, traducting, audio_path)

async def consume_main_med(qui_parle):
        traducting=""
        async for phrase_med in main(qui_parle):
            trad = client.chat.complete(
                model="mistral-medium-latest",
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
            input=phrase_trad,
            voice_id=id_v,
            response_format="mp3",
            stream=False,
        )
            with open("pour_victime.mp3", "wb") as f:
                f.write(base64.b64decode(audio_etranger.audio_data))
            os.startfile("pour_victime.mp3")
            audio_path = "pour_victime.mp3"
        return traducting, audio_path 

def vic_to_med():
    return asyncio.run(consume_main_vic("Victime"))

def med_to_vic():
    return asyncio.run(consume_main_med("Medecin"))

        

        

with gr.Blocks() as demo:

    btn_start_victime = gr.Button("Écouter victime")
    btn_start_medecin = gr.Button("Écouter médecin")
    btn_arret = gr.Button("Arrêter")
    text_victime_original = gr.Button("Paroles victime")
    text_trad_victime = gr.Textbox("Traduction victime")
    text_trad_medecin = gr.Textbox("Traduction médecin")
    audio = gr.Audio(label="Audio TTS", type="filepath") 
    btn_start_victime.click(fn=vic_to_med, inputs = [], outputs = [text_trad_medecin, audio])
    btn_start_medecin.click(fn=consume_main_vic, inputs = [], outputs = [text_victime_original, text_trad_victime, audio])
    btn_arret.click(arret,inputs=[],outputs=[])

demo.launch(share=True)