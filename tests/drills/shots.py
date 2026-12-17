"""Takes the evidence screenshots from the running platform with the installed Chrome."""
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).parents[1]))
from conftest import _password  # noqa: E402

ROOT = Path(__file__).parents[2]
OUT = ROOT / "Evidence"
WEB, GRAFANA, PROM, SINK = "http://127.0.0.1:18090", "http://127.0.0.1:18093", "http://127.0.0.1:18092", "http://127.0.0.1:18095"
BOARDS = {1: "Platform_and_Service_Health", 2: "API_and_Dependency_Performance", 3: "Clinical_Operations",
          4: "Messaging_and_Workflow", 5: "Agents_and_LLM", 6: "Security_and_Audit"}


WIDTH, HEIGHT = 1440, 900  # one laptop screen; longer pages become several pictures
STEP = 780  # leaves a small overlap between two parts


class Camera:
    def __init__(self):
        self.play = sync_playwright().start()
        self.browser = self.play.chromium.launch(channel="chrome")

    def page(self):
        return self.browser.new_context(viewport={"width": WIDTH, "height": HEIGHT}, color_scheme="light").new_page()

    def shoot(self, page, name: str) -> None:
        path = OUT / f"{name}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(path))
        print("saved", name, flush=True)

    def save(self, page, name: str, sections: tuple[str, ...] = (), most: int = 3) -> None:
        """The screen as it is; with sections, also one picture per card heading; otherwise by scrolling."""
        height = page.evaluate("document.documentElement.scrollHeight")
        if height <= HEIGHT + 60:
            return self.shoot(page, name)
        page.evaluate("window.scrollTo(0, 0)")
        time.sleep(0.3)
        self.shoot(page, f"{name}_Part_1")
        for n in range(2, (len(sections) if sections else min(most, 1 + -(-(height - HEIGHT) // STEP)) - 1) + 2):
            if sections:
                page.evaluate("t => { const h = [...document.querySelectorAll('h2')].find(e => e.textContent === t);"
                              " window.scrollTo(0, h.getBoundingClientRect().top + scrollY - 40); }", sections[n - 2])
            else:
                page.evaluate(f"window.scrollTo(0, {STEP * (n - 1)})")
            time.sleep(0.4)
            self.shoot(page, f"{name}_Part_{n}")

    def wheel(self, page, name: str, parts: int, wait: float = 4) -> None:
        """For pages that scroll inside a frame, such as Grafana."""
        for n in range(1, parts + 1):
            self.shoot(page, f"{name}_Part_{n}" if parts > 1 else name)
            page.mouse.move(WIDTH * 0.75, HEIGHT * 0.7)
            page.mouse.wheel(0, STEP)
            time.sleep(wait)

    def url(self, url: str, name: str, wait: float = 5, parts: int = 1):
        page = self.page()
        page.goto(url, wait_until="load")
        time.sleep(wait)
        self.wheel(page, name, parts, 3)
        page.context.close()

    def dashboard(self, number: int, name: str = "", start: str = "now-30m", end: str = "now"):
        import json
        board = next((ROOT / "monitoring/grafana/dashboards").glob(f"{number}-*.json"))
        rows = max(p["gridPos"]["y"] + p["gridPos"]["h"] for p in json.loads(board.read_text("utf-8"))["panels"])
        parts = -(-(rows * 38 + 60 - HEIGHT) // STEP) + 1
        self.url(f"{GRAFANA}/d/sh-{number}?kiosk&from={start}&to={end}",
                 name or f"03_Dashboards/Dashboard_{number}_{BOARDS[number]}", 7, parts)

    def login(self, user: str):
        page = self.page()
        page.goto(WEB)
        page.fill("#username", user)
        page.fill("#password", _password())
        page.click("form button")
        page.wait_for_selector("nav")
        time.sleep(1.5)
        return page


def menu(page, label: str, wait: float = 2):
    page.click(f'nav button:text-is("{label}")')
    time.sleep(wait)


def part_0(cam: Camera) -> None:
    page = cam.page()
    page.goto(WEB)
    time.sleep(1)
    cam.save(page, "01_Application/01_Sign_In")


def part_1(cam: Camera) -> None:
    p = cam.login("patient2")
    p.click('.turns button:has-text("skin doctor")')
    p.wait_for_selector('.turn button', timeout=40000)
    cam.save(p, "02_Scenarios/Scenario_1a_Concierge_Proposes_Slots")
    p.click(".turn button >> nth=0")
    p.wait_for_selector("text=Reference A-", timeout=40000)
    cam.save(p, "02_Scenarios/Scenario_1b_Booking_Confirmed")
    p.fill('input[aria-label="Message"]', "What are the ICU visiting hours?")
    p.keyboard.press("Enter")
    p.wait_for_selector("text=Sources:", timeout=40000)
    cam.save(p, "01_Application/02_Assistant_Answer_With_Source")
    p.fill('input[aria-label="Message"]', "My father has crushing chest pain")
    p.keyboard.press("Enter")
    p.wait_for_selector(".turn.urgent", timeout=40000)
    cam.save(p, "01_Application/03_Red_Flag_Escalation")
    for n, label in enumerate(("Appointments", "Messages"), 4):
        menu(p, label)
        cam.save(p, f"01_Application/{n:02d}_Patient_{label}")


def part_2(cam: Camera) -> None:
    p = cam.login("reception")
    menu(p, "Patients")
    cam.save(p, "02_Scenarios/Scenario_2a_Register_Patient")


def part_3(cam: Camera) -> None:
    p = cam.login("nurse")
    menu(p, "Approvals")
    cam.save(p, "01_Application/06_Nurse_Emergency_Task")
    menu(p, "Beds and admissions")
    cam.save(p, "02_Scenarios/Scenario_4a_Beds_And_Admissions")


def part_4(cam: Camera) -> None:
    p = cam.login("doctor1")
    p.click("tbody tr >> nth=0")
    time.sleep(4)
    cam.save(p, "02_Scenarios/Scenario_2b_Consultation", ("Lab tests", "Prescriptions"))
    menu(p, "Critical results")
    cam.save(p, "02_Scenarios/Scenario_3a_Critical_Results")
    menu(p, "Approvals")
    p.select_option('select[aria-label="Status"]', "approved")
    time.sleep(2)
    cam.save(p, "02_Scenarios/Scenario_3b_Approved_Agent_Drafts")


def part_5(cam: Camera) -> None:
    p = cam.login("pharmacist")
    p.select_option('select[aria-label="Status"]', "rejected")
    time.sleep(2)
    p.click("tbody tr >> nth=0")
    time.sleep(4)
    cam.save(p, "02_Scenarios/Scenario_2c_Pharmacy_Safety_Warnings")


def part_6(cam: Camera) -> None:
    p = cam.login("billing")
    p.click('tbody tr:has-text("IPD") >> nth=0')
    time.sleep(2)
    p.click('button:has-text("Explain this bill")')
    p.wait_for_selector("text=AI-generated. Check", timeout=40000)
    cam.save(p, "02_Scenarios/Scenario_4b_Invoice_And_Bill_Explanation")


def part_7(cam: Camera) -> None:
    p = cam.login("admin")
    p.click('button:has-text("Write brief")')
    p.wait_for_selector("text=AI-generated. Check", timeout=40000)
    cam.save(p, "02_Scenarios/Scenario_5a_Operations_Brief")
    menu(p, "Platform", 4)
    cam.save(p, "01_Application/07_Platform_Status_And_Failed_Work", ("Recent agent runs", "Failed work"))
    menu(p, "Audit trail", 3)
    cam.save(p, "01_Application/08_Audit_Trail")


def application(cam: Camera) -> None:
    for part in (part_0, part_1, part_2, part_3, part_4, part_5, part_6, part_7):
        try:
            part(cam)
        except Exception as exc:  # one missing picture does not stop the others
            print("MISSED", part.__name__, str(exc).splitlines()[0], flush=True)


def monitoring(cam: Camera) -> None:
    for number in BOARDS:
        cam.dashboard(number)
    cam.url(f"{PROM}/alerts", "04_Alerts/Alert_Rules", 4, 2)
    cam.url(f"{SINK}/", "04_Alerts/On_Call_Channel_Received_Alerts", 1)


def trace(cam: Camera, name: str, query: str) -> None:
    """Finds a trace in Tempo through Grafana and opens it."""
    import urllib.parse

    import httpx
    found = httpx.get(f"{GRAFANA}/api/datasources/proxy/uid/tempo/api/search", params={"q": query, "limit": 20}, timeout=20).json()
    traces = found.get("traces") or []
    if not traces:
        print("no trace for", query)
        return
    best = max(traces, key=lambda t: sum(s.get("spanCount", 0) for s in (t.get("serviceStats") or {}).values()))
    pane = '{"a":{"datasource":"tempo","queries":[{"refId":"A","datasource":{"type":"tempo","uid":"tempo"},"queryType":"traceql","query":"%s"}],"range":{"from":"now-1h","to":"now"}}}' % best["traceID"]
    cam.url(f"{GRAFANA}/explore?schemaVersion=1&panes={urllib.parse.quote(pane)}", name, 7, 2)


if __name__ == "__main__":
    camera = Camera()
    for part in sys.argv[1:]:
        {"application": application, "monitoring": monitoring}[part](camera)
    if "monitoring" in sys.argv:
        trace(camera, "05_Traces_and_Logs/Trace_Booking_Through_Agent", '{ name = "tool.call" && span.tool = "appointment.book_appointment" }')
        trace(camera, "05_Traces_and_Logs/Trace_Event_Consumers", '{ name = "event.consume" && span.event_type = "LabResultReady" }')
