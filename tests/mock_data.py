import time
from datetime import datetime, timezone
from fetch import RawItem

def fake_items():
    now = datetime.now(timezone.utc)
    return [
        RawItem(title="Tata Consultancy Services appoints Priya Nair as Chief Human Resources Officer",
                link="https://economictimes.indiatimes.com/tcs-chro-1", published=now, snippet="Priya Nair joins from Infosys as the new CHRO of Tata Consultancy Services.",
                source_id="Q004", source_name="The Economic Times", authority="B", trigger_hint="LEADERSHIP_HR"),
        RawItem(title="Priya Nair named Chief Human Resources Officer at Tata Consultancy Services",
                link="https://mint.example.com/tcs-chro-2", published=now, snippet="TCS names Priya Nair as CHRO, joining from Infosys.",
                source_id="F006", source_name="Mint - Companies", authority="B", trigger_hint=""),
        RawItem(title="Zenlytics raises $18M in Series B funding led by Sequoia",
                link="https://inc42.com/zenlytics-series-b", published=now, snippet="Bengaluru-based Zenlytics has raised a $18M Series B round.",
                source_id="Q002", source_name="Inc42", authority="B", trigger_hint="FUNDING"),
        RawItem(title="Example Competitor Pvt Ltd appoints new Chief Financial Officer",
                link="https://ecoreport.example.com/example-cfo", published=now, snippet="Example Competitor names a new CFO.",
                source_id="Q005", source_name="Business Standard", authority="B", trigger_hint="LEADERSHIP_FIN"),
        RawItem(title="Sensex closes flat as investors await Fed decision",
                link="https://moneycontrol.example.com/sensex-flat", published=now, snippet="Markets were range-bound in a quiet session.",
                source_id="F007", source_name="Moneycontrol - Business", authority="B", trigger_hint=""),
        RawItem(title="RIL unit to file DRHP for planned IPO next quarter",
                link="https://businessstandard.example.com/ril-drhp", published=now, snippet="Reliance Industries subsidiary plans to file its red herring prospectus.",
                source_id="Q001", source_name="Business Standard", authority="B", trigger_hint="IPO_DRHP"),
    ]

def fake_fetch_all(targets):
    feed_status = {t.id: {"status": "OK", "code": 200, "count": 1} for t in targets if t.kind == "feed"}
    return fake_items(), feed_status
