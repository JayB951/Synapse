import logging

from groq_text import generate_json

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

result = generate_json(
    'Return exactly this JSON object: {"status":"ok","provider":"groq"}',
    system_prompt="You are a connection test. Return only the requested JSON object.",
    max_tokens=80,
    temperature=0,
    timeout=45,
)
if result.get("status") != "ok" or result.get("provider") != "groq":
    raise RuntimeError(f"Groq válasza nem felelt meg a kapcsolatpróbának: {result!r}")
print("GROQ_CONNECTION_TEST=SUCCESS")
print("GROQ_MODEL_TESTED=successfully")
