import json
import os
import time
import urllib.parse
import base64

import pyautogui
from openai import OpenAI


DEFAULT_BASE_URL = "http://localhost:8669/v1"
DEFAULT_MODEL = "oca/gpt-5.4"
DEFAULT_MAX_SCROLLS = 10


def log(message):
    print(f"[scrapingmaps] {message}")


class ModelResponse:
    def __init__(self, content):
        self.content = content


class GoogleMapsScraper:
    def __init__(self, api_key="dummy", base_url=DEFAULT_BASE_URL, model=DEFAULT_MODEL, max_scrolls=DEFAULT_MAX_SCROLLS):
        self.client = OpenAI(
            api_key=api_key or "dummy",
            base_url=base_url
        )
        self.model = model
        self.max_scrolls = max_scrolls
        self.tools_registry = []
        self.screenshot_counter = 0
        self.response_counter = 0
        self.output_dir = os.path.dirname(os.path.abspath(__file__))
        self.last_screenshot_path = None
        log(f"Initialized GoogleMapsScraper with model={self.model} base_url={base_url} max_scrolls={self.max_scrolls}")

    def _file_to_data_url(self, path):
        with open(path, "rb") as handle:
            encoded = base64.b64encode(handle.read()).decode("ascii")
        return f"data:image/png;base64,{encoded}"

    def capture_screen(self):
        log("Taking screenshot for current Google Maps view")
        screenshot = pyautogui.screenshot()
        self.screenshot_counter += 1
        screenshot_path = os.path.join(self.output_dir, f"screenshot{self.screenshot_counter}.png")
        screenshot.save(screenshot_path)
        self.last_screenshot_path = screenshot_path
        log(f"Saved screenshot to {screenshot_path}")
        return screenshot

    def get_computer_use_response(self, system_prompt, screen, user_prompt):
        combined_prompt = f"{system_prompt}\n\n{user_prompt}"
        log(f"Sending extraction prompt to model with {len(combined_prompt)} characters")
        message_content = [{"type": "text", "text": combined_prompt}]
        if self.last_screenshot_path and os.path.exists(self.last_screenshot_path):
            data_url = self._file_to_data_url(self.last_screenshot_path)
            message_content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": data_url}
                }
            )
            log(f"Attached screenshot to model request: {self.last_screenshot_path}")
        else:
            log("No saved screenshot path was available to attach to the model request")

        del screen
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "user", "content": message_content}],
            stream=True
        )
        if isinstance(response, str):
            content = response
        else:
            chunks = []
            try:
                for chunk in response:
                    choices = getattr(chunk, "choices", None) or []
                    if not choices:
                        continue
                    delta = getattr(choices[0], "delta", None)
                    if delta is None:
                        continue
                    delta_content = getattr(delta, "content", None)
                    if delta_content:
                        chunks.append(delta_content)
                content = "".join(chunks)
            except TypeError:
                choices = getattr(response, "choices", None) or []
                if choices:
                    message = getattr(choices[0], "message", None)
                    content = getattr(message, "content", "") if message else ""
                else:
                    content = str(response)

        log(f"Collected {len(content)} characters from model response stream")
        self.response_counter += 1
        response_path = os.path.join(self.output_dir, f"response{self.response_counter}.txt")
        with open(response_path, "w", encoding="utf-8") as response_file:
            response_file.write(content)
        log(f"Saved model response to {response_path}")
        return ModelResponse(content)
        
    def dynamic_tool_search(self, task):
        """
        Use GPT-5.4's tool search capability to find data extraction tools
        """
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[{
                "role": "system",
                "content": "Search available tools for: " + task
            }],
            tools=[{"type": "tool_search"}]  # Native tool search capability
        )
        return response.choices[0].message.tool_calls
    
    def extract_local_businesses(self, location, business_type):
        """
        Scrape Google Maps without API limits using visual automation
        """
        search_query = f"{business_type} in {location}"
        search_url = "https://www.google.com/maps/search/" + urllib.parse.quote_plus(search_query)
        log(f"Starting extraction for query: {search_query}")
        
        # Navigate to Google Maps
        log(f"Opening a new browser tab for Google Maps search URL: {search_url}")
        pyautogui.hotkey('ctrl', 't')
        time.sleep(0.5)
        pyautogui.write(search_url, interval=0.01)
        pyautogui.press('enter')
        log(f"Opened direct Maps search URL for query: {search_query}")
        time.sleep(10)
        
        businesses = []
        iteration = 0
        scroll_count = 0
        
        while scroll_count < self.max_scrolls:
            iteration += 1
            log(
                f"Extraction loop {iteration} started. Current businesses count: {len(businesses)}. "
                f"Scroll progress: {scroll_count}/{self.max_scrolls}"
            )
            screen = self.capture_screen()
            log("Captured screen for model analysis")
            
            system_prompt = """You are extracting business data from Google Maps.
            Extract visible business listings with: name, rating, review_count, address, phone, website_indicator.
            
            Use the 1M context window to compare against already extracted businesses to avoid duplicates.
            
            Return JSON format:
            {
                "action": "scroll|click|extract",
                "businesses": [{"name": "...", "rating": "...", ...}],
                "has_next": true/false
            }"""
            
            user_prompt = f"""
            Already extracted {len(businesses)} businesses. 
            Current list (last 20): {json.dumps(businesses[-20:])}
            
            Analyze screenshot and extract all visible business cards.
            If "Next" or page numbers visible, indicate has_next: true.
            """
            
            response = self.get_computer_use_response(system_prompt, screen, user_prompt)
            response_content = getattr(response, "content", "")
            log(f"Received model response with {len(response_content)} characters")
            
            try:
                result = json.loads(response_content)
                extracted = result.get("businesses", [])
                log(f"Parsed response successfully. Visible businesses found: {len(extracted)}. has_next={result.get('has_next', False)}")
                
                new_count = 0
                for biz in extracted:
                    if biz not in businesses:  # Deduplication
                        businesses.append(biz)
                        new_count += 1
                log(f"Added {new_count} new businesses. Total is now {len(businesses)}")
                
                if not result.get("has_next", False):
                    log("Model indicated there may be no more results, but scrolling will continue until max_scrolls is reached")
                    
                # Scroll to next set
                scroll_count += 1
                log(f"Scrolling to load the next set of results ({scroll_count}/{self.max_scrolls})")
                pyautogui.scroll(-800)
                time.sleep(2)
                
            except Exception as e:
                log(f"Parsing error: {e}")
                if response_content:
                    log(f"Raw response preview: {response_content[:500]}")
                scroll_count += 1
                log(f"Scrolling slightly and retrying after parse failure ({scroll_count}/{self.max_scrolls})")
                pyautogui.scroll(-500)
                time.sleep(2)
        
        log(f"Extraction completed with {len(businesses)} businesses after {scroll_count} scrolls")
        return businesses

# Export to CSV
def export_leads(leads, filename="leads.csv"):
    import pandas as pd
    log(f"Exporting {len(leads)} leads to {filename}")
    df = pd.DataFrame(leads)
    df.to_csv(filename, index=False)
    log(f"Exported {len(leads)} leads to {filename}")


def main():
    location = "texas"
    business_type = "plumbers"
    output_file = "plumbers_texas.csv"

    log("Starting scrapingmaps main()")
    log(f"Configured location={location}, business_type={business_type}, output_file={output_file}")

    if not location or not business_type:
        raise ValueError("Both location and business type are required.")

    scraper = GoogleMapsScraper()
    leads = scraper.extract_local_businesses(location, business_type)

    log(f"Extracted {len(leads)} leads")

    if output_file:
        export_leads(leads, output_file)


if __name__ == "__main__":
    main()