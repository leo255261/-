import streamlit as st
import pandas as pd
import folium
from folium.plugins import HeatMap
from streamlit_folium import st_folium

# 1. 網頁頁面設定
st.set_page_config(page_title="新北市交通安全分析看板", layout="wide")
st.title("🚗 新北市 A1 類交通事故原因與固定式測速照相分析")
st.markdown("本專案使用內政部警政署原始事故數據，分析全台車禍熱點、發生時段，並與新北市固定式測速照相點位進行成效對比。")

# 2. 讀取並清洗資料 (全新防爆 X 軸修正版)
@st.cache_data
def load_data():
    df_acc = pd.read_csv("data/accident_data.csv", encoding='utf-8-sig')
    
    # 1. 先將發生時間轉為純數字
    df_acc['發生時間_num'] = pd.to_numeric(df_acc['發生時間'], errors='coerce')
    
    # 2. 計算小時
    df_acc['小時'] = df_acc['發生時間_num'] // 10000
    
    # 【最核心修正】強制規定小時只能在 0 到 23 之間，徹底消滅 -8 等異常負數
    df_acc = df_acc[(df_acc['小時'] >= 0) & (df_acc['小時'] <= 23)]
    
    # 3. 確保經緯度也是正常的台灣範圍（經度約 120-122，緯度約 22-26）
    # 這樣可以防止極端經緯度把行政區連動過濾搞壞
    df_acc = df_acc.dropna(subset=['經度', '緯度'])
    df_acc = df_acc[(df_acc['經度'] > 119) & (df_acc['經度'] < 123) & (df_acc['緯度'] > 21) & (df_acc['緯度'] < 26)]
    
    # 4. 年齡清洗與分群
    df_acc['當事者事故發生時年齡_num'] = pd.to_numeric(df_acc['當事者事故發生時年齡'], errors='coerce')
    age_bins = [0, 18, 25, 40, 65, 120]
    age_labels = ['18歲以下(無照高危險)', '18-24歲(剛拿駕照青年)', '25-39歲(壯年通勤)', '40-64歲(中老年)', '65歲以上(高齡族群)']
    df_acc['年齡層'] = pd.cut(df_acc['當事者事故發生時年齡_num'], bins=age_bins, labels=age_labels, right=False)
    
    # 5. 讀取測速照相資料
    df_cam = pd.read_csv("data/enforcement.csv", encoding='utf-8-sig')
    df_cam = df_cam.dropna(subset=['longitude', 'latitude'])
    
    return df_acc, df_cam


try:
    df_accident, df_camera = load_data()
except Exception as e:
    st.error(f"❌ 資料讀取失敗！錯誤訊息: {e}")
    st.stop()

# 3. 側邊欄行政區篩選器
st.sidebar.header("🗺️ 區域特定篩選")
if 'regionname' in df_camera.columns:
    all_regions = ["全部行政區"] + list(df_camera['regionname'].dropna().unique())
    selected_region = st.sidebar.selectbox("選擇要分析的新北市行政區", all_regions)
    
    if selected_region != "全部行政區":
        df_camera_filtered = df_camera[df_camera['regionname'] == selected_region]
        lat_min, lat_max = df_camera_filtered['latitude'].min(), df_camera_filtered['latitude'].max()
        lon_min, lon_max = df_camera_filtered['longitude'].min(), df_camera_filtered['longitude'].max()
        df_acc_filtered = df_accident[
            (df_accident['緯度'] >= lat_min) & (df_accident['緯度'] <= lat_max) &
            (df_accident['經度'] >= lon_min) & (df_accident['經度'] <= lon_max)
        ]
    else:
        df_camera_filtered = df_camera.copy()
        df_acc_filtered = df_accident.copy()
else:
    df_camera_filtered = df_camera.copy()
    df_acc_filtered = df_accident.copy()

# 4. 主要區塊一：關鍵指標摘要 (KPIs)
col1, col2, col3 = st.columns(3)
with col1:
    st.metric(label="📊 當前分析區域車禍事故總件數", value=f"{len(df_acc_filtered):,} 件")
with col2:
    st.metric(label="📸 當前區域測速照相總數", value=f"{len(df_camera_filtered):,} 處")
with col3:
    sub_reason_col = '肇因研判子類別名稱-主要'
    if sub_reason_col in df_acc_filtered.columns and not df_acc_filtered.empty:
        top_reason = df_acc_filtered[sub_reason_col].value_counts().index[0]
    else:
        top_reason = "尚無數據"
    st.metric(label="⚠️ 當前區域第一大肇事主因", value=top_reason)

st.markdown("---")

# 5. 主要區塊二：基本數據統計圖表
left_chart, right_chart = st.columns(2)

with left_chart:
    st.subheader("⏰ 每日各時段事故發生數量 (24小時制)")
    hourly_counts = df_acc_filtered['小時'].value_counts().sort_index()
    st.line_chart(hourly_counts)
    st.caption("💡 洞察一（時間錯覺）：折線圖頂峰是否集中在 18 點下班時間？這證明傍晚通勤時間比深夜飆車更危險。")

with right_chart:
    st.subheader("📋 前五大主要肇事原因排行 (詳細子類別)")
    if sub_reason_col in df_acc_filtered.columns and not df_acc_filtered.empty:
        sub_reason_counts = df_acc_filtered[sub_reason_col].value_counts().head(5)
        st.bar_chart(sub_reason_counts)
        st.caption("💡 洞察二（因地制宜）：精準看出該區車禍究竟是『未依規定讓車』最多，還是『超速』最多。")
    else:
        st.write("未找到原因欄位")

st.markdown("---")

# 🌟 5.5 主要區塊二點五：大數據深入剖析區 (年齡層與光線、車種完全同步！)
st.header("🎯 大數據深度剖析")
insight_col1, insight_col2, insight_col3 = st.columns(3) # 改成三欄排版

with insight_col1:
    st.subheader("💡 隱藏洞察一：光線條件與事故關聯性")
    light_col = '光線名稱'
    if light_col in df_acc_filtered.columns and not df_acc_filtered.empty:
        light_counts = df_acc_filtered[light_col].value_counts().head(5)
        st.bar_chart(light_counts)
        st.caption("💡 數據解讀：觀察『有照明的夜間/暮光』是否高於『無照明的深夜』？證明視線交替與放鬆戒心更危險。")
    else:
        st.write("未找到『光線名稱』欄位")

with insight_col2:
    st.subheader("💡 隱藏洞察二：高風險車種排行")
    vehicle_col = '當事者區分-類別-大類別名稱-車種'
    if vehicle_col in df_acc_filtered.columns and not df_acc_filtered.empty:
        vehicle_counts = df_acc_filtered[vehicle_col].value_counts().head(5)
        st.bar_chart(vehicle_counts)
        st.caption("💡 數據解讀：掌握重大車禍的第一當事者主要載具（通常為機車），方便精準宣導。")
    else:
        st.write("未找到車種欄位")

with insight_col3:
    st.subheader("💡 隱藏洞察三：當事者年齡層分佈")
    if '年齡層' in df_acc_filtered.columns and not df_acc_filtered.empty:
        # 統計各年齡層數量並依群組排序
        age_counts = df_acc_filtered['年齡層'].value_counts().sort_index()
        st.bar_chart(age_counts)
        st.caption("💡 數據解讀：觀察『剛拿駕照青年』與『65歲以上高齡族群』的佔比。這正是我們講稿中提到的核心高風險群！")
    else:
        st.write("未找到年齡層資料")

st.markdown("---")

# 6. 主要區塊三：地理資訊視覺化
st.subheader("🗺️ 事故危險熱點與測速執法點位對照地圖")
st.markdown("下方**紅橘色區塊為車禍熱成圖（越紅代表越危險）**，**藍色相機為固定式測速照相點**。")

if not df_camera_filtered.empty:
    map_center = [df_camera_filtered['latitude'].mean(), df_camera_filtered['longitude'].mean()]
    zoom_val = 13 if selected_region != "全部行政區" else 11
else:
    map_center = [24.99, 121.50]
    zoom_val = 11

m = folium.Map(location=map_center, zoom_start=zoom_val, tiles="OpenStreetMap")

# 疊加車禍熱度圖
heat_data = df_acc_filtered[['緯度', '經度']].values.tolist()
if heat_data:
    HeatMap(heat_data, radius=15, blur=10, min_opacity=0.4).add_to(m)

# 疊加固定式測速照相點位
for idx, row in df_camera_filtered.iterrows():
    addr = row.get('address', '未知地址')
    limit_speed = row.get('limit', '未知')
    violation = row.get('violation types', '測速')
    
    folium.Marker(
        location=[row['latitude'], row['longitude']],
        popup=f"📍 {addr}<br>⏱️ 速限: {limit_speed}<br>🚫 項目: {violation}",
        icon=folium.Icon(color='blue', icon='camera')
    ).add_to(m)

st_folium(m, width="100%", height=500, key=f"map_{selected_region}")
