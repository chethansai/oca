from openai import OpenAI

client = OpenAI(
    api_key="dummy",
    base_url="http://localhost:8669/v1"
)

models = client.models.list()
for m in models.data:
    print(m.id)