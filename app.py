import datetime
import platform
import streamlit as st
import matplotlib.pyplot as plt

from logic import load_gimhae_data, analyze_3years_by_month_day, get_passenger_congestion_info
import terminal_congestion
import parking_module

# 운영체제별 한글 폰트 설정
if platform.system() == "Windows":
    plt.rcParams["font.family"] = "Malgun Gothic"
else:
    plt.rcParams["font.family"] = "NanumGothic"
plt.rcParams["axes.unicode_minus"] = False

st.set_page_config(
    page_title="김해공항 스마트 도착 시간 추천 시스템",
    page_icon="✈️",
    layout="wide",
    initial_sidebar_state="expanded"
)

# 하늘 테마 배경 + 가독성 카드 CSS + 가산 시간 배지 빨간색 커스텀
sky_bg_css = """
<style>
.stApp {
    background-color: #87CEEB;
    background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='1200' height='600' viewBox='0 0 1200 600'%3E%3Cdefs%3E%3ClinearGradient id='sky' x1='0%25' y1='0%25' x2='0%25' y2='100%25'%3E%3Cstop offset='0%25' stop-color='%2356CCF2'/%3E%3Cstop offset='100%25' stop-color='%23BFE9FF'/%3E%3C/linearGradient%3E%3C/defs%3E%3Crect width='1200' height='600' fill='url(%23sky)'/%3E%3Cg fill='%23ffffff' opacity='0.82'%3E%3Ccircle cx='180' cy='120' r='45'/%3E%3Ccircle cx='225' cy='110' r='55'/%3E%3Ccircle cx='275' cy='125' r='40'/%3E%3Cellipse cx='225' cy='140' rx='85' ry='28'/%3E%3Ccircle cx='650' cy='90' r='40'/%3E%3Ccircle cx='695' cy='80' r='50'/%3E%3Ccircle cx='740' cy='95' r='38'/%3E%3Cellipse cx='695' cy='108' rx='78' ry='25'/%3E%3Ccircle cx='980' cy='160' r='50'/%3E%3Ccircle cx='1035' cy='148' r='60'/%3E%3Ccircle cx='1090' cy='165' r='45'/%3E%3Cellipse cx='1035' cy='180' rx='95' ry='30'/%3E%3C/g%3E%3C/svg%3E");
    background-size: cover;
    background-attachment: fixed;
}
.block-container {
    background-color: rgba(255, 255, 255, 0.94);
    padding: 2rem 2.5rem 2.5rem 2.5rem !important;
    border-radius: 18px;
    margin-top: 1.2rem;
    margin-bottom: 1.5rem;
    box-shadow: 0 8px 24px rgba(0, 40, 80, 0.12);
}
.recommend-banner {
    background: linear-gradient(135deg, #1E3A8A 0%, #2563EB 100%);
    color: white;
    padding: 24px 28px;
    border-radius: 16px;
    margin-bottom: 12px;
    box-shadow: 0 6px 18px rgba(37, 99, 235, 0.25);
}
/* [수정 1] st.metric의 가산 시간 배지(delta)를 빨간색으로 변경 */
[data-testid="stMetricDelta"] {
    background-color: #FEE2E2 !important;
    color: #DC2626 !important;
    padding: 2px 8px;
    border-radius: 999px;
}
[data-testid="stMetricDelta"] svg {
    fill: #DC2626 !important;
    color: #DC2626 !important;
}
</style>
"""
st.markdown(sky_bg_css, unsafe_allow_html=True)

# ---------------------------------------------------------
# 사이드바: 사용자 여행 일정 입력
# ---------------------------------------------------------
KST = datetime.timezone(datetime.timedelta(hours=9))
today_kst = datetime.datetime.now(KST).date()

st.sidebar.header("🧳 내 여행 일정 입력")
selected_date = st.sidebar.date_input("1. 출발 날짜 선택", value=today_kst)
selected_time = st.sidebar.time_input("2. 항공편 출발 시각", value=datetime.time(9, 30), step=600)
terminal_type = st.sidebar.radio("3. 이용 터미널", ["국내선", "국제선"], horizontal=True)
use_car = st.sidebar.checkbox("4. 자차 이용 (공항 주차장 이용)", value=True)
has_checked_bag = st.sidebar.checkbox("5. 위탁 수하물(짐 부치기) 있음", value=True)

st.sidebar.divider()
st.sidebar.info("💡 날짜와 시간을 변경하면 3개년 승객 데이터·터미널 수속·주차장 혼잡도를 종합해 권장 도착 시각을 자동으로 다시 계산합니다.")

# ---------------------------------------------------------
# 데이터 로드 및 통합 도착 권장 시간 계산
# ---------------------------------------------------------
df_pus = load_gimhae_data()
target_hour = selected_time.hour

# 기본 여유 시간 (국내선 60분 / 국제선 120분)
base_minutes = 60 if terminal_type == "국내선" else 120
bag_minutes = 15 if has_checked_bag else 0

# 파트 1: 3개년 과거 승객 수 기반 가산 시간
pax_extra, pax_status, pax_detail, avg_3yr_pax = get_passenger_congestion_info(df_pus, selected_date, target_hour)

# 파트 2: 터미널 절차·운항 혼잡도 기반 가산 시간
term_extra, term_status, term_detail = terminal_congestion.get_extra_minutes(selected_date, target_hour, terminal_type)

# 파트 3: 주차장 혼잡도 기반 가산 시간
park_extra, park_status, park_detail = parking_module.get_parking_extra_minutes(use_car, selected_date, today_kst)

total_before_minutes = base_minutes + bag_minutes + pax_extra + term_extra + park_extra

dep_dt = datetime.datetime.combine(selected_date, selected_time)
rec_arrival_dt = dep_dt - datetime.timedelta(minutes=total_before_minutes)

# ---------------------------------------------------------
# 상단 타이틀 및 종합 추천 결과 대시보드
# ---------------------------------------------------------
st.markdown(
    "<h1 style='font-size: 2.0rem; font-weight: 800; margin-bottom: 0.3rem; color: #1E293B;'>✈️ 김해공항 스마트 공항 도착 시간 추천</h1>",
    unsafe_allow_html=True
)
st.caption("과거 3개년 승객 통계 + 실시간/예측 터미널 혼잡도 + 실시간 주차 현황을 결합한 맞춤형 공항 도착 가이드")

# 핵심 추천 배너
rec_day_str = "전날 " if rec_arrival_dt.date() < selected_date else ""
st.markdown(f"""
<div class="recommend-banner">
    <div style="font-size: 15px; opacity: 0.9; margin-bottom: 6px;">
        📅 {selected_date.strftime('%Y년 %m월 %d일')} ({['월','화','수','목','금','토','일'][selected_date.weekday()]}) · <b>{terminal_type}</b> · 출발 <b>{selected_time.strftime('%H:%M')}</b> 기준
    </div>
    <div style="font-size: 28px; font-weight: 800; margin-bottom: 8px;">
        ⏰ 출발 <span style="color: #FDE047;">{total_before_minutes // 60}시간 {total_before_minutes % 60}분 전</span> ({rec_day_str}<span style="color: #FDE047;">{rec_arrival_dt.strftime('%H:%M')}</span>)까지 공항 도착을 추천합니다!
    </div>
    <div style="font-size: 14px; opacity: 0.92;">
        기본 권장({base_minutes}분) + 수하물({bag_minutes}분) + 과거 승객혼잡({pax_extra}분) + 터미널수속({term_extra}분) + 주차여유({park_extra}분)
    </div>
</div>
""", unsafe_allow_html=True)

# [수정 2] 문장 앞 점(불릿) 제거
with st.expander("⏱️ 시간 계산 기준"):
    st.markdown("""
**기본 권장 시간:** 국내선 **60분** / 국제선 **120분**  
**위탁 수하물(짐 부치기):** 체크 시 **+15분** 추가 (미체크 시 0분)  

**① 3개년 동월·동일 승객 추이 (과거 데이터 기반):**  
    해당 시간대 평균 승객 **1,000명 미만**(원활): **+0분**  
    **1,000명 이상**(보통): **+5분** / **2,000명 이상**(혼잡): **+15분** / **3,000명 이상**(매우 혼잡): **+25분**  

**② 터미널 절차·운항 혼잡도 (실시간 항공편 및 요일 패턴 기반):**  
    혼잡지수 **40점 미만**(원활): **+0분** / **40점 이상**(보통): **+10분** / **65점 이상**(혼잡): **+20분** / **85점 이상**(매우 혼잡): **+30분**  

**③ 공항 주차장 혼잡도 (자차 이용 체크 시 반영, 대중교통은 0분):**  
    *당일 출발(실시간 주차 점유율 반영):* 50% 미만 **+5분** / 50% 이상 **+10분** / 75% 이상 **+15분** / 90% 이상(만차 임박) **+25분**  
    *미래 날짜 예약(요일 패턴 반영):* 평일(월-목) **+10분** / 주말(금-일) **+15분**
    """)

# 3개 파트 핵심 요약 카드
c1, c2, c3 = st.columns(3)
with c1:
    st.metric("① 3개년 동월·동일 승객 추이", pax_status, f"가산 +{pax_extra}분")
    st.caption(pax_detail)
with c2:
    st.metric(f"② {terminal_type} 터미널 절차 혼잡도", term_status, f"가산 +{term_extra}분")
    st.caption(term_detail)
with c3:
    st.metric("③ 공항 주차장 혼잡도", park_status, f"가산 +{park_extra}분")
    st.caption(park_detail)

st.divider()

# ---------------------------------------------------------
# 하단 3개 탭: 각 조원의 상세 분석 화면 100% 제공
# ---------------------------------------------------------
tab1, tab2, tab3 = st.tabs([
    "📊 1. 3개년 시간대별 승객 수 분석",
    "🏢 2. 터미널 수속·운항 혼잡도",
    "🚗 3. 실시간 주차장 현황 (당일 확인)"
])

# [탭 1] 본인 파트: 김해공항 3개년(2023~2025) 승객 수 비교 그래프
with tab1:
    st.subheader(f"📊 {selected_date.month}월 {selected_date.day}일 김해공항 3개년(2023~2025) 시간대별 승객 수")
    yearly_results = analyze_3years_by_month_day(df_pus, selected_date)
    years = [2023, 2024, 2025]

    global_max_pax = max(int(yearly_results[y]["탑승승객수"].max()) for y in years)
    y_limit = global_max_pax * 1.15 if global_max_pax > 0 else 100

    cols = st.columns(3)
    for idx, year in enumerate(years):
        with cols[idx]:
            # [수정 3] 각 연도마다 구분해서 보기 편하게 테두리 박스(border=True) 적용
            with st.container(border=True):
                hourly_df = yearly_results[year]
                total_pax = int(hourly_df["탑승승객수"].sum())

                if total_pax > 0:
                    peak_row = hourly_df.loc[hourly_df["탑승승객수"].idxmax()]
                    peak_hour = int(peak_row["시간대"])
                    peak_pax = int(peak_row["탑승승객수"])

                    st.markdown(f"#### [ {year}년 ]")
                    m1, m2 = st.columns(2)
                    m1.metric("총 승객 수", f"{total_pax:,}명")
                    m2.metric("최고 혼잡", f"{peak_hour}시 ({peak_pax:,}명)")

                    fig, ax = plt.subplots(figsize=(5.5, 4.0))
                    colors = [
                        "#F59E0B" if h == target_hour else ("#FF4B4B" if h == peak_hour else "#4A90E2")
                        for h in hourly_df["시간대"]
                    ]
                    ax.bar(hourly_df["시간대"], hourly_df["탑승승객수"], color=colors, width=0.75)
                    ax.set_title(f"{year}년 {selected_date.month}월 {selected_date.day}일 (노랑: 내 출발 {target_hour}시)", fontsize=10, fontweight="bold", pad=10)
                    ax.set_xlabel("시간대 (0~23시)", fontsize=9)
                    ax.set_ylabel("탑승승객 수 (명)", fontsize=9)
                    ax.set_xticks(range(0, 24, 2))
                    ax.tick_params(axis="both", labelsize=8)
                    ax.set_ylim(0, y_limit)
                    ax.grid(axis="y", linestyle="--", alpha=0.4)
                    fig.tight_layout()
                    st.pyplot(fig)
                    plt.close(fig)

                    with st.expander(f"{year}년 상세 데이터 표"):
                        st.dataframe(hourly_df, use_container_width=True, height=250)
                else:
                    st.markdown(f"#### [ {year}년 ]")
                    st.info(f"{year}년 해당 날짜의 운항 데이터가 없습니다.")

# [탭 2] 조원 1 파트: 터미널 혼잡도
with tab2:
    terminal_congestion.show_tab(selected_date, target_hour, terminal_type)

# [탭 3] 조원 2 파트: 실시간 주차장 현황
with tab3:
    parking_module.show_parking_tab()