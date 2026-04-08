import json
import os
import time
from playwright.sync_api import sync_playwright
import pandas as pd
from datetime import datetime
import re
from openai import OpenAI
import base64
import json

# Chrome CDP configuration
CHROME_DEBUG_PORT = 9222
USER_DATA_DIR = r"C:\OCA PROXY\chrome-debug-profile"
CHROME_WS_ENDPOINT = f"http://localhost:{CHROME_DEBUG_PORT}"

# URL to navigate to
BASE_URL = "https://people.oracle.com/apex/f?p=8000:PERSON:101947826383688:profile:::PERSON:larry.ellison#profile_tab"

# OCA OpenAI Vision setup
client = OpenAI(
    api_key="dummy",  # Not needed for local OCA
    base_url="http://localhost:8669/v1"
)

VISION_MODEL = "oca/gpt-5.4"  # or "gpt-4-vision-preview" if available

def log(message):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{timestamp}] {message}")

class OracleScraper:
    def __init__(self):
        self.playwright = None
        self.browser = None
        self.page = None
        self.employees = []

    def connect_to_chrome(self):
        # Connect Playwright to existing Chrome instance via CDP.
        self.playwright = sync_playwright().start()
        try:
            import requests
            response = requests.get(f"{CHROME_WS_ENDPOINT}/json/version")
            ws_url = response.json()["webSocketDebuggerUrl"]
            log(f"Connecting to Chrome via {ws_url}")
            
            self.browser = self.playwright.chromium.connect_over_cdp(ws_url)
            self.page = self.browser.contexts[0].pages[0] if self.browser.contexts[0].pages else self.browser.contexts[0].new_page()
            log("Connected to existing Chrome session")
        except Exception as e:
            log(f"Failed to connect to Chrome: {e}")
            log("Ensure Chrome is running with: chrome.exe --remote-debugging-port=9222 --user-data-dir=\"C:\\OCA PROXY\\chrome-debug-profile\"")
            raise

    def navigate_and_setup(self):
        # Navigate to the profile (manual tab click and filters).
        log("Navigating to Oracle People profile")
        self.page.goto(BASE_URL)
        self.page.wait_for_load_state("networkidle", timeout=30000)
        time.sleep(5)
        log(f"Page loaded. Title: {self.page.title()[:100]} | URL: {self.page.url}")

        # Initial debug screenshot
        self.page.screenshot(path="debug_after_navigation.png")
        log("Initial screenshot: debug_after_navigation.png - Profile page loaded.")

        log("=" * 80)
        log("IMPORTANT: YOU MUST COMPLETE THESE STEPS MANUALLY IN THE BROWSER!")
        log("=" * 80)
        log("")
        log("1. CLICK the 'Org Summaries' tab at the top of the page")
        log("2. FIND and CLICK filters:")
        log("   - Country filter → Select 'India'")
        log("   - City filter → Select 'Hyderabad'")
        log("3. CLICK the 'Apply' or 'Go' button")
        log("4. WAIT for the filtered list to load (you should see many employee names)")
        log("5. VERIFY the page shows employee results (not the profile page)")
        log("6. RETURN here and TYPE 'yes' to start extraction")
        log("")
        log("=" * 80)

        # No further actions - wait for manual

    def apply_filters(self):
        # Scroll and select Country: India, then City: Hyderabad.
        log("Applying filters: Country - India, City - Hyderabad")

        # Scroll to filters section - improved
        filters_section = self.page.locator("[aria-label*='filter'], .filter, [class*='filter'], select").first
        if filters_section.count() > 0:
            filters_section.scroll_into_view_if_needed()
        else:
            self.page.evaluate("window.scrollTo(0, 800)")
        time.sleep(2)

        # Click on Country filter for India - expanded locator for checkbox or option
        log("Selecting Country: India")
        india_selector = (
            self.page.get_by_text("India").locator("input[type='checkbox']")
            or self.page.locator("select option:has-text('India')")
            or self.page.get_by_label(re.compile(r"India", re.I)).locator("input, option")
        ).first
        log(f"Found {india_selector.count()} India selectors")

        if india_selector.is_visible(timeout=5000):
            india_selector.scroll_into_view_if_needed()
            india_selector.click()
            time.sleep(1)
            log("India selected")
        else:
            log("India selector not found - screenshot for debug")
            self.page.screenshot(path="debug_india_filter.png")
            # Fallback click on text
            india_text = self.page.get_by_text("India").first
            if india_text.count() > 0:
                india_text.click()
                time.sleep(1)
                log("Fallback click on India text")

        # Click on City filter for Hyderabad - similar
        log("Selecting City: Hyderabad")
        hyderabad_selector = (
            self.page.get_by_text("Hyderabad").locator("input[type='checkbox']")
            or self.page.locator("select option:has-text('Hyderabad')")
            or self.page.get_by_label(re.compile(r"Hyderabad", re.I)).locator("input, option")
        ).first
        log(f"Found {hyderabad_selector.count()} Hyderabad selectors")

        if hyderabad_selector.is_visible(timeout=5000):
            hyderabad_selector.scroll_into_view_if_needed()
            hyderabad_selector.click()
            time.sleep(1)
            log("Hyderabad selected")
        else:
            log("Hyderabad selector not found - screenshot for debug")
            self.page.screenshot(path="debug_hyderabad_filter.png")
            # Fallback click on text
            hyderabad_text = self.page.get_by_text("Hyderabad").first
            if hyderabad_text.count() > 0:
                hyderabad_text.click()
                time.sleep(1)
                log("Fallback click on Hyderabad text")

        # Look for and click Apply or Go button - improved
        apply_btn = (
            self.page.get_by_role("button", name=re.compile(r"Apply|Go|Search|Filter", re.I))
            or self.page.locator("button[type='submit']")
        ).first
        log(f"Found {apply_btn.count()} apply buttons")

        if apply_btn.count() > 0 and apply_btn.is_enabled():
            apply_btn.click()
            self.page.wait_for_load_state("networkidle", timeout=10000)
            time.sleep(3)
            log("Filters applied")
            self.page.screenshot(path="debug_after_filters.png")
        else:
            log("No Apply button found - assuming auto-apply")
            time.sleep(2)

    def debug_page_structure(self):
        """Analyze and log the page structure for debugging extraction."""
        log("=== DEBUGGING PAGE STRUCTURE ===")
        
        debug_info = self.page.evaluate("""
        (function() {
            let info = {
                tables: document.querySelectorAll('table').length,
                rows_in_tables: document.querySelectorAll('table tbody tr').length,
                apex_reports: document.querySelectorAll('.t-Report-reportBody').length,
                rows_in_apex: document.querySelectorAll('.t-Report-reportBody tr').length,
                cards: document.querySelectorAll('[class*="card"]').length,
                mailto_links: document.querySelectorAll('a[href^="mailto:"]').length,
                divs_with_structure: document.querySelectorAll('div[class*="list"], div[class*="item"]').length
            };
            
            // Get first few rows to analyze structure
            let firstRows = [];
            let rows = document.querySelectorAll('table tbody tr, .t-Report-reportBody tr');
            for (let i = 0; i < Math.min(3, rows.length); i++) {
                let cells = rows[i].querySelectorAll('td');
                firstRows.push({
                    cellCount: cells.length,
                    cellContents: Array.from(cells).map(c => c.innerText.substring(0, 50))
                });
            }
            
            info.sampleRows = firstRows;
            
            // Get page title to check current context
            info.pageTitle = document.title;
            info.currentUrl = window.location.href;
            
            return info;
        })();
        """)
        
        log(f"Page Structure: {debug_info}")
        log(f"Page Title: {debug_info.get('pageTitle', 'N/A')}")
        log(f"Current URL: {debug_info.get('currentUrl', 'N/A')}")
        
        # If no data found, take screenshot for manual inspection
        if debug_info.get('rows_in_tables', 0) == 0 and debug_info.get('rows_in_apex', 0) == 0:
            log("")
            log("❌ ERROR: No employee data found on page!")
            log("")
            log("This means you are still on the profile page, not the filtered org summary.")
            log("")
            log("Please verify you completed ALL these steps:")
            log("  1. ✓ Clicked the 'Org Summaries' tab at the top")
            log("  2. ✓ Applied filters: Country = India, City = Hyderabad")
            log("  3. ✓ Clicked 'Apply' or 'Go' button")
            log("  4. ✓ Waited for results to load")
            log("  5. ✓ Can see a LIST of employee names (not a profile page)")
            log("")
            log("If the page looks wrong, click 'Org Summaries' tab and try again.")
            log("Then re-run this script.")
            log("")
            return False
        else:
            total_rows = debug_info.get('rows_in_tables', 0) + debug_info.get('rows_in_apex', 0)
            log(f"✓ Found {total_rows} rows of employee data!")
            return True
        data using OCA GPT Vision (upload screenshot for analysis)."""
        log("Extracting via OCA GPT Vision API (screenshot upload)")
        new_employees = 0
        
        try:
            # Take screenshot
            screenshot_path = "temp_vision_screenshot.png"
            self.page.screenshot(path=screenshot_path, full_page=True)
            log(f"Screenshot captured: {screenshot_path}")
            
            # Encode image to base64
            with open(screenshot_path, "rb") as image_file:
                base64_image = base64.b64encode(image_file.read()).decode('utf-8')
            
            # Vision prompt for employee extraction
            vision_prompt = """
            Analyze this screenshot of an employee directory page. Extract ALL visible employee records.
            
            For each employee, extract:
            - Name (full name)
            - Designation/Title (job role)
            - Email (oracle.com address)
            - Phone (any phone number, prefer +91 Indian numbers)
            
            Format as JSON array of objects:
            [
                {{"name": "John Doe", "designation": "Software Engineer", "email": "john.doe@oracle.com", "phone": "+91 12345 67890"}},
                ...
            ]
            
            Only include actual employees (ignore headers like "Board of Directors", "Work Phone", etc.).
            If no employees visible, return empty array [].
            """
            
            # Call OCA Vision API
            response = client.chat.completions.create(
                model=VISION_MODEL,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": vision_prompt},
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/png;base64,{base64_image}"
                                }
                            }
                        ]
                    }
                ],
                max_tokens=2000,
                temperature=0.1
            )
            
            # Parse response
            analysis = response.choices[0].message.content.strip()
            log(f"Vision API response: {analysis[:200]}...")
            
            # Extract JSON from response
            try:
                # Find JSON array in response
                json_start = analysis.find('[')
                json_end = analysis.rfind(']') + 1
                if json_start != -1 and json_end > json_start:
                    json_str = analysis[json_start:json_end]
                    employees_json = json.loads(json_str)
                else:
                    # Fallback: try to parse as list of dicts
                    employees_json = []
                    lines = analysis.split('\n')
                    for line in lines:
                        if line.strip().startswith('{'):
                            try:
                                emp = json.loads(line.strip('{}'))
                                employees_json.append(emp)
                            except:
                                pass
            except Exception as parse_err:
                log(f"JSON parse error: {parse_err}")
                employees_json = []
            
            log(f"Vision API extracted {len(employees_json)} employees")
            
            # Add to our list (deduplicate by email)
            for emp in employees_json:
                email = emp.get('email', 'N/A')
                if email != 'N/A' and not any(e.get('email', '') == email for e in self.employees):
                    self.employees.append(emp)
                    new_employees += 1
                    log(f"  + {emp.get('name', 'N/A')} | {email}")
            
            # Cleanup
            if os.path.exists(screenshot_path):
                os.remove(screenshot_path)
            
            log(f"Vision extraction complete: {new_employees} new, {len(self.employees)} total")
            return new_employees > 0
            
        except Exception as e:
            log(f"✗ Vision API error: {e}")
            import traceback
            traceback.print_exc()
            
            # Cleanup
            if os.path.exists("temp_vision_screenshot.png"):
                os.remove("temp_vision_screenshot.png"
            
            # Cleanup
            for temp_file in ["temp_extraction.png", "temp_enhanced.png"]:
                if os.path.exists(temp_file):
                    os.remove(temp_file)
            
            return False

    def click_next_and_validate(self):
        # Click Next and validate.
        log("Finding Next")
        next_button = (
            self.page.get_by_role("button", name=re.compile(r"Next|>", re.I))
            or self.page.locator(".t-Pagination-link, a:has-text('Next'), button[aria-label*='next']")
            or self.page.get_by_text(re.compile(r"Next|>|»", re.I)).locator("button, a")
        ).first
        log(f"Found {next_button.count()} Next")
        if next_button.count() == 0 or not next_button.is_enabled():
            log("No Next")
            return False
        current_url = self.page.url
        current_count = len(self.employees)
        log(f"Pre-click: URL={current_url}, Count={current_count}")
        next_button.scroll_into_view_if_needed()
        time.sleep(1)
        next_button.click()
        try:
            self.page.wait_for_load_state("networkidle", timeout=15000)
        except:
            pass
        time.sleep(4)
        new_url = self.page.url
        has_new = self.extract_employee_info()
        new_count = len(self.employees)
        log(f"Post-click: URL={new_url}, Count={new_count}")
        return new_url != current_url or new_count > current_count

    def scrape_all_pages(self):
        # Main loop.
        log("Starting scrape")
        page_count = 0
        max_pages = 50
        while page_count < max_pages:
            page_count += 1
            log(f"=== Page {page_count} ===")
            extracted_this_page = self.scroll_and_extract_page()
            log(f"Page {page_count}: +{extracted_this_page} (total: {len(self.employees)})")
            if not self.click_next_and_validate():
                break
            time.sleep(3)
        log(f"Complete. Pages: {page_count}, Employees: {len(self.employees)}")

    def scroll_and_extract_page(self):
        """Scroll and extract."""
        log("Scrolling page")
        max_scrolls = 15
        scroll_count = 0
        extracted_this_page = 0
        while scroll_count < max_scrolls:
            scroll_count += 1
            log(f"  Scroll {scroll_count}/{max_scrolls}")
            before = len(self.employees)
            has_new = self.extract_employee_info()
            after = len(self.employees)
            new_this_scroll = after - before
            extracted_this_page += new_this_scroll
            log(f"  Scroll {scroll_count}: +{new_this_scroll} (total: {after})")
            if not has_new:
                break
            self.page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            time.sleep(3)
            prev_h = self.page.evaluate("document.body.scrollHeight")
            time.sleep(2)
            curr_h = self.page.evaluate("document.body.scrollHeight")
            if curr_h == prev_h:
                break
        return extracted_this_page

    def save_to_csv(self, filename="oracle_employees_hyderabad.csv"):
        """Save extracted data to CSV."""
        if not self.employees:
            log("No data to save.")
            return
        df = pd.DataFrame(self.employees)
        df.to_csv(filename, index=False)
        log(f"✓ Saved {len(self.employees)} employees to {filename}")

    def run(self):
        # Main workflow - connect, navigate, wait for manual steps, then extract.
        try:
            log("=" * 80)
            log("ORACLE EMPLOYEE SCRAPER - Hyderabad Office")
            log("=" * 80)
            
            # Step 1: Connect
            self.connect_to_chrome()
            
            # Step 2: Navigate and show manual instructions
            self.navigate_and_setup()
            
            # Step 3: Wait for user to complete manual steps
            response = input().strip().lower()
            if response != "yes":
                log("Cancelled by user")
                return
            
            # Step 4: Wait for page to stabilize
            log("Waiting for page to load...")
            time.sleep(10)
            
            # Take debug screenshot
            self.page.screenshot(path="debug_after_yes.png")
            log("Debug screenshot: debug_after_yes.png")
            
            # Step 5: Check page structure
            self.debug_page_structure()
            
            # Step 6: Start extraction (scroll and pagination)
            self.scrape_all_pages()
            
            # Step 7: Save results
            self.save_to_csv()
            
            log("=" * 80)
            log("EXTRACTION COMPLETE!")
            log("=" * 80)
            
        except Exception as e:
            log(f"✗ Error: {e}")
            import traceback
            traceback.print_exc()
        finally:
            try:
                if self.browser:
                    self.browser.close()
                if self.playwright:
                    self.playwright.stop()
            except:
                pass

if __name__ == "__main__":
    scraper = OracleScraper()
    scraper.run()
