import pandas as pd
import streamlit as st

CSV_PATH = "한국공항공사_전국공항 시간대별 탑승승객 수 정보_20251231.csv"

@st.cache_data
def load_gimhae_data(file_path: str = CSV_PATH) -> pd.DataFrame:
    try:
        df = pd.read_csv(file_path, encoding="utf-8")
    except UnicodeDecodeError:
        df = pd.read_csv(file_path, encoding="cp949")

    # 김해공항(PUS) 데이터만 추출
    df_pus = df[df["공항"] == "PUS"].copy()
    df_pus["일자"] = pd.to_datetime(df_pus["일자"])
    df_pus["시간대"] = df_pus["시간대"].astype(int)
    df_pus["탑승승객수"] = pd.to_numeric(df_pus["탑승승객수"], errors="coerce").fillna(0)
    df_pus["연도"] = df_pus["일자"].dt.year

    return df_pus


def analyze_3years_by_month_day(df_pus: pd.DataFrame, selected_date) -> dict:
    month = selected_date.month
    day = selected_date.day

    # 선택한 월/일과 일치하는 3개년 데이터 필터링
    filtered = df_pus[(df_pus["일자"].dt.month == month) & (df_pus["일자"].dt.day == day)]

    years = [2023, 2024, 2025]
    results = {}
    all_hours = pd.DataFrame({"시간대": range(24)})

    for y in years:
        y_df = filtered[filtered["연도"] == y]
        if not y_df.empty:
            grouped = y_df.groupby("시간대", as_index=False)["탑승승객수"].sum()
            merged = pd.merge(all_hours, grouped, on="시간대", how="left").fillna(0)
        else:
            merged = all_hours.copy()
            merged["탑승승객수"] = 0

        merged["탑승승객수"] = merged["탑승승객수"].astype(int)
        results[y] = merged

    return results


def get_passenger_congestion_info(df_pus: pd.DataFrame, selected_date, target_hour: int):
    """선택한 월/일 및 시간대의 3개년 평균 승객 수를 기반으로 혼잡도 및 추가 권장 시간을 계산"""
    yearly_results = analyze_3years_by_month_day(df_pus, selected_date)
    pax_list = []
    for y in [2023, 2024, 2025]:
        y_df = yearly_results[y]
        val = int(y_df.loc[y_df["시간대"] == target_hour, "탑승승객수"].values[0])
        if val > 0:
            pax_list.append(val)

    avg_pax = int(sum(pax_list) / len(pax_list)) if pax_list else 0

    if avg_pax >= 3000:
        return 25, "🔴 매우 혼잡", f"동일 날짜 3개년 {target_hour:02d}시 평균 승객 {avg_pax:,}명 (초혼잡 시간대)", avg_pax
    elif avg_pax >= 2000:
        return 15, "🟠 혼잡", f"동일 날짜 3개년 {target_hour:02d}시 평균 승객 {avg_pax:,}명 (혼잡 시간대)", avg_pax
    elif avg_pax >= 1000:
        return 5, "🟡 보통", f"동일 날짜 3개년 {target_hour:02d}시 평균 승객 {avg_pax:,}명 (보통 수준)", avg_pax
    else:
        return 0, "🟢 원활", f"동일 날짜 3개년 {target_hour:02d}시 평균 승객 {avg_pax:,}명 (여유 시간대)", avg_pax