import asyncio
import os
from dotenv import load_dotenv
from openai import AsyncOpenAI

load_dotenv()

async def main():
    client = AsyncOpenAI(
        api_key=os.environ["LLM_API_KEY"],
        base_url=os.environ["LLM_BASE_URL"],
    )

    print("Testing Gemini connection...")
    print("Model:", os.environ["LLM_MODEL"])

    try:
        response = await client.chat.completions.create(
            model=os.environ["LLM_MODEL"],
            messages=[
                {
                    "role": "user",
                    "content": "Say hello in one sentence."
                }
            ],
        )

        print("\nSUCCESS!")
        print(response.choices[0].message.content)

    except Exception as e:
        print("\nFAILED!")
        print(type(e).__name__)
        print(e)

if __name__ == "__main__":
    asyncio.run(main())
