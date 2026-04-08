import anthropic

client = anthropic.Anthropic(
    api_key="dummy",
    base_url="http://localhost:8669"
)

response = client.messages.create(
    model="oca/gpt-4.1",   # or whatever model OCA maps
    max_tokens=1024,
    messages=[
        {"role": "user", "content": "Who is the President of India?"}
    ],
)

print(response.content[0].text)