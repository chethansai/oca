from openai import OpenAI

client = OpenAI(
    api_key="dummy",  # Not used, but required by SDK
    base_url="http://localhost:8669/v1"
)

response = client.chat.completions.create(
    model="oca/gpt-5.4",
    messages=[{"role": "user", "content": "who is president o of india!"}],
    stream=True
)

for chunk in response:
    print(chunk.choices[0].delta.content, end="")