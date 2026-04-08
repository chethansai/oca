import asyncio
from skyvern import Skyvern

async def main():

    agent = Skyvern(
        model="oca/gpt-5.4",
        openai_api_key="dummy",
        base_url="http://192.168.29.99:8669/v1"
    )

    prompt = "Who is the president of India?"

    result = await agent.run_task(prompt=prompt)

    print(result)

asyncio.run(main())