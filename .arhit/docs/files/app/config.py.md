# app/config.py

Настройки приложения через pydantic-settings. Переменные: OPENROUTER_API_KEY, MODEL_NAME (default google/gemini-2.5-flash-preview), MAX_FILE_SIZE_MB=500, OPENROUTER_BASE_URL, PRICE_INPUT_PER_1M=0.075, PRICE_OUTPUT_PER_1M=0.30, CHUNK_DURATION_MIN=5 (длительность чанка при батчинге), MAX_OUTPUT_TOKENS=16000 (лимит токенов ответа LLM чтобы избежать обрезки JSON). Singleton через get_settings() с @lru_cache.
