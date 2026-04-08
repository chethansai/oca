import asyncio
from skyvern import Skyvern

async def main():

    agent = Skyvern(
        api_key="dummy",
        base_url="http://localhost:8669/v1"
    )

    task = "Open wikipedia.org and find who is the president of India"

    result = await agent.run(task)

    print(result)

asyncio.run(main())