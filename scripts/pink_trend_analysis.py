import json
import math
import re
from pathlib import Path

import numpy as np
import pandas as pd


INPUT = Path("/Users/xue/Desktop/PINK产品框架.xlsx")
OUT_DIR = Path("/Users/xue/Documents/维密商品/outputs/pink_trend_analysis")
HTML_OUT = OUT_DIR / "VS_PINK_SKU趋势策略图表.html"
CSV_OUT = OUT_DIR / "爆款元素洞察表.csv"
CLEAN_OUT = OUT_DIR / "清洗后SKU明细.csv"
COLOR_MAP_OUT = OUT_DIR / "色彩归类表.csv"
RANKING_OUT = OUT_DIR / "元素爆发率排名.csv"
TREND_RULES_OUT = OUT_DIR / "潮流权重公式表.csv"


DIMENSIONS = [
    ("颜色", "颜色一级分类"),
    ("颜色", "颜色二级分类"),
    ("工艺", "工艺一级分类"),
    ("工艺", "工艺二级分类"),
    ("印花", "印花一级分类"),
    ("印花", "印花二级分类"),
    ("印花", "印花三级分类"),
]


TREND_RULES = [
    ("基础分", "所有 SKU", 42, "给基础款一个中性起点。42 分低于中潮流阈值 50，意味着没有任何趋势符号时不应被误判为趋势款。"),
    ("颜色贡献", "颜色一级=粉色/红色/蓝色/紫色", 16, "PINK 品牌主视觉、Y2K 亮色和社媒传播色，给最高一级色加分。"),
    ("颜色贡献", "颜色一级=绿色/黄色/花色", 10, "季节情绪色和视觉活跃色，趋势感强但品牌稳定性略低于粉红蓝紫。"),
    ("颜色贡献", "颜色一级=灰色/白色/棕色", 4, "可穿基础色或 Clean Fit 友好色，给轻趋势/搭配价值加分。"),
    ("基础款扣分", "颜色一级=黑色/裸色", -6, "常青商业色，销售可强但潮流表达弱，避免被销量带高趋势分。"),
    ("颜色贡献", "颜色二级含亮/糖果/甜美/日落/玫瑰/蔷薇/辣椒/珊瑚/香芋/梦幻", 12, "二级色名带明确情绪、甜美、Y2K 或高识别色彩信号。"),
    ("基础款扣分", "颜色二级含纯黑/纯裸/米白/纯白/麻灰/海军/藏青", -5, "基础、制服或常青色名，趋势符号弱。"),
    ("工艺贡献", "工艺含 logoband/logo", 18, "Logo 织带是 PINK 运动与校园感的强识别资产。"),
    ("工艺贡献", "工艺含金银丝/镶钻/烫银/丝绒/植绒", 14, "闪感、触感、派对感或 Y2K 装饰工艺，具备强趋势符号。"),
    ("工艺贡献", "工艺含蕾丝/刺绣", 8, "女性化和季节装饰工艺，趋势感中等。"),
    ("工艺贡献", "工艺含无钢圈/假两件", 8, "舒适美学和可外穿/运动混搭结构，适配 Sporty Chic。"),
    ("基础款扣分", "工艺一级=光面 且 工艺二级=/", -6, "基础光面缺少趋势表达，作为商业底盘而非潮流驱动。"),
    ("印花贡献", "印花含字母/底围logo/老花", 18, "Logo/字母系统是高识别品牌符号，传播效率高。"),
    ("印花贡献", "印花含樱桃/爱心/星星/蝴蝶/波点/格纹/动物纹/豹纹", 14, "Y2K、少女感和社媒图形符号，趋势强。"),
    ("印花贡献", "印花含花/雏菊/碎花/玫瑰/水果/草莓", 10, "季节性印花和甜美元素，趋势中高。"),
    ("基础款扣分", "印花一级=纯色", -5, "纯色更偏商业基础盘，除非颜色/工艺提供趋势信号。"),
    ("明亮饱和贡献", "明亮度=亮色", 8, "亮色提升视觉传播和上新识别。"),
    ("明亮饱和贡献", "饱和度=浅色", 4, "浅色契合甜美、Clean Fit 和春夏轻盈感。"),
    ("基础款扣分", "饱和度=深色 且 颜色一级=黑色/裸色/棕色", -4, "深基础色更偏稳定商业盘，趋势表达降低。"),
]


def clean_token(value, fallback="/"):
    if pd.isna(value):
        return fallback
    text = str(value).strip()
    if not text or text.lower() == "nan":
        return fallback
    return text


def mode_nonempty(series, fallback="/"):
    values = [clean_token(v) for v in series if clean_token(v) != "/"]
    if not values:
        return fallback
    return pd.Series(values).mode().iloc[0]


def derive_style_id(merch_id):
    text = clean_token(merch_id, "")
    match = re.match(r"^(\d{8})(.+)$", text)
    return match.group(1) if match else text[:8]


def derive_color_code(row):
    current = clean_token(row.get("色号"), "")
    if current:
        return current
    text = clean_token(row.get("Merch ID"), "")
    match = re.match(r"^\d{8}(.+)$", text)
    return match.group(1) if match else "/"


def lifecycle_score(level):
    return {"C": 0, "/": 0.6, "B": 1, "A": 2, "S": 3}.get(clean_token(level), 0.6)


def lifecycle_name(level):
    return {
        "S": "S 成长期/稳定增长",
        "A": "A 高销售但下滑",
        "B": "B 爆发后下滑",
        "C": "C 无产品周期",
        "/": "未标注周期",
    }.get(clean_token(level), "未标注周期")


def timeliness_score(level):
    return {"C": 1, "B": 2, "A": 3, "S": 4, "/": 0}.get(clean_token(level), 0)


def trend_score_parts(row):
    primary = clean_token(row["颜色一级分类"])
    secondary = clean_token(row["颜色二级分类"])
    craft1 = clean_token(row["工艺一级分类"])
    craft2 = clean_token(row["工艺二级分类"])
    print1 = clean_token(row["印花一级分类"])
    print2 = clean_token(row["印花二级分类"])
    print3 = clean_token(row["印花三级分类"])
    saturation = clean_token(row["饱和度"])
    brightness = clean_token(row["明亮度"])

    score = 42
    parts = {"基础分": 42, "颜色": 0, "工艺": 0, "印花": 0, "明亮饱和": 0, "基础款扣分": 0}

    if primary in {"粉色", "红色", "蓝色", "紫色"}:
        score += 16
        parts["颜色"] += 16
    elif primary in {"绿色", "黄色", "花色"}:
        score += 10
        parts["颜色"] += 10
    elif primary in {"灰色", "白色", "棕色"}:
        score += 4
        parts["颜色"] += 4
    elif primary in {"黑色", "裸色"}:
        score -= 6
        parts["基础款扣分"] -= 6

    if any(k in secondary for k in ["亮", "糖果", "甜美", "日落", "玫瑰", "蔷薇", "辣椒", "珊瑚", "香芋", "梦幻"]):
        score += 12
        parts["颜色"] += 12
    if any(k in secondary for k in ["纯黑", "纯裸", "米白", "纯白", "麻灰", "海军", "藏青"]):
        score -= 5
        parts["基础款扣分"] -= 5

    craft_combo = f"{craft1}/{craft2}".lower()
    if "logoband" in craft_combo or "logo" in craft_combo:
        score += 18
        parts["工艺"] += 18
    if any(k in craft_combo for k in ["金银丝", "镶钻", "烫银", "丝绒", "植绒"]):
        score += 14
        parts["工艺"] += 14
    if "蕾丝" in craft_combo or "刺绣" in craft_combo:
        score += 8
        parts["工艺"] += 8
    if "无钢圈" in craft_combo or "假两件" in craft_combo:
        score += 8
        parts["工艺"] += 8
    if craft1 == "光面" and craft2 == "/":
        score -= 6
        parts["基础款扣分"] -= 6

    print_combo = f"{print1}/{print2}/{print3}"
    if any(k in print_combo for k in ["字母", "底围logo", "老花"]):
        score += 18
        parts["印花"] += 18
    if any(k in print_combo for k in ["樱桃", "爱心", "星星", "蝴蝶", "波点", "格纹", "动物纹", "豹纹"]):
        score += 14
        parts["印花"] += 14
    if any(k in print_combo for k in ["花", "雏菊", "碎花", "玫瑰", "水果", "草莓"]):
        score += 10
        parts["印花"] += 10
    if print1 == "纯色":
        score -= 5
        parts["基础款扣分"] -= 5

    if brightness == "亮色":
        score += 8
        parts["明亮饱和"] += 8
    if saturation == "浅色":
        score += 4
        parts["明亮饱和"] += 4
    if saturation == "深色" and primary in {"黑色", "裸色", "棕色"}:
        score -= 4
        parts["基础款扣分"] -= 4

    final = int(max(0, min(100, score)))
    return final, parts


def trend_score(row):
    return trend_score_parts(row)[0]


def trend_part_value(row, key):
    return trend_score_parts(row)[1][key]


def trend_score_explain(row):
    score, parts = trend_score_parts(row)
    return "；".join([f"{k}{v:+d}" if k != "基础分" else f"{k}{v}" for k, v in parts.items() if v != 0 or k == "基础分"]) + f"；封顶/保底后={score}"


def score_band(score):
    if score >= 80:
        return "高潮流 80-100"
    if score >= 50:
        return "中潮流 50-79"
    return "常青低潮流 0-49"


def pct(value):
    if pd.isna(value):
        return "0.0%"
    return f"{value * 100:.1f}%"


def make_json_ready(frame):
    safe = frame.replace({np.nan: None})
    rows = []
    for rec in safe.to_dict(orient="records"):
        rows.append({k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in rec.items()})
    return rows


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    raw = pd.read_excel(INPUT, sheet_name="颜色聚类").loc[:, :"销售额"].copy()
    raw.columns = [str(c).strip() for c in raw.columns]

    df = raw.copy()
    df["Style ID Clean"] = df.apply(
        lambda r: str(int(r["Style ID"])) if pd.notna(r["Style ID"]) else derive_style_id(r["Merch ID"]),
        axis=1,
    )
    df["色号 Clean"] = df.apply(derive_color_code, axis=1)
    df["SKU Key"] = df["Style ID Clean"].astype(str) + "-" + df["色号 Clean"].astype(str)

    for col in [
        "Pillar",
        "Color",
        "颜色一级分类",
        "颜色二级分类",
        "工艺一级分类",
        "工艺二级分类",
        "印花一级分类",
        "印花二级分类",
        "印花三级分类",
        "饱和度",
        "明亮度",
        "时效等级",
        "产品生命周期等级",
    ]:
        df[col] = df[col].map(clean_token)

    agg = (
        df.groupby("SKU Key", dropna=False)
        .agg(
            Merch_ID=("Merch ID", mode_nonempty),
            Style_ID=("Style ID Clean", mode_nonempty),
            色号=("色号 Clean", mode_nonempty),
            Pillar=("Pillar", mode_nonempty),
            Color=("Color", mode_nonempty),
            颜色一级分类=("颜色一级分类", mode_nonempty),
            颜色二级分类=("颜色二级分类", mode_nonempty),
            工艺一级分类=("工艺一级分类", mode_nonempty),
            工艺二级分类=("工艺二级分类", mode_nonempty),
            印花一级分类=("印花一级分类", mode_nonempty),
            印花二级分类=("印花二级分类", mode_nonempty),
            印花三级分类=("印花三级分类", mode_nonempty),
            饱和度=("饱和度", mode_nonempty),
            明亮度=("明亮度", mode_nonempty),
            时效等级=("时效等级", mode_nonempty),
            产品生命周期等级=("产品生命周期等级", mode_nonempty),
            销售额=("销售额", "sum"),
            原始行数=("Merch ID", "size"),
        )
        .reset_index()
    )

    agg["生命周期分"] = agg["产品生命周期等级"].map(lifecycle_score)
    agg["生命周期标签"] = agg["产品生命周期等级"].map(lifecycle_name)
    agg["时效分"] = agg["时效等级"].map(timeliness_score)
    agg["潮流度权重"] = agg.apply(trend_score, axis=1)
    for part_col, part_key in [
        ("潮流基础分", "基础分"),
        ("颜色贡献", "颜色"),
        ("工艺贡献", "工艺"),
        ("印花贡献", "印花"),
        ("明亮饱和贡献", "明亮饱和"),
        ("基础款扣分", "基础款扣分"),
    ]:
        agg[part_col] = agg.apply(lambda r, k=part_key: trend_part_value(r, k), axis=1)
    agg["潮流度计算"] = agg.apply(trend_score_explain, axis=1)
    agg["潮流分层"] = agg["潮流度权重"].map(score_band)
    agg["销售额_万元"] = agg["销售额"] / 10000

    sales_q80 = agg["销售额"].quantile(0.8)
    agg["强爆发SKU"] = agg["时效等级"].isin(["S", "A"])
    agg["爆款SKU"] = agg["强爆发SKU"]
    overall_hot_rate = agg["强爆发SKU"].mean()

    color_map = (
        agg.groupby(["色号", "颜色一级分类", "颜色二级分类"], dropna=False)
        .agg(SKU数=("SKU Key", "count"), 销售额=("销售额", "sum"))
        .reset_index()
        .sort_values(["SKU数", "销售额"], ascending=[False, False])
    )

    element_rows = []
    for dim, col in DIMENSIONS:
        exploded = agg[
            [
                "SKU Key",
                "强爆发SKU",
                "销售额",
                "潮流度权重",
                "颜色贡献",
                "工艺贡献",
                "印花贡献",
                "明亮饱和贡献",
                "基础款扣分",
                "生命周期分",
                "时效分",
                col,
            ]
        ].copy()
        exploded[col] = exploded[col].fillna("/").astype(str)
        exploded = exploded.assign(元素=exploded[col].str.split("/")).explode("元素")
        exploded["元素"] = exploded["元素"].map(clean_token)
        exploded = exploded[exploded["元素"] != "/"]
        for element, g in exploded.groupby("元素"):
            full_count = int(g["SKU Key"].nunique())
            hot_count = int(g.loc[g["强爆发SKU"], "SKU Key"].nunique())
            unique_skus = g.drop_duplicates("SKU Key")
            element_rows.append(
                {
                    "维度": dim,
                    "字段": col,
                    "元素": element,
                    "全量SKU出现次数": full_count,
                    "全量频率": full_count / len(agg),
                    "强爆发SKU出现次数": hot_count,
                    "强爆发内占比": hot_count / max(1, agg["强爆发SKU"].sum()),
                    "元素爆发率": hot_count / full_count if full_count else 0,
                    "销售额": float(unique_skus["销售额"].sum()),
                    "平均潮流度权重": float(unique_skus["潮流度权重"].mean()),
                    "平均颜色贡献": float(unique_skus["颜色贡献"].mean()),
                    "平均工艺贡献": float(unique_skus["工艺贡献"].mean()),
                    "平均印花贡献": float(unique_skus["印花贡献"].mean()),
                    "平均明亮饱和贡献": float(unique_skus["明亮饱和贡献"].mean()),
                    "平均基础款扣分": float(unique_skus["基础款扣分"].mean()),
                    "平均生命周期分": float(unique_skus["生命周期分"].mean()),
                    "平均时效分": float(unique_skus["时效分"].mean()),
                }
            )
    elements = pd.DataFrame(element_rows)
    max_sales_log = np.log1p(elements["销售额"]).max()
    max_count_sqrt = np.sqrt(elements["全量SKU出现次数"]).max()
    elements["爆发率排名"] = elements.sort_values(
        ["元素爆发率", "强爆发SKU出现次数", "销售额", "平均时效分"],
        ascending=[False, False, False, False],
    ).reset_index().reset_index().set_index("index")["level_0"] + 1
    elements["爆发指数"] = elements["元素爆发率"] * 100
    elements["周期指数"] = (elements["平均生命周期分"] / 3 * 100).clip(0, 100)
    elements["销售规模指数"] = (np.log1p(elements["销售额"]) / max_sales_log * 100).fillna(0)
    elements["潮流指数"] = elements["平均潮流度权重"].clip(0, 100)
    elements["样本置信指数"] = (np.sqrt(elements["全量SKU出现次数"]) / max_count_sqrt * 100).fillna(0)
    elements["开发优先级分"] = (
        0.30 * elements["爆发指数"]
        + 0.20 * elements["周期指数"]
        + 0.20 * elements["销售规模指数"]
        + 0.20 * elements["潮流指数"]
        + 0.10 * elements["样本置信指数"]
    )

    def development_action(score):
        if score >= 75:
            return "主推放大"
        if score >= 65:
            return "重点测试"
        if score >= 50:
            return "小单快反"
        return "控量观察"

    def business_quadrant(row):
        long_cycle = row["平均生命周期分"] >= 1.5
        high_burst = row["平均时效分"] >= 2.5
        if long_cycle and high_burst:
            return "周期长-爆发强"
        if not long_cycle and high_burst:
            return "周期短-爆发强"
        if long_cycle and not high_burst:
            return "周期长-爆发弱"
        return "周期短-爆发弱"

    elements["开发动作"] = elements["开发优先级分"].map(development_action)
    elements["经营象限"] = elements.apply(business_quadrant, axis=1)
    freq_threshold = max(0.05, elements["全量频率"].quantile(0.75))
    hit_threshold = overall_hot_rate

    def insight_type(row):
        if row["全量频率"] >= freq_threshold and row["元素爆发率"] >= hit_threshold:
            return "高频率-高爆发率：现金牛/灵魂元素"
        if row["全量频率"] < freq_threshold and row["元素爆发率"] >= hit_threshold:
            return "低频率-高爆发率：潜在爆发点"
        if row["全量频率"] >= freq_threshold:
            return "高频基础：规模盘"
        return "长尾观察"

    elements["洞察类型"] = elements.apply(insight_type, axis=1)
    insight_rank = {
        "高频率-高爆发率：现金牛/灵魂元素": 0,
        "低频率-高爆发率：潜在爆发点": 1,
        "高频基础：规模盘": 2,
        "长尾观察": 3,
    }
    elements["洞察排序"] = elements["洞察类型"].map(insight_rank).fillna(9)
    elements = elements.sort_values(
        ["洞察排序", "元素爆发率", "全量SKU出现次数", "平均时效分"],
        ascending=[True, False, False, False],
    )

    agg.to_csv(CLEAN_OUT, index=False, encoding="utf-8-sig")
    color_map.to_csv(COLOR_MAP_OUT, index=False, encoding="utf-8-sig")
    elements.drop(columns=["洞察排序"]).to_csv(CSV_OUT, index=False, encoding="utf-8-sig")
    elements.drop(columns=["洞察排序"]).sort_values("爆发率排名").to_csv(RANKING_OUT, index=False, encoding="utf-8-sig")
    pd.DataFrame(TREND_RULES, columns=["模块", "触发条件", "分值", "权重逻辑"]).to_csv(TREND_RULES_OUT, index=False, encoding="utf-8-sig")

    top_elements = elements[
        elements["洞察类型"].isin(["高频率-高爆发率：现金牛/灵魂元素", "低频率-高爆发率：潜在爆发点"])
    ].copy()
    if top_elements.empty:
        top_elements = elements.head(20).copy()

    model_b = elements.copy()
    model_b["出现频率百分比"] = model_b["全量频率"] * 100
    model_b["元素爆发率百分比"] = model_b["元素爆发率"] * 100
    model_b["销售额_万元"] = model_b["销售额"] / 10000

    summary = {
        "sku_count": int(len(agg)),
        "style_count": int(agg["Style_ID"].nunique()),
        "sales_sum_wan": round(float(agg["销售额"].sum() / 10000), 1),
        "q80_wan": round(float(sales_q80 / 10000), 1),
        "hot_count": int(agg["强爆发SKU"].sum()),
        "overall_hot_rate": pct(overall_hot_rate),
        "freq_threshold": pct(freq_threshold),
        "hit_threshold": pct(hit_threshold),
    }

    table_rows = []
    for _, row in top_elements.head(40).iterrows():
        table_rows.append(
            f"<tr><td>{row['洞察类型']}</td><td>{row['维度']}</td><td>{row['字段']}</td><td>{row['元素']}</td>"
            f"<td>{int(row['全量SKU出现次数'])}</td><td>{pct(row['全量频率'])}</td>"
            f"<td>{int(row['强爆发SKU出现次数'])}</td><td>{pct(row['元素爆发率'])}</td>"
            f"<td>{row['平均潮流度权重']:.1f}</td></tr>"
        )
    ranking_rows = []
    for _, row in elements.sort_values("爆发率排名").head(50).iterrows():
        ranking_rows.append(
            f"<tr><td>{int(row['爆发率排名'])}</td><td>{row['维度']}</td><td>{row['字段']}</td><td>{row['元素']}</td>"
            f"<td>{int(row['强爆发SKU出现次数'])}/{int(row['全量SKU出现次数'])}</td><td>{pct(row['元素爆发率'])}</td>"
            f"<td>{row['平均时效分']:.2f}</td><td>{row['平均生命周期分']:.2f}</td><td>{row['销售额']/10000:.1f}</td>"
            f"<td>{row['开发优先级分']:.1f}</td><td>{row['开发动作']}</td></tr>"
        )
    rule_rows = []
    for module, condition, value, logic in TREND_RULES:
        rule_rows.append(f"<tr><td>{module}</td><td>{condition}</td><td>{value:+d}</td><td>{logic}</td></tr>")

    html = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>VS PINK SKU 趋势策略图表</title>
  <script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
  <style>
    :root {{
      --pink:#ff4f93; --ink:#1e1f24; --muted:#6a6f7a; --line:#e5e7ef;
      --blue:#3b82f6; --green:#15a46b; --amber:#f59e0b; --red:#ef4444;
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", sans-serif; color: var(--ink); background:#fafafb; }}
    header {{ padding: 28px 36px 18px; background: #fff; border-bottom: 1px solid var(--line); }}
    h1 {{ margin: 0; font-size: 28px; letter-spacing: 0; }}
    h2 {{ font-size: 18px; margin: 28px 0 12px; }}
    p {{ color: var(--muted); line-height: 1.6; }}
    .kpis {{ display:grid; grid-template-columns: repeat(6, minmax(130px, 1fr)); gap: 12px; margin-top: 18px; }}
    .kpi, .panel {{ background:#fff; border:1px solid var(--line); border-radius:8px; }}
    .kpi {{ padding: 14px 16px; }}
    .kpi b {{ display:block; font-size:20px; margin-top:5px; }}
    main {{ padding: 22px 36px 40px; }}
    .filters {{ display:flex; gap:14px; align-items:end; flex-wrap:wrap; padding:16px; margin-bottom:16px; }}
    label {{ font-size:12px; color:var(--muted); display:block; margin-bottom:6px; }}
    select {{ min-width:180px; height:36px; border:1px solid var(--line); border-radius:6px; background:white; padding:0 10px; }}
    .grid {{ display:grid; grid-template-columns: 1fr 1fr; gap:16px; }}
    .chart {{ height: 560px; }}
    .note {{ font-size:13px; color:var(--muted); margin: 10px 0 0; }}
    .plain {{ background:#fff7fb; border-color:#ffd0e2; padding:16px; margin-bottom:16px; }}
    .plain b {{ color:#c2185b; }}
    table {{ width:100%; border-collapse:collapse; background:#fff; border:1px solid var(--line); border-radius:8px; overflow:hidden; }}
    th, td {{ padding:10px 12px; border-bottom:1px solid var(--line); text-align:left; font-size:13px; }}
    th {{ background:#f3f4f8; color:#3c414b; position:sticky; top:0; }}
    .table-wrap {{ max-height: 540px; overflow:auto; border-radius:8px; }}
    .logic {{ display:grid; grid-template-columns: repeat(3, 1fr); gap:14px; }}
    .logic .panel {{ padding:16px; }}
    .logic b {{ display:block; margin-bottom:8px; }}
    @media (max-width: 1100px) {{ .grid, .logic {{ grid-template-columns:1fr; }} .kpis {{ grid-template-columns: repeat(2, 1fr); }} }}
  </style>
</head>
<body>
<header>
  <h1>VS PINK SKU 趋势策略图表</h1>
  <p>这份报告只回答三个朴素问题：以前哪些元素容易卖爆？哪些元素能卖得久？下一季哪些元素值得多做、少做或先小单测试？</p>
  <div class="kpis">
    <div class="kpi">清洗后 SKU<b>{summary['sku_count']}</b></div>
    <div class="kpi">Style 数<b>{summary['style_count']}</b></div>
    <div class="kpi">销售额合计<b>{summary['sales_sum_wan']} 万</b></div>
    <div class="kpi">销售前20%参考<b>{summary['q80_wan']} 万</b></div>
    <div class="kpi">强爆发 SKU<b>{summary['hot_count']}</b></div>
    <div class="kpi">全局爆发率<b>{summary['overall_hot_rate']}</b></div>
  </div>
</header>
<main>
  <section class="panel plain">
    <b>先看这里</b>
    <p>把每个颜色、工艺、印花都当成一个“元素”。如果一个元素经常出现在时效 S/A 的 SKU 里，说明它更容易快速爆发；如果它同时生命周期也高，说明它不只是短期热闹，而是更可能持续卖。气泡越大，代表历史销售盘子越大。</p>
    <p>简单理解：粉色点是“爆得快”的 SKU；右上角是“又能爆、又能卖得久”的好位置；开发优先级分越高，下一季越值得投入更多款量和资源。</p>
  </section>

  <section class="panel filters">
    <div><label>颜色一级分类</label><select id="colorFilter"></select></div>
    <div><label>颜色二级分类</label><select id="color2Filter"></select></div>
    <div><label>工艺一级分类</label><select id="craftFilter"></select></div>
    <div><label>工艺二级分类</label><select id="craft2Filter"></select></div>
    <div><label>印花一级分类</label><select id="printFilter"></select></div>
    <div><label>印花二级分类</label><select id="print2Filter"></select></div>
    <div><label>印花三级分类</label><select id="print3Filter"></select></div>
    <div><label>图表口径</label><select id="hotFilter"><option value="all">全部 SKU/元素</option><option value="hot">只看强爆发 SKU/元素</option></select></div>
  </section>

  <section class="grid">
    <div class="panel"><div id="modelA" class="chart"></div><p class="note"><b>这张图看单个 SKU。</b> 越靠右，说明生命周期越好；越靠上，说明设计越“潮”；气泡越大，说明卖得越多。粉色点代表它曾经爆发快。最理想的是右上角的大粉点：设计新、卖得快、还能撑周期。</p></div>
    <div class="panel"><div id="modelB" class="chart"></div><p class="note"><b>这张图看元素。</b> 比如“粉色”“logoband”“格纹”各自是一个点。越靠上，说明这个元素越容易快速起量；越靠右，说明它更能卖得久；气泡越大，说明这个元素过去贡献的销售越大。右上角优先做，左上角适合快反测试，右下角适合做基础款，左下角要谨慎。</p></div>
  </section>

  <h2>爆发元素洞察表</h2>
  <p class="note">这里先挑出最值得注意的元素：一种是“出现很多、也经常爆”的成熟元素，另一种是“出现不多、但一出现就容易爆”的潜力元素。</p>
  <div class="table-wrap">
    <table>
      <thead><tr><th>洞察类型</th><th>维度</th><th>字段</th><th>元素</th><th>全量出现</th><th>全量频率</th><th>强爆发出现</th><th>元素爆发率</th><th>平均潮流度</th></tr></thead>
      <tbody>{''.join(table_rows)}</tbody>
    </table>
  </div>

  <h2>全元素爆发率排名</h2>
  <p class="note">爆发率就是一句话：这个元素一共出现了多少次，其中有多少次出现在“爆得快”的 SKU 里。比如 10 个用了这个元素，其中 4 个是时效 S/A，那么爆发率就是 40%。</p>
  <div class="table-wrap">
    <table>
      <thead><tr><th>排名</th><th>维度</th><th>字段</th><th>元素</th><th>计算</th><th>爆发率</th><th>平均时效</th><th>平均周期</th><th>销售额(万)</th><th>开发优先级</th><th>动作</th></tr></thead>
      <tbody>{''.join(ranking_rows)}</tbody>
    </table>
  </div>

  <h2>潮流度评分基准与证明</h2>
  <p class="note">潮流度可以理解成“这个设计看起来有多像 PINK 下一季该推的新鲜东西”。基础分 42 代表普通基础款的起点；有明显 PINK 感、Y2K 感、运动感、亮色、Logo、闪感、爱心樱桃波点等，就往上加分；如果是纯黑、裸色、基础光面、纯色这类长期常青但不够新鲜的元素，就会扣一点分。</p>
  <div class="table-wrap">
    <table>
      <thead><tr><th>模块</th><th>触发条件</th><th>分值</th><th>权重逻辑</th></tr></thead>
      <tbody>{''.join(rule_rows)}</tbody>
    </table>
  </div>
  <section class=”logic”>
    <div class=”panel”><b>80-100：很潮，适合做重点视觉</b><p>通常是亮粉、亮蓝、Logo band、金银丝、镶钻、字母老花、爱心、樱桃、波点这类一眼能看出 PINK 感的元素。</p></div>
    <div class=”panel”><b>50-79：有趋势感，适合做主系列补充</b><p>比如季节色、蕾丝、刺绣、花卉、格纹。它们不会都成为大爆款，但能让货盘更丰富。</p></div>
    <div class=”panel”><b>0-49：基础常青，适合保底销售</b><p>比如黑色、裸色、纯白、基础光面。它们可能卖得稳定，但不一定代表”潮”。</p></div>
  </section>

  <h2>评分标准解读：每项分值凭什么这么定</h2>
  <p class=”note”>每个分值都不是随便拍的，背后有明确的业务逻辑。核心原则是：<b>品牌资产 > 趋势符号 > 季节补充 > 商业常青</b>。分数不是绝对真理，而是根据 PINK 品牌定位、Z世代消费趋势和电商传播规律综合设的权重。</p>

  <section class=”logic”>
    <div class=”panel”><b>品牌资产类（加16-18分，最高档）</b>
    <p>粉色/红色/蓝色/紫色（+16）：PINK 品牌名就是”粉红”，粉红色系是品牌第一识别色，社媒拍照辨识度极高；红色有 Y2K 辣妹感，蓝紫有千禧年和运动基因。</p>
    <p>logoband/logo（+18）：Logo 织带是 PINK 运动校园感的最强资产，一眼就是”PINK 家的东西”，传播效率和生产识别成本最低。</p>
    <p>字母/底围logo/老花印花（+18）：和 logoband 同理，logo 系统是品牌溢价的核心载体，消费者愿意为带 logo 的东西多付钱。</p>
    </div>
    <div class=”panel”><b>趋势符号类（加8-14分，中高档）</b>
    <p>金银丝/镶钻/烫银/丝绒/植绒（+14）：闪感、派对感、Y2K 装饰工艺，和当下”出门要能拍照”的需求高度吻合，且这些工艺自带”贵感”。</p>
    <p>樱桃/爱心/星星/蝴蝶/波点/格纹/豹纹印花（+14）：Y2K 和少女感的核心图形符号，Pinterest 和 TikTok 上搜索热度持续走高，传播效率仅次于 logo。</p>
    <p>花/雏菊/碎花/玫瑰/水果/草莓印花（+10）：季节性花卉和甜美元素，趋势中高但季节性明显，缺乏全年通用的稳定性。</p>
    <p>蕾丝/刺绣（+8）：女性化经典工艺，趋势中等但不容易过时，属于”好用但不出奇”。</p>
    <p>无钢圈/假两件（+8）：舒适美学 + 运动混搭（Sporty Chic）是后疫情时代的长期趋势，但不是强烈视觉信号。</p>
    <p>亮色（+8）：视觉冲击力强，提升上新识别度和点击率，但部分亮色受众面偏窄。</p>
    </div>
    <div class=”panel”><b>季节补充类（加4-10分，中低档）</b>
    <p>绿色/黄色/花色一级色（+10）：季节情绪色和视觉活跃色，有趋势感但品牌稳定性不如粉红蓝紫，属于”季度性好用”。</p>
    <p>灰色/白色/棕色一级色（+4）：基础好搭色，Clean Fit 和日常场景的友好色，但不会制造”一眼就想买”的冲动。</p>
    <p>浅色（+4）：契合甜美、春夏轻盈感和 Clean Fit 风格，是加分项但不是主力。</p>
    </div>
  </section>

  <section class=”logic”>
    <div class=”panel”><b>商业常青类（扣4-6分，惩罚项）</b>
    <p>黑色/裸色一级色（-6）：销售数据通常很强，但潮流表达弱。设置扣分的目的是<b>防止”卖得多”绑架”潮不潮”</b>——一个黑色基础款年销千万，但从潮流角度看它依然只是基础款。</p>
    <p>二级色名含纯黑/纯裸/米白/纯白/麻灰/海军/藏青（-5）：这些是制服色和基础常青色，和”新一季想穿的新鲜东西”无关。</p>
    <p>光面工艺且无二级工艺（-6）：基础光面是商业底盘，卖得稳但不传递任何趋势信号。</p>
    <p>纯色印花（-5）：缺乏印花维度的视觉表达，商业基础盘定位。</p>
    <p>深色 + 黑/裸/棕组合（-4）：深基础色的稳定商业盘，在潮流维度上不做贡献。</p>
    </div>
    <div class=”panel”><b>为什么基础分是42分</b>
    <p>如果基础分设 50，那么大部分普通款都在”中潮流”以上，区分度不够。如果设太低，元素再强也很难拉到高分段。42 分低于中潮流阈值 50，意味着<b>没有任何趋势符号时，一个基础款不会被误判为趋势款</b>。</p>
    <p>42 分 + 粉红色（16）= 58 分 → 刚进中潮流区间。</p>
    <p>42 + 粉红（16）+ logoband（18）+ 字母印花（18）= 94 分 → 接近满分，确实每一层都有 PINK 最强资产。</p>
    <p>这个设计确保了一个 SKU 必须有<b>至少一个较强的趋势信号</b>才能进入中高潮流带，而不是靠堆砌低分元素蒙混过关。</p>
    </div>
    <div class=”panel”><b>这个评分体系能做什么，不能做什么</b>
    <p><b>能做：</b>帮你快速判断一个 SKU 在趋势维度上”够不够新”，筛选出下一季值得继续投的元素，区分”卖得好的基础款”和”卖得好又有传播力的趋势款”。</p>
    <p><b>不能做：</b>不能替代销售预测，不能替代设计师的直觉判断，不能用来否决一个新元素（因为新元素没有历史数据）。</p>
    <p><b>打分逻辑不是一成不变的：</b>随着下一季的趋势变化、社交媒体的风向、品牌策略的调整，分值权重可以也应该迭代。这份评分体系是一个”活的框架”，不是圣经。</p>
    </div>
  </section>

  <p class=”note”>趋势逻辑的大白话版本：现在消费者一边要舒服、干净、好穿，一边也喜欢能拍照、能表达个性的亮色、Logo、运动感和 Y2K 小符号。所以我们不是只看”卖了多少”，也要看这个元素有没有继续做新故事的能力。</p>
  <p class="note">参考来源：
    <a href="https://business.pinterest.com/pinterest-predicts/" target="_blank">Pinterest Predicts</a> ·
    <a href="https://www.pantone.com/articles/fashion-color-trend-report/new-york-fashion-week-spring-summer-2026" target="_blank">Pantone NYFW SS26 Color Trend Report</a> ·
    <a href="https://ads.tiktok.com/business/en-US/trends-whats-next/" target="_blank">TikTok Next 2026</a> ·
    <a href="https://www.voguebusiness.com/story/fashion/5-womenswear-trend-predictions-for-spring-summer-2026" target="_blank">Vogue Business SS26 Womenswear</a>
  </p>

  <h2>产品开发公式</h2>
  <p class="note">这套公式的目的很简单：帮开发团队判断一个元素下一季该不该多做。它不会只奖励“卖得多”，也不会只奖励“看起来潮”，而是同时看五件事：爆得快不快、卖得久不久、历史销售大不大、够不够潮、样本够不够多。</p>
  <section class="logic">
    <div class="panel"><b>公式怎么想</b><p>爆得快最重要，占 30%；能卖得久、卖过多大盘、够不够潮，各占 20%；样本多不多占 10%，防止只凭一两个 SKU 就下大结论。</p></div>
    <div class="panel"><b>分数怎么用</b><p>75分以上可以主推放大；65-74分重点测试；50-64分小单快反；50分以下先控量观察。</p></div>
    <div class="panel"><b>落到开发动作</b><p>右上角且高分的元素做主线；左上角高分元素做限量或快反；右下角做稳定基础款；左下角少做或不做。</p></div>
  </section>

  <h2>下一季开发建议</h2>
  <section class="logic">
    <div class="panel"><b>多做：已经证明好用的元素</b><p>粉色、logoband、部分规则印花这类元素，历史上既有规模，也有爆发机会。下一季可以继续放在主线里，但要做新鲜变化，比如撞色、轻闪、运动边、套装化。</p></div>
    <div class="panel"><b>试做：看起来很有机会的元素</b><p>蔷薇粉、金银丝、假两件、logo 饰边、深灰色等适合小批量测试。它们不一定要大铺货，但值得做胶囊系列或快反款。</p></div>
    <div class="panel"><b>少做：只适合撑底盘的元素</b><p>黑色、裸色、基础光面可以继续保留，因为它们稳定好穿；但不要指望它们单独制造趋势声量。爱心、樱桃、波点等强视觉元素要看象限和优先级分，再决定放量。</p></div>
  </section>
</main>

<script>
const skuData = {json.dumps(make_json_ready(agg), ensure_ascii=False)};
const lifecycleTicks = {{0:'C 无周期', 0.6:'未标注', 1:'B 下滑', 2:'A 高销下滑', 3:'S 成长期'}};
const elementFields = [
  ['颜色', '颜色一级分类'],
  ['颜色', '颜色二级分类'],
  ['工艺', '工艺一级分类'],
  ['工艺', '工艺二级分类'],
  ['印花', '印花一级分类'],
  ['印花', '印花二级分类'],
  ['印花', '印花三级分类']
];

function uniqueValues(data, key) {{
  const allElements = new Set();
  data.forEach(d => {{
    String(d[key] || '').split('/').map(v => v.trim()).filter(v => v && v !== '/' && v !== '全部').forEach(v => allElements.add(v));
  }});
  return ['全部'].concat([...allElements].sort());
}}

function fillSelect(id, values) {{
  const sel = document.getElementById(id);
  sel.innerHTML = values.map(v => `<option value="${{v}}">${{v}}</option>`).join('');
}}

fillSelect('colorFilter', uniqueValues(skuData, '颜色一级分类'));
fillSelect('color2Filter', uniqueValues(skuData, '颜色二级分类'));
fillSelect('craftFilter', uniqueValues(skuData, '工艺一级分类'));
fillSelect('craft2Filter', uniqueValues(skuData, '工艺二级分类'));
fillSelect('printFilter', uniqueValues(skuData, '印花一级分类'));
fillSelect('print2Filter', uniqueValues(skuData, '印花二级分类'));
fillSelect('print3Filter', uniqueValues(skuData, '印花三级分类'));

function fieldMatch(value, selected) {{
  if (selected === '全部') return true;
  return String(value || '').split('/').map(v => v.trim()).includes(selected);
}}

function filteredSku() {{
  const color = document.getElementById('colorFilter').value;
  const color2 = document.getElementById('color2Filter').value;
  const craft = document.getElementById('craftFilter').value;
  const craft2 = document.getElementById('craft2Filter').value;
  const print = document.getElementById('printFilter').value;
  const print2 = document.getElementById('print2Filter').value;
  const print3 = document.getElementById('print3Filter').value;
  const hot = document.getElementById('hotFilter').value;
  return skuData.filter(d =>
    fieldMatch(d['颜色一级分类'], color) &&
    fieldMatch(d['颜色二级分类'], color2) &&
    fieldMatch(d['工艺一级分类'], craft) &&
    fieldMatch(d['工艺二级分类'], craft2) &&
    fieldMatch(d['印花一级分类'], print) &&
    fieldMatch(d['印花二级分类'], print2) &&
    fieldMatch(d['印花三级分类'], print3) &&
    (hot === 'all' || d['强爆发SKU'])
  );
}}

function filteredElements() {{
  const rows = filteredSku();
  const groups = new Map();
  rows.forEach(sku => {{
    elementFields.forEach(([dim, field]) => {{
      String(sku[field] || '/').split('/').map(v => v.trim()).filter(v => v && v !== '/').forEach(element => {{
        const key = `${{dim}}|${{field}}|${{element}}`;
        if (!groups.has(key)) {{
          groups.set(key, {{维度:dim, 字段:field, 元素:element, skuKeys:new Set(), sales:0, lifecycle:0, timeliness:0, trend:0, color:0, craft:0, print:0, bright:0, baseDeduct:0, explosive:0}});
        }}
        const g = groups.get(key);
        if (!g.skuKeys.has(sku['SKU Key'])) {{
          g.skuKeys.add(sku['SKU Key']);
          g.sales += Number(sku['销售额'] || 0);
          g.lifecycle += Number(sku['生命周期分'] || 0);
          g.timeliness += Number(sku['时效分'] || 0);
          g.trend += Number(sku['潮流度权重'] || 0);
          g.color += Number(sku['颜色贡献'] || 0);
          g.craft += Number(sku['工艺贡献'] || 0);
          g.print += Number(sku['印花贡献'] || 0);
          g.bright += Number(sku['明亮饱和贡献'] || 0);
          g.baseDeduct += Number(sku['基础款扣分'] || 0);
          g.explosive += sku['强爆发SKU'] ? 1 : 0;
        }}
      }});
    }});
  }});
  const arr = [...groups.values()].map(g => {{
    const count = g.skuKeys.size || 1;
    return {{
      维度:g['维度'],
      字段:g['字段'],
      元素:g['元素'],
      SKU数:count,
      销售额:g.sales,
      销售额_万元:g.sales / 10000,
      平均生命周期分:g.lifecycle / count,
      平均时效分:g.timeliness / count,
      平均潮流度权重:g.trend / count,
      平均颜色贡献:g.color / count,
      平均工艺贡献:g.craft / count,
      平均印花贡献:g.print / count,
      平均明亮饱和贡献:g.bright / count,
      平均基础款扣分:g.baseDeduct / count,
      强爆发SKU出现次数:g.explosive,
      元素爆发率:g.explosive / count
    }};
  }});
  const maxSalesLog = Math.max(...arr.map(d => Math.log1p(d['销售额'])), 1);
  const maxCountSqrt = Math.max(...arr.map(d => Math.sqrt(d['SKU数'])), 1);
  arr.forEach(d => {{
    d['爆发指数'] = d['元素爆发率'] * 100;
    d['周期指数'] = Math.max(0, Math.min(100, d['平均生命周期分'] / 3 * 100));
    d['销售规模指数'] = Math.log1p(d['销售额']) / maxSalesLog * 100;
    d['潮流指数'] = Math.max(0, Math.min(100, d['平均潮流度权重']));
    d['样本置信指数'] = Math.sqrt(d['SKU数']) / maxCountSqrt * 100;
    d['开发优先级分'] = 0.30*d['爆发指数'] + 0.20*d['周期指数'] + 0.20*d['销售规模指数'] + 0.20*d['潮流指数'] + 0.10*d['样本置信指数'];
  }});
  return arr;
}}

function renderA() {{
  const rows = filteredSku();
  const trace = {{
    type:'scatter', mode:'markers',
    x: rows.map(d => d['生命周期分']),
    y: rows.map(d => d['潮流度权重']),
    text: rows.map(d => `${{d['SKU Key']}}<br>${{d['Color']}}<br>${{d['颜色一级分类']}} / ${{d['工艺一级分类']}} / ${{d['印花一级分类']}}<br>销售额：${{(d['销售额_万元']).toFixed(1)}}万<br>生命周期：${{d['产品生命周期等级']}}｜时效：${{d['时效等级']}}<br>潮流度：${{d['潮流度权重']}}<br>${{d['潮流度计算']}}`),
    hovertemplate:'%{{text}}<extra></extra>',
    marker:{{
      size: rows.map(d => Math.max(8, Math.sqrt(d['销售额_万元']) * 2.2)),
      color: rows.map(d => d['强爆发SKU'] ? '#ff4f93' : '#3b82f6'),
      opacity:0.72,
      line:{{width:1,color:'#fff'}}
    }}
  }};
  const layout = {{
    title:'模型 A：单个 SKU 好不好：卖得久吗？够潮吗？',
    margin:{{l:62,r:24,t:58,b:62}},
    xaxis:{{title:'产品生命周期', tickmode:'array', tickvals:[0,0.6,1,2,3], ticktext:['C','未标注','B','A','S'], range:[-0.25,3.25], zeroline:false}},
    yaxis:{{title:'潮流度权重', range:[0,105], zeroline:false}},
    shapes:[
      {{type:'line', x0:1.5, x1:1.5, y0:0, y1:105, line:{{color:'#d4d8e3', dash:'dot'}}}},
      {{type:'line', x0:-0.25, x1:3.25, y0:70, y1:70, line:{{color:'#d4d8e3', dash:'dot'}}}}
    ],
    annotations:[
      {{x:2.45,y:92,text:'又潮又能卖久',showarrow:false,font:{{color:'#15a46b'}}}},
      {{x:0.45,y:92,text:'看起来潮，但还要验证',showarrow:false,font:{{color:'#f59e0b'}}}},
      {{x:2.35,y:28,text:'不算潮，但能撑销售',showarrow:false,font:{{color:'#3b82f6'}}}},
      {{x:0.45,y:28,text:'先少做',showarrow:false,font:{{color:'#6a6f7a'}}}}
    ]
  }};
  Plotly.newPlot('modelA', [trace], layout, {{responsive:true, displayModeBar:true}});
}}

function renderB() {{
  const rows = filteredElements();
  const dims = ['颜色','工艺','印花'];
  const colors = {{'颜色':'#ff4f93','工艺':'#3b82f6','印花':'#15a46b'}};
  const traces = dims.map(dim => {{
    const r = rows.filter(d => d['维度'] === dim);
    return {{
      type:'scatter', mode:'markers', name:dim,
      x:r.map(d => d['平均生命周期分']),
      y:r.map(d => d['平均时效分']),
      text:r.map(d => `${{d['字段']}}：${{d['元素']}}<br>SKU数：${{d['SKU数']}}<br>销售额：${{d['销售额_万元'].toFixed(1)}}万<br>平均周期分：${{d['平均生命周期分'].toFixed(2)}}<br>平均时效分：${{d['平均时效分'].toFixed(2)}}<br>强爆发SKU：${{d['强爆发SKU出现次数']}}/${{d['SKU数']}}<br>元素爆发率：${{(d['元素爆发率'] * 100).toFixed(1)}}%<br>潮流拆分：颜色${{d['平均颜色贡献'].toFixed(1)}} / 工艺${{d['平均工艺贡献'].toFixed(1)}} / 印花${{d['平均印花贡献'].toFixed(1)}} / 明亮饱和${{d['平均明亮饱和贡献'].toFixed(1)}} / 扣分${{d['平均基础款扣分'].toFixed(1)}}<br>开发优先级分：${{d['开发优先级分'].toFixed(1)}}`),
      hovertemplate:'%{{text}}<extra></extra>',
      marker:{{size:r.map(d => Math.max(9, Math.sqrt(d['销售额_万元']) * 1.4)), color:colors[dim], opacity:0.72, line:{{width:1,color:'#fff'}}}}
    }};
  }});
  const layout = {{
    title:'模型 B：每个元素值不值得继续做',
    margin:{{l:62,r:24,t:58,b:62}},
    xaxis:{{title:'平均产品生命周期等级', tickmode:'array', tickvals:[0,0.6,1,2,3], ticktext:['C','未标注','B','A','S'], range:[-0.25,3.25], zeroline:false}},
    yaxis:{{title:'平均时效等级（爆发性）', tickmode:'array', tickvals:[0,1,2,3,4], ticktext:['未标注','C','B','A','S'], range:[-0.25,4.25], zeroline:false}},
    shapes:[
      {{type:'line', x0:1.5, x1:1.5, y0:-0.25, y1:4.25, line:{{color:'#d4d8e3', dash:'dot'}}}},
      {{type:'line', x0:-0.25, x1:3.25, y0:2.5, y1:2.5, line:{{color:'#d4d8e3', dash:'dot'}}}}
    ],
    annotations:[
      {{x:2.45,y:3.75,text:'优先做：爆得快，也卖得久',showarrow:false,font:{{color:'#15a46b'}}}},
      {{x:0.65,y:3.75,text:'适合快反：爆得快但周期短',showarrow:false,font:{{color:'#f59e0b'}}}},
      {{x:2.45,y:0.75,text:'适合基础款：稳但不爆',showarrow:false,font:{{color:'#3b82f6'}}}},
      {{x:0.65,y:0.75,text:'谨慎：又短又不爆',showarrow:false,font:{{color:'#6a6f7a'}}}}
    ]
  }};
  Plotly.newPlot('modelB', traces, layout, {{responsive:true, displayModeBar:true}});
}}

function renderAll() {{ renderA(); renderB(); }}
['colorFilter','color2Filter','craftFilter','craft2Filter','printFilter','print2Filter','print3Filter','hotFilter'].forEach(id => document.getElementById(id).addEventListener('change', renderAll));
renderAll();
</script>
</body>
</html>"""
    HTML_OUT.write_text(html, encoding="utf-8")
    print(
        json.dumps(
            {
                "html": str(HTML_OUT),
                "csv": str(CSV_OUT),
                "ranking": str(RANKING_OUT),
                "trend_rules": str(TREND_RULES_OUT),
                "clean": str(CLEAN_OUT),
                "color_map": str(COLOR_MAP_OUT),
                "summary": summary,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
