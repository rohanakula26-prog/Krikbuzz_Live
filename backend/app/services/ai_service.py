"""Gemini integration boundary. Keep model calls on the backend and ground prompts in DB data."""
import os
def answer_from_match(question:str,match_state:dict)->str:
    if not os.getenv('GEMINI_API_KEY'):
        return 'Gemini is not configured. Only deterministic answers from the demo match state are available.'
    return 'Gemini credentials detected. Add the current Google Gen AI SDK client and grounded prompt policy here before enabling model responses.'
