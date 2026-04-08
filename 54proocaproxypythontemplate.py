# from openai import OpenAI

# client = OpenAI(
#     api_key="dummy",  # Not used, but required by SDK
#     base_url="http://localhost:8669/v1"
# )

# response = client.chat.completions.create(
#     model="oca/gpt-5.4-pro",
#     messages=[{"role": "user", "content": "who is president of india!"}],
#     stream=True
# )

# for chunk in response:
#     print(chunk.choices[0].delta.content, end="")
import requests

base = "http://localhost:8669"

# Test with the model that worked before
r = requests.post(base + "/v1/chat/completions", json={
    "model": "oca/gpt-5.4",  # known working model
    "messages": [{"role": "user", "content": "hi"}]
})
print("gpt-5.4:", r.status_code, r.text[:200])

# Test gpt-5.4-pro
r2 = requests.post(base + "/v1/chat/completions", json={
    "model": "oca/gpt-5.4-pro",
    "messages": [{"role": "user", "content": "hi"}]
})
print("gpt-5.4-pro:", r2.status_code, r2.text[:200])

# Try without streaming explicitly disabled
r3 = requests.post(base + "/v1/chat/completions", json={
    "model": "oca/gpt-5.4-pro",
    "messages": [{"role": "user", "content": "hi"}],
    "stream": False
})
print("gpt-5.4-pro (no stream):", r3.status_code, r3.text[:200])