from openai import OpenAI
import requests, os, time, urllib.parse

client = OpenAI(
    api_key="dummy",
    base_url="http://localhost:8669/v1"
)

OUTPUT_DIR = "./generated_images"
os.makedirs(OUTPUT_DIR, exist_ok=True)


def llm(prompt: str) -> str:
    """Stream response and collect full text — matches your working script."""
    response = client.chat.completions.create(
        model="oca/gpt-5.4",
        messages=[{"role": "user", "content": prompt}],
        stream=True   # ← MUST be True for your proxy
    )
    result = ""
    for chunk in response:
        delta = chunk.choices[0].delta.content
        if delta:
            result += delta
    return result.strip()


def enhance_prompt(idea: str) -> str:
    print(f"  🤖 Enhancing prompt via GPT-5.4...")
    enhanced = llm(
        f"Convert this idea into a detailed image generation prompt (max 150 words, vivid, specific):\n\nIDEA: {idea}\n\nReturn ONLY the prompt text, nothing else."
    )
    return enhanced


def generate_image(prompt: str, filename: str, width=1024, height=1024) -> str:
    """Pollinations.ai — free, no API key needed."""
    encoded = urllib.parse.quote(prompt)
    url = f"https://image.pollinations.ai/prompt/{encoded}?width={width}&height={height}&nologo=true&seed={int(time.time())}"

    print(f"  🎨 Generating image...")
    print(f"  📝 Prompt: {prompt[:80]}...")

    r = requests.get(url, timeout=90)

    if r.status_code == 200:
        filepath = os.path.join(OUTPUT_DIR, filename)
        with open(filepath, "wb") as f:
            f.write(r.content)
        print(f"  ✅ Saved → {filepath}")
        return filepath
    else:
        print(f"  ❌ Failed: HTTP {r.status_code}")
        return None


def ai_image(idea: str, filename: str = None, enhance: bool = True):
    print(f"\n{'='*55}")
    print(f"  💡 Idea: {idea}")

    # Use GPT to enhance OR use idea directly
    prompt = enhance_prompt(idea) if enhance else idea
    print(f"  ✨ Final prompt: {prompt[:100]}")

    if not filename:
        filename = idea[:30].replace(" ", "_").replace("/", "-") + ".png"

    return generate_image(prompt, filename)


# ── RUN ───────────────────────────────────────────────────────────────────────

if __name__ == "__main__":

    # Single test
    ai_image("a futuristic Hyderabad cityscape at night with neon lights")

    # Batch
    ideas = [
        "Indian bride in traditional Kanjeevaram saree golden jewelry",
        "robot trading stocks on Dalal Street Mumbai cinematic",
        "cozy chai stall in monsoon rain Indian street warm bokeh",
    ]

    for i, idea in enumerate(ideas):
        ai_image(idea, filename=f"batch_{i+1}.png")
        time.sleep(3)

    print(f"\n✅ All done! Check ./{OUTPUT_DIR}/ folder")