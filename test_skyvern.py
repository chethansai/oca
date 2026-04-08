import asyncio
from skyvern import Skyvern

async def main():
    agent = Skyvern(
        api_key="dummy",
        base_url="http://localhost:8000"
    )

    prompt = "Open wikipedia.org and find who is the president of India"
    result = await agent.run_task(prompt=prompt)

    print(result)

asyncio.run(main())