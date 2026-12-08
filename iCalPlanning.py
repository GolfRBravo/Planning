import streamlit as st
import pandas as pd
from datetime import datetime, timedelta
from pytz import timezone
from ics import Calendar, Event
import re

# --- CONFIGURATIE & SECRETS ---
LOCAL_TIMEZONE = timezone("Europe/Brussels")

APP_LOGIN = st.secrets["APP_LOGIN"]
APP_PASSWORD = st.secrets["APP_PASSWORD"]
legend = dict(st.secrets["legende_data"])

def check_password():
    if "password_correct" not in st.session_state:
        st.session_state["password_correct"] = False
    if st.session_state["password_correct"]:
        return True

    st.title("🔒 PZ Deinze-Zulte-Lievegem")
    st.write("Log in om de rooster-extractor te gebruiken.")

    col1, col2 = st.columns(2)
    with col1:
        u_login = st.text_input("Gebruikersnaam")
    with col2:
        u_pass = st.text_input("Wachtwoord", type="password")

    if st.button("Inloggen"):
        if u_login == APP_LOGIN and u_pass == APP_PASSWORD:
            st.session_state["password_correct"] = True
            st.rerun()
        else:
            st.error("Onjuiste gegevens")
    return False

if not check_password():
    st.stop()

# --- HULPFUNCTIES ---
def convert_to_local_time(event_time):
    naive_time = LOCAL_TIMEZONE.localize(event_time, is_dst=None)
    return naive_time.astimezone(LOCAL_TIMEZONE)

all_months = {
    "januari": 1, "februari": 2, "maart": 3, "april": 4, "mei": 5, "juni": 6,
    "juli": 7, "augustus": 8, "september": 9, "oktober": 10, "november": 11, "december": 12
}

def determine_transparency(code):
    transparent_codes = {"V", "VW", "R", "r", "VF", "VB", "OV", "SV", "UV", "VGR", "X"}
    return "TRANSPARENT" if code in transparent_codes else "OPAQUE"

def process_event(event_date, code, legend_dict):
    clean_code = str(code).strip()
    event_description = legend_dict.get(clean_code, clean_code)
    summary = event_description.split(",")[0].strip() if "," in event_description else event_description
    location = event_description.split(",")[-1].strip() if "," in event_description else ""

    if "," in event_description:
        parts = [p.strip() for p in event_description.split(",")]
        times = next((p for p in parts if "-" in p and ":" in p), None)
        if times:
            try:
                start_time, end_time = times.split("-")
                start_datetime = datetime.combine(event_date, datetime.strptime(start_time.strip(), "%H:%M").time())
                end_datetime = datetime.combine(event_date, datetime.strptime(end_time.strip(), "%H:%M").time())
                if end_datetime <= start_datetime:
                    end_datetime += timedelta(days=1)
            except ValueError:
                start_datetime = event_date
                end_datetime = event_date + timedelta(days=1)
        else:
            start_datetime = event_date
            end_datetime = event_date + timedelta(days=1)
    else:
        start_datetime = event_date
        end_datetime = event_date + timedelta(days=1)

    return {
        "dtstart": start_datetime,
        "dtend": end_datetime,
        "summary": summary,
        "location": location,
        "description": event_description,
        "transparency": determine_transparency(clean_code),
    }

def extract_year(df, filename="", month_number=1):
    """
    Zoekt het jaartal in C9 (nieuw sjabloon, index 8,2) of C7 (oud sjabloon, index 6,2).
    Valt daarna terug op het jaartal in de bestandsnaam of het huidige/volgende jaar.
    """
    for r_idx in (8, 6):
        try:
            val = df.iloc[r_idx, 2]
            if pd.notna(val):
                if isinstance(val, (datetime, pd.Timestamp)):
                    return int(val.year)
                match = re.search(r"\b(20\d{2})\b", str(val))
                if match:
                    return int(match.group(1))
        except Exception:
            pass

    file_match = re.search(r"\b(20\d{2})\b", filename)
    if file_match:
        return int(file_match.group(1))

    now = datetime.now()
    return now.year + 1 if month_number < now.month else now.year

def find_date_row_and_col(df):
    """
    Zoekt automatisch de rij en startkolom waar de dagen (1, 2, 3...) staan.
    Standaard vanaf 2027: rij 10 (index 9), kolom D (index 3).
    """
    for r_idx in range(min(25, len(df))):
        row = df.iloc[r_idx]
        for c_idx in range(min(10, len(row) - 2)):
            v1, v2, v3 = row.iloc[c_idx], row.iloc[c_idx + 1], row.iloc[c_idx + 2]
            if (
                isinstance(v1, (int, float)) and not pd.isna(v1) and int(v1) == 1
                and isinstance(v2, (int, float)) and not pd.isna(v2) and int(v2) == 2
                and isinstance(v3, (int, float)) and not pd.isna(v3) and int(v3) == 3
            ):
                return r_idx, c_idx
    return 9, 3

def extract_month_events(df, month_name, row_1based, filename):
    month_num = all_months[month_name]
    year = extract_year(df, filename, month_num)
    date_row_idx, start_col_idx = find_date_row_and_col(df)
    user_row_idx = row_1based - 1

    if user_row_idx < 0 or user_row_idx >= len(df):
        return []

    dates = df.iloc[date_row_idx, start_col_idx:]
    events = df.iloc[user_row_idx, start_col_idx:]
    month_events = []

    for day, code in zip(dates, events):
        if pd.notna(day) and pd.notna(code):
            if isinstance(day, (datetime, pd.Timestamp)):
                day = day.day
            if isinstance(day, (int, float)) and 1 <= int(day) <= 31:
                event_date = datetime(year, month_num, int(day))
                ev_data = process_event(event_date, str(code), legend)
                ev_data["dtstart"] = convert_to_local_time(ev_data["dtstart"])
                ev_data["dtend"] = convert_to_local_time(ev_data["dtend"])
                month_events.append(ev_data)

    return month_events

# --- STREAMLIT INTERFACE ---
st.set_page_config(page_title="Planning Extractor", page_icon="📅")
st.title("📅 Planning naar ICS Extractor")
st.markdown(f"Welkom, **{APP_LOGIN}**. Upload je Excel-planning en download direct een kalenderbestand.")

month_options = ["(geen)"] + list(all_months.keys())

with st.sidebar:
    st.header("Instellingen")
    user_name = st.text_input("Naam voor bestand", "BOUCHE G")

    st.subheader("Maand 1")
    month_1 = st.selectbox("Kies maand 1", month_options, index=1, key="m1")
    row_1 = st.number_input("Rij-index maand 1", min_value=1, value=64, key="r1")

    st.subheader("Maand 2 (optioneel)")
    month_2 = st.selectbox("Kies maand 2", month_options, index=2, key="m2")
    row_2 = st.number_input("Rij-index maand 2", min_value=1, value=64, key="r2")

uploaded_file = st.file_uploader("Kies een Excel bestand", type=["xlsx", "xls"])

if uploaded_file and st.button("Genereer Kalender"):
    try:
        excel_file = pd.ExcelFile(uploaded_file)
        sheet_map = {sheet.strip().lower(): sheet for sheet in excel_file.sheet_names}

        tasks = []
        if month_1 != "(geen)":
            tasks.append((month_1, int(row_1)))
        if month_2 != "(geen)":
            tasks.append((month_2, int(row_2)))

        all_output_events = []
        processed_labels = []

        for m_name, r_idx in tasks:
            if m_name in all_months and m_name in sheet_map:
                df = pd.read_excel(uploaded_file, sheet_name=sheet_map[m_name], header=None)
                ev_list = extract_month_events(df, m_name, r_idx, uploaded_file.name)
                all_output_events.extend(ev_list)
                processed_labels.append(f"{m_name} (rij {r_idx})")

        if all_output_events:
            cal = Calendar()
            for ev in all_output_events:
                e = Event(
                    name=ev["summary"],
                    begin=ev["dtstart"],
                    end=ev["dtend"],
                    location=ev["location"],
                    description=ev["description"],
                )
                cal.events.add(e)

            ics_data = str(cal)
            st.success(f"Klaar! {len(all_output_events)} diensten verwerkt voor: {', '.join(processed_labels)}.")
            st.download_button(
                label="📥 Download .ics bestand",
                data=ics_data,
                file_name=f"{user_name}_planning.ics",
                mime="text/calendar",
            )
        else:
            st.warning("Geen data gevonden voor de geselecteerde maanden/rijen.")

    except Exception as e:
        st.error(f"Fout tijdens verwerking: {e}")
