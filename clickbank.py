import time
import json
from openai import OpenAI
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from webdriver_manager.chrome import ChromeDriverManager


# -----------------------------
# GPT CLIENT
# -----------------------------

client = OpenAI(
    api_key="dummy",
    base_url="http://localhost:8669/v1"
)


def extract_text_response(response):
    if not isinstance(response, str):
        return response.choices[0].message.content

    if "data:" not in response:
        return response

    chunks = []
    for line in response.splitlines():
        line = line.strip()
        if not line.startswith("data:"):
            continue

        payload = line[5:].strip()
        if not payload or payload == "[DONE]":
            continue

        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            continue

        for choice in data.get("choices", []):
            delta = choice.get("delta", {})
            content = delta.get("content")
            if content:
                chunks.append(content)

    return "".join(chunks).strip() or response


def create_driver():
    options = webdriver.ChromeOptions()
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--start-maximized")

    service = Service(ChromeDriverManager().install())
    return webdriver.Chrome(service=service, options=options)


def scrape_amazon(topic):
    driver = create_driver()

    try:
        wait = WebDriverWait(driver, 20)
        driver.get("https://www.amazon.com")

        search = wait.until(
            EC.presence_of_element_located((By.ID, "twotabsearchtextbox"))
        )
        search.clear()
        search.send_keys(topic)
        search.send_keys(Keys.RETURN)

        wait.until(
            EC.presence_of_all_elements_located(
                (By.CSS_SELECTOR, "[data-component-type='s-search-result']")
            )
        )
        time.sleep(2)

        books = driver.find_elements(By.CSS_SELECTOR, "[data-component-type='s-search-result']")
        results = []

        for book in books:
            try:
                title = book.find_element(By.CSS_SELECTOR, "h2 span").text.strip()

                author_elements = book.find_elements(
                    By.CSS_SELECTOR,
                    ".a-row.a-size-base.a-color-secondary"
                )
                author = author_elements[0].text.strip() if author_elements else "Unknown"

                rating_elements = book.find_elements(By.CSS_SELECTOR, ".a-icon-alt")
                rating = rating_elements[0].text.strip() if rating_elements else "No rating"

                review_elements = book.find_elements(By.CSS_SELECTOR, ".a-size-base.s-underline-text")
                review_text = review_elements[0].text.strip().replace(",", "") if review_elements else "0"
                reviews = int(review_text) if review_text.isdigit() else 0

                results.append({
                    "title": title,
                    "author": author,
                    "rating": rating,
                    "reviews": reviews
                })
            except Exception:
                continue

        return results
    finally:
        driver.quit()


topic = "personal finance for beginners"
results = scrape_amazon(topic)

filtered_books = [b for b in results if b["reviews"] > 100]

if not filtered_books:
    filtered_books = results[:5]

print("\nBooks with demand:\n")

for b in filtered_books:
    print(b)


# -----------------------------
# SEND DATA TO GPT
# -----------------------------

prompt = f"""
Analyze these Amazon books.

Find:
1. Why people buy these books
2. Opportunities for a better book
3. Possible niche ideas

Books:
{filtered_books}
"""


response = client.chat.completions.create(
    model="oca/gpt-5.4",
    messages=[
        {"role":"user","content":prompt}
    ]
)

print("\n\nAI Analysis:\n")
print(extract_text_response(response))