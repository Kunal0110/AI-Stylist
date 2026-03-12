import os
import json
from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()
api_key = os.getenv("GROQ_API_KEY")
client = OpenAI(base_url="https://api.groq.com/openai/v1", api_key=api_key)

try:
    response = client.chat.completions.create(
        model="llama-[unknown]-vision", # I will test different models
    )
except Exception as e:
    pass

try:
    models = client.models.list()
    print("Available Groq models:")
    for m in models.data:
        if 'vision' in m.id or 'llama-4' in m.id or 'scout' in m.id:
            print("-", m.id)
except Exception as e:
    print(e)
