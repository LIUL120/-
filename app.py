import streamlit as st
import pandas as pd
import numpy as np

# 1. 页面基本设置
st.set_page_config(page_title="医院进销存与集采看板", page_icon="🏥", layout="wide")
st.title("🏥 医院进销存与集采进度动态看板")

# 2. 定义数据处理函数
@st.cache_data
def process_data(file):
    # 根据文件类型读取数据 (自带中文编码容错)
    if file.name.endswith('.csv'):
        try:
            df = pd.read_csv(file, encoding='utf-8')
        except UnicodeDecodeError:
            file.seek(0) 
            try:
                df = pd.read_csv(file, encoding='gbk')
            except UnicodeDecodeError:
                file.seek(0)
                df = pd.read_csv(file, encoding='gb18030')
    else:
        df = pd.read_excel(file)

    # 规范化列名映射 (新增保列名状态)
    base_cols = {
        '城市': '城市',
        '进货方名称\n (匹配)': '医院名称',
        '25年院内月均销量': '25年月均',
        '全国分层': '全国分层',
        '签约量（盒数）\n错误的可修改标红': '集采量',
        '4月30日进度%': '集采完成比例',
        '医院列名政策调研动态更新': '保列名状态'  # 提取该列作为保列名状态
    }
    
    # 提取存在的列并重命名
    available_cols = {k: v for k, v in base_cols.items() if k in df.columns}
    df_base = df[list(available_cols.keys())].rename(columns=available_cols)

    # 处理首诊医院
    if '首诊医院' in df.columns:
        df_base['是否首诊医院'] = df['首诊医院'].apply(lambda x: '是' if pd.notna(x) and str(x).strip().upper() == 'Y' else '否')
    else:
        df_base['是否首诊医院'] = '否'

    # 拼接 3月 和 4月 数据为长表
    frames = []
    if '3月存销' in df.columns:
        df3 = df_base.copy()
        df3['月份'] = '3月'
        df3['当月存销'] = df['3月存销']
        frames.append(df3)
        
    if '4月存销' in df.columns:
        df4 = df_base.copy()
        df4['月份'] = '4月'
        df4['当月存销'] = df['4月存销']
        frames.append(df4)

    if not frames:
        return pd.DataFrame() # 如果没有匹配到数据返回空

    df_long = pd.concat(frames, ignore_index=True)

    # --- 数据计算与四舍五入 ---
    # 将数值列转换为数字，填补空值，并进行四舍五入取整
    for col in ['当月存销', '25年月均', '集采量']:
        if col in df_long.columns:
            df_long[col] = pd.to_numeric(df_long[col], errors='coerce').fillna(0).round().astype(int)

    # 系统自动计算：当月存销占比 = 当月存销 / 25年月均 (避免除以0报错)
    df_long['当月存销占比_数值'] = np.where(
        df_long['25年月均'] > 0, 
        df_long['当月存销'] / df_long['25年月均'], 
        0
    )

    # 核心判断逻辑
    def determine_status(row):
        ratio = row['当月存销占比_数值']
        sales = row['当月存销']
        policy = str(row.get('保列名状态', ''))
        
        if sales <= 0:
            if '一刀切' in policy:
                return '红灯医院'
            elif '视带量完成进度' in policy:
                return '黄灯医院'
            else:
                return '红黄灯(其他)'
        else:
            if ratio >= 0.5:
                return '无限制'
            else:
                return '按比例'

    df_long['看板分类'] = df_long.apply(determine_status, axis=1)

    # --- 百分比格式化（四舍五入为整数百分比，如32.3% -> 32%） ---
    df_long['当月存销占比'] = df_long['当月存销占比_数值'].apply(lambda x: f"{x:.0%}")
    
    if '集采完成比例' in df_long.columns:
        # 将原表的集采完成度转为数字并格式化
        df_long['集采完成比例'] = pd.to_numeric(df_long['集采完成比例'], errors='coerce').fillna(0)
        df_long['集采完成比例'] = df_long['集采完成比例'].apply(lambda x: f"{x:.0%}")

    # 筛选并返回最终展示的列 (加入保列名状态)
    final_cols = [
        '城市', '月份', '看板分类', '医院名称', '保列名状态', '25年月均', '全国分层', 
        '当月存销', '当月存销占比', '集采量', '集采完成比例', '是否首诊医院'
    ]
    # 只保留实际存在的列
    final_cols = [c for c in final_cols if c in df_long.columns]
    
    return df_long[final_cols]


# 3. 侧边栏：文件上传与筛选
st.sidebar.header("📁 1. 上传数据")
uploaded_file = st.sidebar.file_uploader("请上传进销存管理表 (CSV/Excel)", type=["csv", "xlsx"])

if uploaded_file is not None:
    try:
        df = process_data(uploaded_file)
        
        if df.empty:
            st.error("数据解析失败，请确保上传的表格包含对应列名。")
        else:
            st.sidebar.header("🔍 2. 数据筛选")
            
            # 动态生成筛选器列表
            cities = df['城市'].dropna().unique().tolist()
            months = df['月份'].dropna().unique().tolist()
            statuses = df['看板分类'].dropna().unique().tolist()
            
            selected_cities = st.sidebar.multiselect("📍 选择城市", cities, default=cities)
            selected_months = st.sidebar.multiselect("📅 选择月份", months, default=months)
            selected_statuses = st.sidebar.multiselect("🚥 选择医院状态", statuses, default=statuses)
            
            # 根据筛选条件过滤数据
            filtered_df = df[
                (df['城市'].isin(selected_cities)) &
                (df['月份'].isin(selected_months)) &
                (df['看板分类'].isin(selected_statuses))
            ]
            
            # 4. 主界面：核心指标卡片
            st.subheader("📊 核心数据概览")
            col1, col2, col3, col4 = st.columns(4)
            col1.metric("当前筛选医院总数", f"{len(filtered_df)} 家")
            col2.metric("🟢 无限制医院", f"{len(filtered_df[filtered_df['看板分类'] == '无限制'])} 家")
            col3.metric("🟡 黄灯医院", f"{len(filtered_df[filtered_df['看板分类'] == '黄灯医院'])} 家")
            col4.metric("🔴 红灯医院", f"{len(filtered_df[filtered_df['看板分类'] == '红灯医院'])} 家")

            # 5. 主界面：明细数据表（带颜色高亮）
            st.subheader("📋 医院进销存明细看板")
            
            # 定义颜色高亮函数
            def color_status(val):
                if val == '红灯医院':
                    return 'background-color: #ffcccc; color: #cc0000; font-weight: bold;'
                elif val == '黄灯医院':
                    return 'background-color: #fff2cc; color: #b38600; font-weight: bold;'
                elif val == '无限制':
                    return 'background-color: #d9ead3; color: #274e13;'
                elif val == '按比例':
                    return 'background-color: #c9daf8; color: #1155cc;'
                return ''
            
            # 应用样式并展示 DataFrame
            styled_df = filtered_df.style.map(color_status, subset=['看板分类'])
            
            st.dataframe(styled_df, use_container_width=True, height=500)
            
            # 下载过滤后的数据
            csv_to_download = filtered_df.to_csv(index=False).encode('utf-8-sig')
            st.download_button(
                label="📥 下载当前看板数据",
                data=csv_to_download,
                file_name='看板筛选数据.csv',
                mime='text/csv',
            )

    except Exception as e:
        st.error(f"处理文件时出现错误: {e}")

else:
    st.info("👈 请先在左侧菜单栏上传您的数据表。")