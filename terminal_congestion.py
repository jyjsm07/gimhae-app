import os
import datetime
from concurrent.futures import ThreadPoolExecutor
import requests
import urllib3
import xml.etree.ElementTree as ET
import pandas as pd
import streamlit as st
import plotly.graph_objects as go
from dotenv import load_dotenv

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
load_dotenv()

KST = datetime.timezone(datetime.timedelta(hours=9))


def get_today_kst():
    return datetime.datetime.now(KST).date()


def get_api_key():
    try:
        if "AIRPORT_KEY" in st.secrets:
            return str(st.secrets["AIRPORT_KEY"]).strip()
    except Exception:
        pass
    return os.getenv("AIRPORT_KEY", "").strip()


def calc_delay(std, etd, rmk):
    delay_min = 0
    if len(std) == 4 and len(etd) == 4 and std.isdigit() and etd.isdigit():
        s_m = int(std[:2]) * 60 + int(std[2:])
        e_m = int(etd[:2]) * 60 + int(etd[2:])
        diff = e_m - s_m
        if diff < -720:
            diff += 1440
        delay_min = max(0, diff)
    is_delayed = (delay_min >= 15) or ("지연" in rmk)
    return delay_min, is_delayed


def parse_info_xml(xml_text):
    rows = []
    try:
        root = ET.fromstring(xml_text)
    except Exception:
        return rows, 0, 0

    total_text = (root.findtext(".//totalCount") or "0").strip()
    total_count = int(total_text) if total_text.isdigit() else 0
    items = root.findall(".//item")

    for item in items:
        airport = (item.findtext("airport") or "").strip()
        boarding = (item.findtext("boardingKor") or "").strip()
        io = (item.findtext("io") or "").strip()
        if (airport == "PUS" or "김해" in boarding or "부산" in boarding) and io == "O":
            std = (item.findtext("std") or "").strip()
            etd = (item.findtext("etd") or "").strip()
            line = (item.findtext("line") or "국내").strip()
            rmk = (item.findtext("rmkKor") or "").strip()
            airline = (item.findtext("airlineKorean") or "").strip()
            fln = (item.findtext("airFln") or "").strip()
            dest = (item.findtext("arrivedKor") or "").strip()

            hour = int(std[:2]) if len(std) >= 2 and std[:2].isdigit() else -1
            delay_min, is_delayed = calc_delay(std, etd, rmk)

            if 0 <= hour <= 23:
                rows.append({
                    "hour": hour,
                    "구분": line,
                    "편명": fln,
                    "항공사": airline,
                    "목적지": dest,
                    "예정시각": f"{std[:2]}:{std[2:]}" if len(std) == 4 else std,
                    "변경시각": f"{etd[:2]}:{etd[2:]}" if len(etd) == 4 else etd,
                    "지연분": delay_min,
                    "지연여부": is_delayed,
                    "상태": rmk if rmk else "정상"
                })
    return rows, total_count, len(items)


def parse_depart_xml(xml_text, target_yyyymmdd):
    rows = []
    try:
        root = ET.fromstring(xml_text)
    except Exception:
        return rows

    for item in root.findall(".//item"):
        dep_code = (item.findtext("depAirportCode") or "").strip()
        dep_name = (item.findtext("depAirport") or "").strip()
        sday = (item.findtext("searchday") or "").strip()
        if (dep_code == "PUS" or "김해" in dep_name or "부산" in dep_name) and (not sday or sday == target_yyyymmdd):
            sched = (item.findtext("scheduledatetime") or "").strip()
            est = (item.findtext("estimateddatetime") or "").strip()
            std = sched[8:12] if len(sched) >= 12 else ""
            etd = est[8:12] if len(est) >= 12 else ""
            line = (item.findtext("line") or "국내").strip()
            rmk = (item.findtext("rmkKor") or "").strip()
            airline = (item.findtext("airline") or "").strip()
            fln = (item.findtext("flightid") or "").strip()
            dest = (item.findtext("arrAirport") or "").strip()

            hour = int(std[:2]) if len(std) >= 2 and std[:2].isdigit() else -1
            delay_min, is_delayed = calc_delay(std, etd, rmk)

            if 0 <= hour <= 23:
                rows.append({
                    "hour": hour,
                    "구분": line,
                    "편명": fln,
                    "항공사": airline,
                    "목적지": dest,
                    "예정시각": f"{std[:2]}:{std[2:]}" if len(std) == 4 else std,
                    "변경시각": f"{etd[:2]}:{etd[2:]}" if len(etd) == 4 else etd,
                    "지연분": delay_min,
                    "지연여부": is_delayed,
                    "상태": rmk if rmk else "정상"
                })
    return rows


def request_xml(url, params):
    try:
        res = requests.get(
            url,
            params=params,
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=10,
            verify=False,
        )
        if res.status_code == 200:
            return res.text
    except Exception:
        pass
    return ""


def fetch_gimhae_realtime(target_date):
    cache_key = target_date.strftime("%Y%m%d")
    now_ts = datetime.datetime.now(KST).timestamp()
    cache_dict = st.session_state.setdefault("gimhae_live_cache_v2", {})
    cached = cache_dict.get(cache_key)
    if cached and (now_ts - cached["ts"] < 600) and not cached["df"].empty:
        return cached["df"]

    api_key = get_api_key()
    if not api_key:
        return pd.DataFrame()

    today = get_today_kst()
    diff_days = (target_date - today).days
    rows = []

    if target_date == today:
        info_url = "https://apis.data.go.kr/B551178/flight-status/info"
        for extra_params in [
            {"schAirCode": "PUS", "schIOType": "O", "numOfRows": 1000, "pageNo": 1},
            {"airport": "PUS", "io": "O", "numOfRows": 1000, "pageNo": 1},
        ]:
            params = {"serviceKey": api_key, **extra_params}
            text = request_xml(info_url, params)
            if text:
                parsed, total_count, item_cnt = parse_info_xml(text)
                if parsed:
                    rows = parsed
                    break

        if not rows:
            first_text = request_xml(info_url, {"serviceKey": api_key, "pageNo": 1, "numOfRows": 100})
            if first_text:
                first_rows, total_count, item_cnt = parse_info_xml(first_text)
                rows.extend(first_rows)
                if item_cnt > 0 and total_count > item_cnt:
                    max_pages = min(20, (total_count + item_cnt - 1) // item_cnt)
                    def fetch_page(p):
                        t = request_xml(info_url, {"serviceKey": api_key, "pageNo": p, "numOfRows": item_cnt})
                        r, _, _ = parse_info_xml(t) if t else ([], 0, 0)
                        return r
                    with ThreadPoolExecutor(max_workers=6) as ex:
                        for page_rows in ex.map(fetch_page, range(2, max_pages + 1)):
                            rows.extend(page_rows)

    if not rows and -3 <= diff_days <= 6:
        depart_url = "https://apis.data.go.kr/B551178/flight-status/depart"
        for extra_params in [
            {"depAirportCode": "PUS", "searchday": cache_key, "numOfRows": 1000, "pageNo": 1},
            {"schAirCode": "PUS", "searchday": cache_key, "numOfRows": 1000, "pageNo": 1},
        ]:
            params = {"serviceKey": api_key, **extra_params}
            text = request_xml(depart_url, params)
            if text:
                parsed = parse_depart_xml(text, cache_key)
                if parsed:
                    rows = parsed
                    break

    df = pd.DataFrame(rows).drop_duplicates(subset=["편명", "예정시각"]) if rows else pd.DataFrame()
    if not df.empty:
        df = df.sort_values(by=["hour", "예정시각"]).reset_index(drop=True)
        cache_dict[cache_key] = {"ts": now_ts, "df": df}
    return df


def build_terminal_hourly_df(target_date):
    hours = list(range(6, 23))
    is_weekend = target_date.weekday() >= 4
    bonus = 10 if is_weekend else 0

    dom_base = [45, 72, 78, 65, 55, 50, 48, 52, 58, 60, 66, 75, 80, 74, 62, 48, 35]
    intl_base = [70, 90, 92, 78, 60, 52, 65, 74, 70, 58, 55, 62, 72, 82, 76, 55, 30]

    df_result = pd.DataFrame({
        "hour": hours,
        "시간대": [f"{h:02d}시" for h in hours],
        "국내선_혼잡도": [min(100, v + bonus) for v in dom_base],
        "국제선_혼잡도": [min(100, v + bonus) for v in intl_base],
        "국내선_편수": [0] * len(hours),
        "국제선_편수": [0] * len(hours),
    })

    realtime_df = fetch_gimhae_realtime(target_date)
    is_live = not realtime_df.empty

    if is_live:
        for idx, row in df_result.iterrows():
            h = row["hour"]
            sub = realtime_df[realtime_df["hour"] == h]
            dom_sub = sub[sub["구분"] == "국내"]
            intl_sub = sub[sub["구분"] == "국제"]

            dom_cnt = len(dom_sub)
            intl_cnt = len(intl_sub)
            dom_delay = int(dom_sub["지연여부"].sum()) if dom_cnt > 0 else 0
            intl_delay = int(intl_sub["지연여부"].sum()) if intl_cnt > 0 else 0

            df_result.at[idx, "국내선_편수"] = dom_cnt
            df_result.at[idx, "국제선_편수"] = intl_cnt

            dom_score = min(100, 15 + dom_cnt * 7 + dom_delay * 6)
            intl_score = min(100, 15 + intl_cnt * 6 + intl_delay * 6)
            df_result.at[idx, "국내선_혼잡도"] = dom_score
            df_result.at[idx, "국제선_혼잡도"] = intl_score

    return df_result, realtime_df, is_live


def classify_congestion(score):
    if score >= 85:
        return "🔴 매우 혼잡", 30, 45
    elif score >= 65:
        return "🟠 혼잡", 20, 30
    elif score >= 40:
        return "🟡 보통", 10, 20
    else:
        return "🟢 원활", 0, 10


def get_bar_color(score):
    if score >= 85:
        return "#E74C3C"
    elif score >= 65:
        return "#F39C12"
    elif score >= 40:
        return "#F1C40F"
    else:
        return "#2ECC71"


def get_extra_minutes(target_date, target_hour, terminal):
    df, _, _ = build_terminal_hourly_df(target_date)
    col = "국내선_혼잡도" if terminal == "국내선" else "국제선_혼잡도"

    row = df[df["hour"] == target_hour]
    if row.empty:
        return 0, "🟢 원활", f"김해공항 {terminal} 심야/새벽 시간대로 보안검색 대기 여유"

    score = int(row[col].values[0])
    status, extra_min, wait_min = classify_congestion(score)
    detail = f"김해공항 {terminal} {target_hour:02d}시 혼잡지수 {score}점 (수속·보안검색 예상 {wait_min}분)"
    return extra_min, status, detail


def show_tab(target_date, target_hour, terminal):
    st.subheader(f"🏢 김해공항 {terminal} 터미널 혼잡도 분석")

    df, realtime_df, is_live = build_terminal_hourly_df(target_date)
    extra_min, status, detail = get_extra_minutes(target_date, target_hour, terminal)

    if is_live:
        st.success(f"📡 **실시간 데이터 연동 중:** {target_date.strftime('%Y-%m-%d')} 김해공항 출발 항공편 총 **{len(realtime_df)}편**의 실제 운항·지연 데이터를 반영했습니다.")
    else:
        st.info(f"📅 **예약일 패턴 예측 모드:** {target_date.strftime('%Y-%m-%d')}({['월','화','수','목','금','토','일'][target_date.weekday()]}요일) 시간대별 김해공항 혼잡 패턴을 반영했습니다.")

    row = df[df["hour"] == target_hour]
    col = "국내선_혼잡도" if terminal == "국내선" else "국제선_혼잡도"
    score = int(row[col].values[0]) if not row.empty else 20
    _, _, wait_min = classify_congestion(score)

    c1, c2, c3 = st.columns(3)
    c1.metric(f"{terminal} 터미널 상태", status, f"혼잡지수 {score}/100점")
    c2.metric("예상 수속·보안검색 대기", f"약 {wait_min}분")
    c3.metric("권장 도착 가산 시간", f"+{extra_min}분")

    bar_colors = [get_bar_color(s) for s in df[col]]
    line_widths = [3 if h == target_hour else 0 for h in df["hour"]]
    line_colors = ["#111111" if h == target_hour else "rgba(0,0,0,0)" for h in df["hour"]]

    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=df["hour"],
        y=df[col],
        text=df[col],
        textposition="outside",
        marker=dict(
            color=bar_colors,
            line=dict(color=line_colors, width=line_widths)
        ),
        showlegend=False
    ))

    if 6 <= target_hour <= 22:
        fig.add_vline(
            x=target_hour,
            line_width=2,
            line_dash="dash",
            line_color="#222222",
            annotation_text=f"내 출발({target_hour:02d}시)",
            annotation_position="top right"
        )

    fig.update_layout(
        title=f"김해공항 {terminal} 터미널 시간대별 혼잡도 (🟢원활 · 🟡보통 · 🟠혼잡 · 🔴매우혼잡)",
        xaxis_title="출발 시간대",
        yaxis_title="혼잡도 지수 (0~100)",
        xaxis=dict(
            tickmode="array",
            tickvals=df["hour"],
            ticktext=df["시간대"]
        ),
        yaxis=dict(range=[0, 120]),
        height=400
    )
    st.plotly_chart(fig, use_container_width=True)

    if is_live:
        line_filter = "국내" if terminal == "국내선" else "국제"
        hour_flights = realtime_df[(realtime_df["hour"] == target_hour) & (realtime_df["구분"] == line_filter)]
        with st.expander(f"✈️ {target_hour:02d}시대 김해공항 {terminal} 실제 출발편 목록 ({len(hour_flights)}편)", expanded=True):
            if not hour_flights.empty:
                st.dataframe(
                    hour_flights[["편명", "항공사", "목적지", "예정시각", "변경시각", "지연분", "상태"]],
                    use_container_width=True,
                    hide_index=True
                )
            else:
                st.write("해당 시간대에 조회된 출발편이 없습니다.")


if __name__ == "__main__":
    st.set_page_config(page_title="김해공항 터미널 혼잡도", layout="wide")
    st.sidebar.header("✈️ 항공편 조건 입력")
    d = st.sidebar.date_input("출발 날짜", get_today_kst())
    t = st.sidebar.time_input("출발 시각", datetime.time(8, 30))
    term = st.sidebar.radio("터미널", ["국내선", "국제선"])
    show_tab(d, t.hour, term)
