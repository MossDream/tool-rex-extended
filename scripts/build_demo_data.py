#!/usr/bin/env python3
"""Regenerate the original, explicitly educational fixture (not benchmark data).

Profiles and queries are authored examples. They were not extracted from official
Tool-REX records and must not be cited as the paper's evaluation data or results.
The fixture deliberately contains realistic paraphrases, overlapping capabilities,
and negative/limitation text so that field ablation can help or hurt a ranking.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# id, category, raw description, function, tags, when_to_use, limitation
ROWS = [
("flight_search", "出行", "Search air itineraries by origin, destination, and departure date.", "Compare airline tickets, available flights, layovers and departure times between airports.", "airfare airline travel airport itinerary", "Find a cheap plane journey or compare one-way and round-trip air travel options.", "Does not reserve, issue tickets, or search trains. Prices can change."),
("flight_status", "出行", "Retrieve status for a flight number and service date.", "Track aircraft arrival, departure, cancellation and airport delay information.", "flight delay cancellation arrival departure", "Check whether a plane is late before meeting someone at the airport.", "No ticket search or booking; live observations may lag."),
("hotel_search", "出行", "Search lodging inventory by city, dates, and occupancy.", "Find hotels, guesthouses and accommodation with nightly prices and amenities.", "hotel stay accommodation lodging room", "Compare places to sleep near a destination during a business trip or holiday.", "Does not make a room reservation or confirm availability."),
("rail_search", "出行", "Return train itineraries for station codes and travel date.", "Find railway departure schedules, fares and connections between train stations.", "train rail railway ticket station timetable", "Plan an intercity rail trip or compare train departure times.", "Cannot search flights, buses, or buy tickets."),
("route_drive", "出行", "Compute road routes and duration for ordered coordinates.", "Plan a driving route, road distance, estimated travel time and turn-by-turn directions.", "drive road navigation traffic directions route", "Determine how long a car journey will take between two places.", "Not suitable for walking or transit routes; road closures may be delayed."),
("route_transit", "出行", "Compute public transit journeys between two stops.", "Plan subway, bus and tram connections with walking transfers and departure schedules.", "bus subway metro public transit commute", "Get to work without a car or find a combination of local buses and trains.", "Does not book tickets; service disruptions may not be reflected."),
("geo_forward", "位置", "Convert a textual address into latitude and longitude.", "Geocode a street address or named place to map coordinates.", "geocode address latitude longitude coordinates map", "Locate a postal address on a map or prepare locations for a routing service.", "Ambiguous place names may require a country hint; not reverse geocoding."),
("geo_reverse", "位置", "Resolve a coordinate pair to a human-readable address.", "Reverse-geocode GPS latitude and longitude into the closest street, city and country.", "reverse geocode GPS street address coordinate", "Show where a recorded GPS point is located in readable form.", "Does not locate people; approximate points can map to an adjacent street."),
("place_nearby", "位置", "Search points of interest near a coordinate and radius.", "Discover nearby restaurants, cafes, pharmacies, museums and other local businesses.", "nearby restaurant cafe attraction point of interest", "Find somewhere to eat around the current map location.", "Ratings and opening hours may be stale; cannot make reservations."),
("timezone_lookup", "位置", "Return an IANA time-zone identifier for a coordinate.", "Identify a location's local timezone and daylight-saving offset.", "timezone local time UTC offset daylight saving", "Determine the local time zone before scheduling meetings across cities.", "Does not create calendar events or convert dates automatically."),
("distance_matrix", "位置", "Return pairwise road distances and durations for origin/destination arrays.", "Compare driving travel times from many starting points to multiple destinations.", "matrix multiple routes road distance duration", "Choose the closest warehouse or rank venues by travel time for many attendees.", "Road distances only; not geographic straight-line distances or live dispatch."),
("map_static", "位置", "Render a raster map with center, zoom, and markers.", "Generate a shareable static map image with location pins.", "map image marker visual location", "Put a map of several venues into a report or travel itinerary.", "No interactive navigation, geocoding, or location tracking."),
("weather_now", "天气", "Get current meteorological observations for a location.", "Read current temperature, humidity, wind speed and precipitation conditions.", "weather temperature rain wind humidity current", "Check whether it is raining outside or inspect today's observed temperature.", "Current observations only; does not predict conditions on future dates."),
("weather_daily", "天气", "Return daily forecast records for coordinates and a date range.", "Predict upcoming temperature, rain probability, wind and weather conditions.", "weather forecast rain tomorrow weekend temperature", "Decide whether to carry an umbrella tomorrow or plan an outdoor weekend.", "Forecast uncertainty grows with lead time; cannot guarantee safe conditions."),
("weather_history", "天气", "Fetch archived daily meteorological records.", "Retrieve historical temperature, rainfall and wind measurements for past dates.", "historical weather archive rainfall past climate", "Compare last month's rain with earlier periods or analyze past heat waves.", "Historical measurements are not a forecast; station coverage varies."),
("air_quality", "天气", "Retrieve AQI and pollutant concentrations for coordinates.", "Inspect air pollution, particulate matter, PM2.5, ozone and air quality index.", "air pollution AQI particulate PM2.5 smog", "Check air quality before an outdoor run or compare urban pollution readings.", "Not medical advice; sensor coverage may be incomplete."),
("sun_times", "天气", "Calculate solar rise and set times by date and coordinate.", "Find sunrise, sunset, dawn, dusk and daylight duration for a location.", "sunrise sunset daylight dawn dusk golden hour", "Plan landscape photography at sunset or estimate hours of daylight.", "Does not forecast clouds or guarantee visibility of the sun."),
("marine_tides", "天气", "Return tide predictions for a coastal station.", "Look up sea water levels and the times of high and low tides.", "tide ocean sea high low coast water", "Plan a coastal walk around the daily tide timetable.", "Not certified for navigation or emergency decisions; weather surges are excluded."),
("table_filter", "数据", "Filter tabular rows with column predicates.", "Keep only spreadsheet or CSV records that meet numeric, date or text conditions.", "table CSV spreadsheet rows filter select", "Select sales above a threshold or isolate records from a specified month.", "Does not aggregate rows, join tables or modify source files."),
("table_group", "数据", "Aggregate a table by key columns and reduction functions.", "Summarize grouped data using sums, means, counts, minima and maxima.", "group aggregate table sum average count category", "Compute total revenue by region or average spending per customer group.", "Requires clean numeric columns; cannot infer missing values."),
("table_join", "数据", "Join two tabular datasets on specified keys.", "Combine records from two CSV files or spreadsheets using a shared identifier.", "join merge table lookup key customer data", "Attach customer details to sales records using matching customer IDs.", "Duplicate keys can multiply rows; no fuzzy entity resolution."),
("table_profile", "数据", "Compute schema, null counts, and column-level descriptive statistics.", "Inspect dataset quality, missing values, types, distributions and summary statistics.", "data quality missing null schema statistics profile", "Audit a CSV before analysis and locate columns with missing observations.", "Does not repair missing entries or certify data accuracy."),
("chart_line", "数据", "Render a line chart from ordered x/y values.", "Plot time-series trends, changes over dates and comparisons of numeric trajectories.", "line chart trend time series visualize plot", "Show monthly revenue over time or visualize a temperature history.", "Requires structured numeric data; cannot extract values from images."),
("chart_bar", "数据", "Render categorical bar charts from labels and values.", "Visualize numeric comparisons across discrete groups with horizontal or vertical bars.", "bar chart compare category ranking visualization", "Compare total sales between regions after grouping the data.", "Not appropriate for continuous geospatial maps or raw text analysis."),
("pdf_extract", "文档", "Extract text and metadata from a PDF document.", "Read selectable text, page contents and document metadata from PDF files.", "PDF document extract text read pages", "Turn a searchable PDF into plain text for analysis or summarization.", "Scanned image-only pages require OCR; layout may not be preserved."),
("ocr_image", "文档", "Recognize text regions in raster images.", "Convert photographed, scanned or image-based writing into machine-readable text.", "OCR scan image recognize text receipt", "Read a scanned page or extract words from a receipt photograph.", "Handwriting, low resolution and complex tables reduce accuracy."),
("document_summary", "文档", "Condense an input text into a length-bounded summary.", "Summarize long documents, highlight key ideas and create concise reading notes.", "summary concise report key points document", "Produce a short overview after extracting text from a long report.", "Needs supplied text; does not read PDF binaries or verify factual claims."),
("text_translate", "文档", "Translate a text string to a requested language code.", "Convert written content between languages while preserving its meaning.", "translate language English Chinese multilingual", "Prepare an English version of Chinese notes or understand foreign text.", "Does not guarantee certified translations or preserve complex document layout."),
("document_compare", "文档", "Compute a structured textual diff between document versions.", "Highlight additions, deletions and edits between two versions of a report or policy.", "diff compare document version changes revision", "Review what changed before approving a revised document.", "Textual differences only; does not judge legal or factual correctness."),
("markdown_export", "文档", "Render Markdown input as HTML or PDF output.", "Convert formatted Markdown notes into a printable document or a web page.", "markdown export render HTML PDF publish", "Prepare a printable version of notes or distribute a formatted report.", "Cannot extract text from existing PDFs or upload files to a hosting service."),
("email_search", "协作", "Search mailbox messages with text and date filters.", "Find past emails by sender, subject, content, attachment or time window.", "email inbox search message sender attachment", "Locate an earlier conversation or retrieve a confirmation email.", "Read-only; does not send messages or download arbitrary attachments."),
("email_send", "协作", "Send a message to specified email recipients.", "Deliver an email with a subject, body and approved attachments to named addresses.", "send email message recipient mail", "Share a prepared update by email after reviewing its recipients and contents.", "Requires authorization; cannot search historical mail or schedule meetings."),
("calendar_freebusy", "协作", "Return occupied intervals for a calendar and time window.", "Inspect scheduling availability and identify free time between existing events.", "calendar availability free busy meeting schedule", "Find open meeting slots before creating an invitation.", "Read-only; free time does not imply a person's consent to meet."),
("calendar_create", "协作", "Create an event with title, times, and attendee identifiers.", "Add a calendar appointment and invite attendees for a scheduled meeting.", "calendar meeting invite appointment event", "Book a reviewed meeting time after checking availability.", "Requires authorization to send invitations; does not resolve time conflicts automatically."),
("task_create", "协作", "Create a task with text, assignee, and due date.", "Record a to-do item with an owner, deadline and completion status.", "task todo reminder deadline action item", "Track an agreed action item after a meeting.", "Does not send calendar invitations or execute the task itself."),
("contact_lookup", "协作", "Resolve a person or organization in an address book.", "Find saved email addresses, phone numbers and contact details by name.", "contact address book email person directory", "Verify a recipient's address before sending an update.", "Searches saved contacts only and does not infer identity from ambiguous names."),
("repo_search", "开发", "Search tracked source files for text patterns.", "Locate functions, symbols, configuration values and code references in a repository.", "code repository search function symbol implementation", "Find where an endpoint is implemented before changing it.", "Read-only text search; does not execute or modify code."),
("repo_diff", "开发", "Return changed files and patches between git references.", "Inspect source-code differences, modifications and affected lines across commits.", "git diff commit changes patch review", "Review what changed in a pull request or compare release branches.", "Does not run tests or merge branches."),
("test_run", "开发", "Execute a configured project test command.", "Run a test suite and collect pass, failure and error diagnostics.", "test suite unit integration failing check", "Validate a code change or reproduce a failing automated test.", "Executes project code; isolated environment and explicit command selection are required."),
("ci_status", "开发", "Read workflow run state for a repository revision.", "Check whether continuous integration jobs passed, failed, or remain queued.", "CI build workflow check status pipeline", "Inspect automated build progress for a pull request.", "Read-only; does not rerun workflows, deploy, or fix failing code."),
("issue_search", "开发", "Search project issues by title, label and state.", "Find bug reports, feature requests and tracked engineering work.", "issue bug feature ticket project search", "Check whether a reported bug is already tracked.", "Does not create issues, search source code or change project priorities."),
("package_audit", "开发", "Inspect a dependency lockfile for known vulnerability matches.", "Identify published security advisories affecting installed software dependencies.", "dependency package vulnerability security audit", "Check whether a project's packages have known disclosed security issues.", "Not a full security assessment; no finding does not prove a package is safe."),
("currency_convert", "实用", "Convert an amount using a quoted exchange rate.", "Translate monetary values between currencies using reference foreign-exchange rates.", "currency convert exchange rate USD EUR money", "Estimate the cost of a foreign-priced item in a familiar currency.", "Indicative rates only; does not transfer money or include all bank fees."),
("unit_convert", "实用", "Convert values between compatible measurement units.", "Change length, mass, temperature, area and volume measurements to another unit.", "unit convert metric imperial Celsius Fahrenheit", "Convert a weather reading from Fahrenheit to Celsius or miles to kilometers.", "Incompatible dimensions cannot be converted; not a currency-rate service."),
("calculator", "实用", "Evaluate arithmetic expressions using numeric operands.", "Calculate sums, products, ratios, percentages and other basic mathematical expressions.", "calculate arithmetic percentage math number", "Work out a percentage change or check a numerical total.", "Does not retrieve live values, financial advice, or solve arbitrary symbolic equations."),
("web_search", "实用", "Search indexed public web pages with a text query.", "Find online sources, articles, documentation and publicly available information.", "web search internet source research", "Discover relevant public pages for a research question.", "Results may be outdated or unreliable; private account data is excluded."),
("web_extract", "实用", "Extract main readable content from a supplied web URL.", "Read an article or documentation page and remove navigational clutter.", "URL page article extract web read content", "Collect the text of a known page before summarizing it.", "Does not bypass paywalls, login barriers or site access restrictions."),
("url_check", "实用", "Fetch HTTP status and redirect metadata for URLs.", "Check whether web links respond successfully or are broken and inspect redirects.", "link URL HTTP status broken redirect uptime", "Audit a list of documentation links for missing pages.", "A successful response does not establish a site's trustworthiness or content accuracy."),
]

QUERY_ROWS = [
("q01", "Find affordable airline tickets to Tokyo and a place to sleep for the weekend.", ["flight_search", "hotel_search"]),
("q02", "Is the plane arriving late? I also need driving directions to the airport.", ["flight_status", "route_drive"]),
("q03", "Compare train departure schedules between two cities.", ["rail_search"]),
("q04", "Find a bus or subway commute and check whether it will rain tomorrow.", ["route_transit", "weather_daily"]),
("q05", "Put these street addresses on a map with location pins.", ["geo_forward", "map_static"]),
("q06", "Turn GPS coordinates into a readable street address and find nearby cafes.", ["geo_reverse", "place_nearby"]),
("q07", "Identify the local time zone of our overseas office before checking meeting availability.", ["timezone_lookup", "calendar_freebusy"]),
("q08", "Rank warehouses by driving travel time from multiple stores.", ["distance_matrix"]),
("q09", "Show current temperature and air pollution before my outdoor run.", ["weather_now", "air_quality"]),
("q10", "Plot last month's rainfall measurements as a time series.", ["weather_history", "chart_line"]),
("q11", "Find sunset and high tide times for a coastal photography trip.", ["sun_times", "marine_tides"]),
("q12", "Filter sales above 100, sum revenue by region, and compare regions in a bar chart.", ["table_filter", "table_group", "chart_bar"]),
("q13", "Merge customer details into sales using customer IDs and inspect missing values.", ["table_join", "table_profile"]),
("q14", "Extract selectable text from a PDF and summarize its key points.", ["pdf_extract", "document_summary"]),
("q15", "Read a photographed receipt and translate the recognized text into English.", ["ocr_image", "text_translate"]),
("q16", "Compare two report versions and produce a printable PDF from Markdown notes.", ["document_compare", "markdown_export"]),
("q17", "Find the earlier confirmation email and look up the sender in saved contacts.", ["email_search", "contact_lookup"]),
("q18", "Find free meeting slots, create an appointment, and record a follow-up action item.", ["calendar_freebusy", "calendar_create", "task_create"]),
("q19", "Send a prepared update to an approved email recipient.", ["email_send"]),
("q20", "Find an endpoint implementation, inspect its git changes, and run the test suite.", ["repo_search", "repo_diff", "test_run"]),
("q21", "Check the CI workflow status and search for an existing bug report.", ["ci_status", "issue_search"]),
("q22", "Audit dependencies for known security vulnerabilities and read the linked advisory page.", ["package_audit", "web_extract"]),
("q23", "Convert a price from USD to EUR and calculate the percentage increase.", ["currency_convert", "calculator"]),
("q24", "Search for public documentation, check its links for errors, and convert Fahrenheit to Celsius.", ["web_search", "url_check", "unit_convert"]),
]


def main():
    tools = [{"id": row[0], "name": row[0], "category": row[1], "description": row[2], "raw_text": row[0] + "\n" + row[2], "profile": {"function": row[3], "tags": row[4].split(), "when_to_use": row[5], "limitation": row[6]}} for row in ROWS]
    queries = [{"id": qid, "text": text, "labels": [{"id": tool_id, "relevance": 1} for tool_id in relevant]} for qid, text, relevant in QUERY_ROWS]
    manifest = {
        "id": "toolrex-educational-v1", "label": "原创教学样例 · 48 工具 / 24 问题", "kind": "educational",
        "description": "用于演示检索、画像字段消融与指标计算的原创小型样例。不是官方 benchmark，也不是论文实验结果。",
        "source": "Original educational fixture authored for this extension; no official dataset rows redistributed.",
        "provenance": "Concepts and field names follow Tool-REX. All tools, descriptions, profiles and questions in this fixture are independently authored teaching examples. Profiles and judgments are intentionally related educational material, not held-out scientific evaluation.",
        "license": "Apache-2.0", "language": "en", "version": "1.0.0",
        "official_repository": "https://github.com/EIT-NLP/Tool-REX",
        "limitations": ["Small, designed corpus; not representative of the 44,453-tool official candidate pool.", "Hand-authored profile expansions and questions are not an independent test of LLM-generated profiles.", "BM25 lexical baseline; no neural encoder, LLM generation, task execution, or automatic translation."],
        "fields": [
            {"key": "function", "label": "功能描述", "description": "更直观地解释工具能力与输入输出"},
            {"key": "tags", "label": "关键词标签", "description": "补充与功能相关的主题和同义词"},
            {"key": "when_to_use", "label": "使用场景", "description": "描述用户在什么任务中可以选择该工具"},
            {"key": "limitation", "label": "限制说明", "description": "标记能力边界；否定语境也可能引入检索噪声"},
        ],
        "default_fields": ["function", "tags", "when_to_use", "limitation"],
    }
    for name, content in (("tools.json", tools), ("queries.json", queries), ("manifest.json", manifest)):
        (ROOT / "data" / name).write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(tools)} original tools and {len(queries)} original queries")


if __name__ == "__main__":
    main()
