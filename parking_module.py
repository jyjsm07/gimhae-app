import streamlit as st
import requests
import os
import re
import html
import textwrap
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env", override=True)

CONGESTION_URL = "https://apis.data.go.kr/B551178/parking-congestion/info"
REALTIME_URL = "https://apis.data.go.kr/B551178/parking-realtime-status/info"


def get_service_key():
    key = os.getenv("SERVICE_KEY")
    if not key:
        try:
            key = st.secrets["SERVICE_KEY"]
        except Exception:
            key = None
    return key


def request_api(url, service_key):
    params = {
        "serviceKey": service_key,
        "pageNo": 1,
        "numOfRows": 100,
        "schAirportCode": "PUS",
        "type": "json"
    }
    response = requests.get(url, params=params, timeout=15)
    response.raise_for_status()
    return response.json()


def extract_items(data):
    if isinstance(data, dict):
        if "parkingAirportCodeName" in data:
            return [data]
        for key in ["item", "items"]:
            if key in data:
                value = data[key]
                if isinstance(value, list):
                    return value
                if isinstance(value, dict):
                    result = extract_items(value)
                    if result:
                        return result
        for value in data.values():
            result = extract_items(value)
            if result:
                return result
    elif isinstance(data, list):
        for value in data:
            if isinstance(value, dict):
                if "parkingAirportCodeName" in value:
                    return data
                result = extract_items(value)
                if result:
                    return result
    return []


def to_number(value):
    if value is None:
        return None
    try:
        return float(str(value).replace(",", ""))
    except (ValueError, TypeError):
        return None


def to_percent(value):
    if value is None:
        return None
    match = re.search(r"\d+(?:\.\d+)?", str(value).replace(",", ""))
    return float(match.group()) if match else None


def get_color(percent):
    if percent >= 90:
        return "#DC5555", "매우 혼잡"
    elif percent >= 75:
        return "#E58B36", "혼잡"
    elif percent >= 50:
        return "#D4A72C", "보통"
    else:
        return "#299D70", "여유"


@st.cache_data(ttl=60)
def get_all_parking_data(service_key):
    congestion_data = request_api(CONGESTION_URL, service_key)
    realtime_data = request_api(REALTIME_URL, service_key)
    return extract_items(congestion_data), extract_items(realtime_data)


def fetch_gimhae_parking():
    service_key = get_service_key()
    if not service_key:
        return [], {}, "API 키 미설정"
    try:
        congestion_records, realtime_records = get_all_parking_data(service_key)
        realtime_records = [x for x in realtime_records if x.get("aprKor") == "김해국제공항"]
        congestion_records = [x for x in congestion_records if x.get("airportKor") == "김해국제공항"]
        congestion_map = {
            str(item.get("parkingAirportCodeName", "")).strip(): item
            for item in congestion_records
            if str(item.get("parkingAirportCodeName", "")).strip()
        }
        return realtime_records, congestion_map, None
    except Exception as e:
        return [], {}, str(e)


def get_parking_extra_minutes(use_car: bool, target_date, today_date):
    """자차 이용 여부에 따른 주차 추가 소요 시간 계산"""
    if not use_car:
        return 0, "🚇 대중교통 이용", "대중교통/택시 이용으로 주차 대기 시간 없음"

    # 오늘 출발인 경우 실시간 주차 API 점유율 반영, 미래 예약일인 경우 주말/평일 패턴 반영
    if target_date == today_date:
        realtime_records, congestion_map, err = fetch_gimhae_parking()
        if not err and realtime_records:
            percents = []
            for rec in realtime_records:
                name = str(rec.get("parkingAirportCodeName", "")).strip()
                cong = congestion_map.get(name)
                p = to_percent(cong.get("parkingCongestionDegree")) if cong else None
                if p is None:
                    tot = to_number(rec.get("parkingFullSpace"))
                    pkd = to_number(rec.get("parkingIstay"))
                    if tot and pkd is not None:
                        p = pkd / tot * 100
                if p is not None:
                    percents.append(p)
            if percents:
                avg_p = sum(percents) / len(percents)
                if avg_p >= 90:
                    return 25, "🔴 주차 만차 임박", f"실시간 평균 주차 점유율 {avg_p:.1f}% (외곽/임시주차장 이동 필요)"
                elif avg_p >= 75:
                    return 15, "🟠 주차 혼잡", f"실시간 평균 주차 점유율 {avg_p:.1f}% (주차 공간 탐색 지연 예상)"
                elif avg_p >= 50:
                    return 10, "🟡 주차 보통", f"실시간 평균 주차 점유율 {avg_p:.1f}% (무난한 주차 가능)"
                else:
                    return 5, "🟢 주차 여유", f"실시간 평균 주차 점유율 {avg_p:.1f}% (빠른 주차 가능)"

    # 미래 날짜 조회 시 주말(금~일) 여부 기반 예측
    if target_date.weekday() >= 4:
        return 15, "🟠 주말 주차 혼잡 예상", "주말/연휴 기간 자차 이용 시 주차 대기 및 도보 이동 고려"
    return 10, "🟡 평일 주차 보통 예상", "평일 자차 이용 기준 주차 및 터미널 도보 이동 시간 반영"


def show_card(realtime, congestion):
    name = html.escape(str(realtime.get("parkingAirportCodeName", "주차장")))
    total = to_number(realtime.get("parkingFullSpace"))
    parked = to_number(realtime.get("parkingIstay"))

    remaining = max(0, int(total - parked)) if (total is not None and parked is not None) else None
    percent = to_percent(congestion.get("parkingCongestionDegree")) if congestion else None

    if percent is None and total and parked is not None:
        percent = parked / total * 100
        congestion_label = "주차 점유율"
    else:
        congestion_label = "혼잡도"

    if percent is not None:
        color, status = get_color(percent)
        bar = max(0, min(percent, 100))
        percent_text = f"{percent:.2f}%"
    else:
        color, status, bar, percent_text = "#888888", "정보 없음", 0, "-"

    remaining_text = f"{remaining:,}면" if remaining is not None else "정보 없음"
    total_text = f"{int(total):,}면" if total is not None else "-"
    parked_text = f"{int(parked):,}대" if parked is not None else "-"

    card_html = textwrap.dedent(f"""\
    <div style="background:#FFFFFF; border:1px solid rgba(128,128,128,0.25); border-radius:18px; padding:22px; margin-bottom:18px; box-shadow:0 2px 8px rgba(0,0,0,0.04);">
        <div style="display:flex; justify-content:space-between; align-items:center;">
            <div style="font-size:20px; font-weight:750; color:#1E293B;">{name}</div>
            <div style="color:{color}; font-weight:700; font-size:14px;">{status}</div>
        </div>
        <div style="color:{color}; font-size:32px; font-weight:800; margin-top:16px;">{percent_text}</div>
        <div style="color:#64748B; font-size:13px;">{congestion_label}</div>
        <div style="height:12px; background:rgba(128,128,128,0.18); border-radius:20px; margin-top:12px; overflow:hidden;">
            <div style="height:100%; width:{bar}%; background:{color}; border-radius:20px;"></div>
        </div>
        <div style="display:flex; justify-content:space-between; margin-top:20px; gap:10px;">
            <div>
                <div style="color:#64748B; font-size:13px;">잔여 주차면</div>
                <div style="font-size:30px; font-weight:800; margin-top:4px; color:{color};">{remaining_text}</div>
            </div>
            <div style="text-align:right;">
                <div style="color:#64748B; font-size:13px;">전체 주차면</div>
                <div style="font-size:20px; font-weight:700; margin-top:12px; color:#1E293B;">{total_text}</div>
            </div>
        </div>
        <div style="border-top:1px solid rgba(128,128,128,0.2); margin-top:14px; padding-top:12px; color:#64748B; font-size:13px;">
            현재 주차 차량 : {parked_text}
        </div>
    </div>
    """)
    st.markdown(card_html, unsafe_allow_html=True)


def show_parking_tab():
    st.subheader("🚗 김해국제공항 실시간 주차장 현황")
    col1, col2 = st.columns([4, 1])
    with col1:
        st.caption("공공데이터포털 한국공항공사 주차장 혼잡도 및 실시간 주차 현황 Open API 연동")
    with col2:
        if st.button("🔄 주차 현황 새로고침", use_container_width=True):
            get_all_parking_data.clear()
            st.rerun()

    realtime_records, congestion_map, err = fetch_gimhae_parking()
    if err:
        st.error(f"주차장 API 조회 오류: {err}")
        return
    if not realtime_records:
        st.warning("현재 조회된 김해공항 주차정보가 없습니다.")
        return

    for i in range(0, len(realtime_records), 2):
        cols = st.columns(2)
        for j, record in enumerate(realtime_records[i:i+2]):
            name = str(record.get("parkingAirportCodeName", "")).strip()
            congestion = congestion_map.get(name)
            with cols[j]:
                show_card(record, congestion)

    first_record = realtime_records[0]
    update_date = first_record.get("parkingGetdate", "")
    update_time = first_record.get("parkingGettime", "")
    st.markdown(
        f"<div style='text-align:right; color:#64748B; font-size:12px;'>데이터 기준 시각 : {html.escape(str(update_date))} {html.escape(str(update_time))}</div>",
        unsafe_allow_html=True
    )