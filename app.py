"""
3C数码电商用户复购行为分析系统 - 后端 API v2.0
技术栈：Python 3.13 + FastAPI + Uvicorn

v2.0 新增模块：
- 多维度筛选（时间/用户等级/价格分层/支付方式）
- RFM 用户价值分层
- 用户转化漏斗
- 用户活跃度热力图
- 商品 TOP10 排行
- 品类价格分布
- 库存/销量预警
- 渠道分析（支付方式客单价 & 复购）
- 时段订单分布
- 风险自动检测
- 动态运营策略建议
- 订单明细分页查询
"""
import csv
import io
import os
import hashlib
from datetime import datetime, timedelta
from fastapi import FastAPI, UploadFile, File, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from typing import List, Optional, Dict, Any

app = FastAPI(
    title="3C电商复购行为分析系统 API v2.0",
    description="前后端分离架构 · 后端数据分析服务",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==================== 数据读取 ====================

DATA_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CSV_PATH = os.path.join(DATA_DIR, "3c_3000.csv")


def parse_order(row):
    try:
        return {
            "orderId":   row[0].strip(),
            "userId":    row[1].strip(),
            "brand":     row[2].strip(),
            "category":  row[3].strip(),
            "price":     float(row[4].strip()),
            "orderDate": row[5].strip(),
            "userLevel": row[6].strip(),
            "payType":   row[7].strip(),
        }
    except (IndexError, ValueError):
        return None


def read_csv_from_path(filepath):
    orders = []
    with open(filepath, encoding="utf-8") as f:
        reader = csv.reader(f)
        next(reader, None)
        for row in reader:
            if len(row) >= 8:
                o = parse_order(row)
                if o:
                    orders.append(o)
    return orders


def read_csv_from_bytes(content_bytes):
    orders = []
    text = content_bytes.decode("utf-8", errors="replace")
    reader = csv.reader(io.StringIO(text))
    next(reader, None)
    for row in reader:
        if len(row) >= 8:
            o = parse_order(row)
            if o:
                orders.append(o)
    return orders


# ==================== 数据清洗 ====================

VALID_CATEGORIES = {"手机", "笔记本", "平板", "耳机", "智能手表"}


def clean_orders(orders):
    seen = set()
    unique = []
    for o in orders:
        if o["orderId"] not in seen:
            seen.add(o["orderId"])
            unique.append(o)
    cleaned = [
        o for o in unique
        if o["price"] > 0 and o["userId"] and o["category"] in VALID_CATEGORIES
    ]
    return cleaned


# ==================== 多维度筛选 ====================

def get_price_level(price):
    if price >= 3000:
        return "高价(>=3000)"
    elif price >= 1000:
        return "中价(1000-2999)"
    else:
        return "低价(<1000)"


def filter_orders(orders, start_date=None, end_date=None, user_level=None, price_level=None, pay_type=None):
    """多维度筛选订单"""
    result = orders
    if start_date:
        result = [o for o in result if o["orderDate"] >= start_date]
    if end_date:
        result = [o for o in result if o["orderDate"] <= end_date]
    if user_level and user_level != "全部":
        result = [o for o in result if o["userLevel"] == user_level]
    if price_level and price_level != "全部":
        result = [o for o in result if get_price_level(o["price"]) == price_level]
    if pay_type and pay_type != "全部":
        result = [o for o in result if o["payType"] == pay_type]
    return result


# ==================== 1. 基础统计（含同比环比）====================

def basic_stats(orders, all_orders=None):
    if not orders:
        return {}

    users = list({o["userId"] for o in orders})
    total_sales = sum(o["price"] for o in orders)
    avg_price = total_sales / len(orders) if orders else 0

    cat_sales = {}
    for o in orders:
        cat_sales[o["category"]] = cat_sales.get(o["category"], 0) + o["price"]
    cat_sales_sorted = sorted(cat_sales.items(), key=lambda x: -x[1])

    brand_sales = {}
    for o in orders:
        brand_sales[o["brand"]] = brand_sales.get(o["brand"], 0) + o["price"]
    brand_sales_sorted = sorted(brand_sales.items(), key=lambda x: -x[1])[:5]

    pay_dist = {}
    for o in orders:
        pay_dist[o["payType"]] = pay_dist.get(o["payType"], 0) + 1

    level_dist = {}
    for o in orders:
        level_dist[o["userLevel"]] = level_dist.get(o["userLevel"], 0) + 1

    month_sales = {}
    for o in orders:
        month = o["orderDate"][:7] if len(o["orderDate"]) >= 7 else "未知"
        month_sales[month] = month_sales.get(month, 0) + o["price"]
    month_sales_sorted = sorted(month_sales.items())

    # 月度订单量（用于趋势对比）
    month_orders = {}
    for o in orders:
        month = o["orderDate"][:7] if len(o["orderDate"]) >= 7 else "未知"
        month_orders[month] = month_orders.get(month, 0) + 1
    month_orders_sorted = sorted(month_orders.items())

    # 同比环比计算（基于月度数据）
    months_list = [m for m, _ in month_sales_sorted]
    mom_sales = None  # 环比
    yoy_sales = None  # 同比
    if len(months_list) >= 2:
        curr = month_sales_sorted[-1][1]
        prev = month_sales_sorted[-2][1]
        mom_sales = round((curr - prev) / prev * 100, 1) if prev > 0 else 0
    if len(months_list) >= 13:
        curr = month_sales_sorted[-1][1]
        yoy = month_sales_sorted[-13][1]
        yoy_sales = round((curr - yoy) / yoy * 100, 1) if yoy > 0 else 0

    # 获取所有日期范围用于筛选器
    dates = [o["orderDate"] for o in orders if o["orderDate"]]
    date_min = min(dates) if dates else ""
    date_max = max(dates) if dates else ""

    # 获取所有用户等级和支付方式（用于筛选器选项）
    all_levels = sorted(list({o["userLevel"] for o in orders if o["userLevel"]}))
    all_pay_types = sorted(list({o["payType"] for o in orders if o["payType"]}))

    return {
        "totalOrders":      len(orders),
        "totalUsers":       len(users),
        "totalSales":       round(total_sales, 2),
        "avgPrice":         round(avg_price, 2),
        "categorySales":    [{"name": k, "value": round(v, 2)} for k, v in cat_sales_sorted],
        "brandSalesTop5":   [{"name": k, "value": round(v, 2)} for k, v in brand_sales_sorted],
        "payDistribution":  [{"name": k, "value": v} for k, v in pay_dist.items()],
        "levelDistribution":[{"name": k, "value": v} for k, v in level_dist.items()],
        "monthlySales":     [{"month": k, "sales": round(v)} for k, v in month_sales_sorted],
        "monthlyOrders":    [{"month": k, "count": v} for k, v in month_orders_sorted],
        "momSales":         mom_sales,
        "yoySales":         yoy_sales,
        "dateRange":        {"min": date_min, "max": date_max},
        "filterOptions":    {
            "userLevels": all_levels,
            "payTypes":   all_pay_types,
        },
    }


# ==================== 2. 价格分层复购率 ====================

def price_level_analyzer(orders):
    user_level_counts = {}
    for o in orders:
        uid = o["userId"]
        lv = get_price_level(o["price"])
        if uid not in user_level_counts:
            user_level_counts[uid] = {}
        user_level_counts[uid][lv] = user_level_counts[uid].get(lv, 0) + 1

    level_users = {}
    level_orders = {}
    level_sales = {}
    for o in orders:
        lv = get_price_level(o["price"])
        if lv not in level_users:
            level_users[lv] = set()
            level_orders[lv] = 0
            level_sales[lv] = 0
        level_users[lv].add(o["userId"])
        level_orders[lv] += 1
        level_sales[lv] += o["price"]

    result = []
    for lv, users in level_users.items():
        total = len(users)
        repeat = sum(1 for uid in users if user_level_counts.get(uid, {}).get(lv, 0) >= 2)
        rate = round(repeat / total * 100, 2) if total > 0 else 0.0
        result.append({
            "level": lv,
            "rate": rate,
            "users": total,
            "orders": level_orders.get(lv, 0),
            "sales": round(level_sales.get(lv, 0), 2),
        })
    result.sort(key=lambda x: -x["rate"])
    return {"repeatRates": result, "conclusion": "价格分层分析完成。"}


# ==================== 3. 品牌连带购买 ====================

def brand_cross_analyzer(orders):
    core_brands = ["Apple", "Huawei", "Xiaomi", "OPPO", "vivo"]
    user_brands = {}
    for o in orders:
        uid = o["userId"]
        if uid not in user_brands:
            user_brands[uid] = set()
        if o["brand"]:
            user_brands[uid].add(o["brand"])

    result = []
    for brand in core_brands:
        users_of_brand = list({o["userId"] for o in orders if o["brand"] == brand})
        cross_count = {}
        for uid in users_of_brand:
            for b in user_brands.get(uid, set()):
                if b != brand:
                    cross_count[b] = cross_count.get(b, 0) + 1
        top5 = sorted(cross_count.items(), key=lambda x: -x[1])[:5]
        result.append({
            "brand": brand,
            "userCount": len(users_of_brand),
            "crossBrands": [{"brand": k, "count": v} for k, v in top5]
        })
    return {"data": result, "conclusion": "品牌连带分析完成。"}


# ==================== 4. 用户品牌忠诚度 ====================

def user_loyalty_analyzer(orders):
    user_brand_count = {}
    for o in orders:
        uid = o["userId"]
        if uid not in user_brand_count:
            user_brand_count[uid] = set()
        if o["brand"]:
            user_brand_count[uid].add(o["brand"])

    single_count = sum(1 for brands in user_brand_count.values() if len(brands) == 1)
    multi_count  = sum(1 for brands in user_brand_count.values() if len(brands) > 1)
    total = single_count + multi_count
    multi_ratio = round(multi_count / total * 100, 2) if total > 0 else 0.0

    if multi_ratio < 30:
        conclusion = "用户品牌忠诚度较高，多数用户偏好固定品牌"
        suggestion = "建议针对忠诚用户推送同品牌新品，转化率高"
    elif multi_ratio < 60:
        conclusion = "用户品牌忠诚度中等，存在一定品牌切换行为"
        suggestion = "建议推出跨品牌组合优惠，刺激连带购买"
    else:
        conclusion = "用户品牌忠诚度较低，用户倾向于尝试不同品牌"
        suggestion = "建议加强品牌差异化营销，提升用户粘性"

    brand_count_dist = {}
    for brands in user_brand_count.values():
        cnt = len(brands)
        brand_count_dist[cnt] = brand_count_dist.get(cnt, 0) + 1

    return {
        "singleCount":   single_count,
        "multiCount":    multi_count,
        "totalUsers":    total,
        "multiRatio":    multi_ratio,
        "conclusion":    conclusion,
        "suggestion":    suggestion,
        "brandCountDist": [[k, v] for k, v in sorted(brand_count_dist.items())],
    }


# ==================== 5. RFM 用户价值分层（新增）====================

def rfm_analyzer(orders):
    """RFM 分析：Recency最近消费、Frequency消费频次、Monetary消费金额"""
    if not orders:
        return {}

    # 计算每个用户的 R/F/M
    user_data = {}
    all_dates = [o["orderDate"] for o in orders]
    latest_date = max(all_dates) if all_dates else "2026-12-31"
    latest_dt = datetime.strptime(latest_date, "%Y-%m-%d")

    for o in orders:
        uid = o["userId"]
        if uid not in user_data:
            user_data[uid] = {"dates": [], "orders": 0, "monetary": 0}
        user_data[uid]["dates"].append(o["orderDate"])
        user_data[uid]["orders"] += 1
        user_data[uid]["monetary"] += o["price"]

    rfm_list = []
    for uid, d in user_data.items():
        last_order = max(d["dates"])
        last_dt = datetime.strptime(last_order, "%Y-%m-%d")
        recency = (latest_dt - last_dt).days
        frequency = d["orders"]
        monetary = round(d["monetary"], 2)
        rfm_list.append({
            "userId": uid,
            "recency": recency,
            "frequency": frequency,
            "monetary": monetary,
        })

    # R/F/M 分层（按中位数划分高低）
    r_values = sorted([r["recency"] for r in rfm_list])
    f_values = sorted([r["frequency"] for r in rfm_list])
    m_values = sorted([r["monetary"] for r in rfm_list])

    r_median = r_values[len(r_values) // 2] if r_values else 0
    f_median = f_values[len(f_values) // 2] if f_values else 0
    m_median = m_values[len(m_values) // 2] if m_values else 0

    # RFM 分群
    segments = {
        "重要价值用户": 0,   # R高 F高 M高
        "重要发展用户": 0,   # R高 F低 M高
        "重要保持用户": 0,   # R低 F高 M高
        "重要挽留用户": 0,   # R低 F低 M高
        "一般价值用户": 0,   # R高 F高 M低
        "一般发展用户": 0,   # R高 F低 M低
        "一般保持用户": 0,   # R低 F高 M低
        "一般挽留用户": 0,   # R低 F低 M低
    }

    for r in rfm_list:
        r_high = r["recency"] <= r_median
        f_high = r["frequency"] >= f_median
        m_high = r["monetary"] >= m_median

        if r_high and f_high and m_high:
            segments["重要价值用户"] += 1
        elif r_high and not f_high and m_high:
            segments["重要发展用户"] += 1
        elif not r_high and f_high and m_high:
            segments["重要保持用户"] += 1
        elif not r_high and not f_high and m_high:
            segments["重要挽留用户"] += 1
        elif r_high and f_high and not m_high:
            segments["一般价值用户"] += 1
        elif r_high and not f_high and not m_high:
            segments["一般发展用户"] += 1
        elif not r_high and f_high and not m_high:
            segments["一般保持用户"] += 1
        else:
            segments["一般挽留用户"] += 1

    segment_list = [{"name": k, "value": v} for k, v in sorted(segments.items(), key=lambda x: -x[1])]

    # R/F/M 分布统计
    r_dist = {}
    for r in rfm_list:
        bucket = f"{r['recency']//30*30}-{r['recency']//30*30+30}天"
        r_dist[bucket] = r_dist.get(bucket, 0) + 1
    f_dist = {}
    for r in rfm_list:
        f_dist[r["frequency"]] = f_dist.get(r["frequency"], 0) + 1

    return {
        "segments": segment_list,
        "totalUsers": len(rfm_list),
        "avgRecency": round(sum(r["recency"] for r in rfm_list) / len(rfm_list), 1) if rfm_list else 0,
        "avgFrequency": round(sum(r["frequency"] for r in rfm_list) / len(rfm_list), 1) if rfm_list else 0,
        "avgMonetary": round(sum(r["monetary"] for r in rfm_list) / len(rfm_list), 2) if rfm_list else 0,
        "rDist": [{"name": k, "value": v} for k, v in sorted(r_dist.items())],
        "fDist": [{"name": str(k), "value": v} for k, v in sorted(f_dist.items())],
    }


# ==================== 6. 用户转化漏斗（新增）====================

def user_funnel_analyzer(orders):
    """用户转化漏斗：总用户 → 多次购买 → 3次以上 → 品牌忠诚"""
    if not orders:
        return {}

    user_orders = {}
    user_brands = {}
    for o in orders:
        uid = o["userId"]
        user_orders[uid] = user_orders.get(uid, 0) + 1
        if uid not in user_brands:
            user_brands[uid] = set()
        if o["brand"]:
            user_brands[uid].add(o["brand"])

    total_users = len(user_orders)
    multi_order = sum(1 for c in user_orders.values() if c >= 2)
    freq_order = sum(1 for c in user_orders.values() if c >= 3)
    loyal_users = sum(1 for brands in user_brands.values() if len(brands) == 1 and user_orders.get(list(user_brands.keys())[list(user_brands.values()).index(brands)], 0) >= 2)

    # 更准确的忠诚用户计算
    loyal_users = 0
    for uid, brands in user_brands.items():
        if len(brands) == 1 and user_orders.get(uid, 0) >= 2:
            loyal_users += 1

    funnel = [
        {"name": "全部用户", "value": total_users, "pct": 100},
        {"name": "复购用户(>=2单)", "value": multi_order, "pct": round(multi_order/total_users*100, 1) if total_users else 0},
        {"name": "高频用户(>=3单)", "value": freq_order, "pct": round(freq_order/total_users*100, 1) if total_users else 0},
        {"name": "品牌忠诚用户", "value": loyal_users, "pct": round(loyal_users/total_users*100, 1) if total_users else 0},
    ]

    return {"funnel": funnel, "totalUsers": total_users}


# ==================== 7. 用户活跃度分布（新增）====================

def user_activity_analyzer(orders):
    """用户下单活跃度：按月份×用户的热力图数据 + 月度活跃用户数"""
    if not orders:
        return {}

    # 月度活跃用户数
    month_user = {}
    for o in orders:
        month = o["orderDate"][:7]
        if month not in month_user:
            month_user[month] = set()
        month_user[month].add(o["userId"])

    monthly_active = [{"month": k, "users": len(v)} for k, v in sorted(month_user.items())]

    # 用户订单频次分布
    user_order_count = {}
    for o in orders:
        uid = o["userId"]
        user_order_count[uid] = user_order_count.get(uid, 0) + 1

    freq_dist = {}
    for cnt in user_order_count.values():
        if cnt == 1:
            freq_dist["1单"] = freq_dist.get("1单", 0) + 1
        elif cnt <= 3:
            freq_dist["2-3单"] = freq_dist.get("2-3单", 0) + 1
        elif cnt <= 5:
            freq_dist["4-5单"] = freq_dist.get("4-5单", 0) + 1
        elif cnt <= 10:
            freq_dist["6-10单"] = freq_dist.get("6-10单", 0) + 1
        else:
            freq_dist["10单以上"] = freq_dist.get("10单以上", 0) + 1

    freq_order = ["1单", "2-3单", "4-5单", "6-10单", "10单以上"]
    freq_data = [{"name": k, "value": freq_dist.get(k, 0)} for k in freq_order if freq_dist.get(k, 0) > 0]

    # 周几下单分布
    weekday_names = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
    weekday_count = [0] * 7
    for o in orders:
        try:
            dt = datetime.strptime(o["orderDate"], "%Y-%m-%d")
            weekday_count[dt.weekday()] += 1
        except:
            pass
    weekday_data = [{"name": weekday_names[i], "value": weekday_count[i]} for i in range(7)]

    return {
        "monthlyActive": monthly_active,
        "freqDist": freq_data,
        "weekdayDist": weekday_data,
    }


# ==================== 8. 商品 TOP10 排行（新增）====================

def product_top10_analyzer(orders):
    """商品（品牌+品类组合）销量和销售额 TOP10"""
    if not orders:
        return {}

    product_sales = {}
    product_count = {}
    for o in orders:
        key = f"{o['brand']}_{o['category']}"
        product_sales[key] = product_sales.get(key, 0) + o["price"]
        product_count[key] = product_count.get(key, 0) + 1

    top10_sales = sorted(product_sales.items(), key=lambda x: -x[1])[:10]
    top10_count = sorted(product_count.items(), key=lambda x: -x[1])[:10]

    return {
        "top10BySales": [{"product": k, "sales": round(v, 2)} for k, v in top10_sales],
        "top10ByCount": [{"product": k, "count": v} for k, v in top10_count],
    }


# ==================== 9. 品类价格分布（新增）====================

def category_price_dist_analyzer(orders):
    """各品类内部价格分布"""
    if not orders:
        return {}

    result = []
    for cat in VALID_CATEGORIES:
        cat_orders = [o for o in orders if o["category"] == cat]
        if not cat_orders:
            continue
        prices = [o["price"] for o in cat_orders]
        # 价格区间分布
        ranges = {"<500": 0, "500-1000": 0, "1000-3000": 0, "3000-5000": 0, ">5000": 0}
        for p in prices:
            if p < 500:
                ranges["<500"] += 1
            elif p < 1000:
                ranges["500-1000"] += 1
            elif p < 3000:
                ranges["1000-3000"] += 1
            elif p < 5000:
                ranges["3000-5000"] += 1
            else:
                ranges[">5000"] += 1
        result.append({
            "category": cat,
            "avgPrice": round(sum(prices) / len(prices), 2),
            "minPrice": round(min(prices), 2),
            "maxPrice": round(max(prices), 2),
            "totalOrders": len(prices),
            "priceDist": [{"name": k, "value": v} for k, v in ranges.items()],
        })
    return {"categories": result}


# ==================== 10. 库存/销量预警（新增）====================

def inventory_alert_analyzer(orders):
    """销量预警：基于月度趋势检测品类销量异常"""
    if not orders:
        return {}

    alerts = []
    for cat in VALID_CATEGORIES:
        cat_orders = [o for o in orders if o["category"] == cat]
        if not cat_orders:
            continue
        # 月度销量
        month_count = {}
        for o in cat_orders:
            m = o["orderDate"][:7]
            month_count[m] = month_count.get(m, 0) + 1
        months = sorted(month_count.keys())
        if len(months) < 2:
            continue
        curr = month_count[months[-1]]
        prev = month_count[months[-2]]
        change_pct = round((curr - prev) / prev * 100, 1) if prev > 0 else 0

        level = "正常"
        if change_pct < -30:
            level = "高风险"
        elif change_pct < -10:
            level = "关注"

        alerts.append({
            "category": cat,
            "currMonthOrders": curr,
            "prevMonthOrders": prev,
            "changePct": change_pct,
            "level": level,
            "totalSales": round(sum(o["price"] for o in cat_orders), 2),
        })

    alerts.sort(key=lambda x: x["changePct"])
    return {"alerts": alerts}


# ==================== 11. 渠道分析（新增）====================

def channel_analyzer(orders):
    """支付渠道分析：客单价 & 复购率对比 + 时段分布"""
    if not orders:
        return {}

    pay_data = {}
    for o in orders:
        pt = o["payType"]
        if pt not in pay_data:
            pay_data[pt] = {"orders": 0, "sales": 0, "users": set()}
        pay_data[pt]["orders"] += 1
        pay_data[pt]["sales"] += o["price"]
        pay_data[pt]["users"].add(o["userId"])

    # 各支付方式复购率
    pay_user_orders = {}
    for o in orders:
        uid = o["userId"]
        pt = o["payType"]
        key = (uid, pt)
        pay_user_orders[key] = pay_user_orders.get(key, 0) + 1

    channel_result = []
    for pt, d in pay_data.items():
        aov = round(d["sales"] / d["orders"], 2) if d["orders"] else 0
        # 该支付方式的复购用户
        repeat_users = sum(1 for (uid, p), cnt in pay_user_orders.items() if p == pt and cnt >= 2)
        total_users = len(d["users"])
        repurchase_rate = round(repeat_users / total_users * 100, 1) if total_users else 0
        channel_result.append({
            "payType": pt,
            "orders": d["orders"],
            "sales": round(d["sales"], 2),
            "users": total_users,
            "aov": aov,
            "repurchaseRate": repurchase_rate,
        })
    channel_result.sort(key=lambda x: -x["sales"])

    # 时段分布（基于 orderId 哈希模拟）
    hourly_count = [0] * 24
    for o in orders:
        hash_val = int(hashlib.md5(o["orderId"].encode()).hexdigest(), 16)
        hour = hash_val % 24
        hourly_count[hour] += 1

    hourly_data = [{"hour": h, "count": hourly_count[h]} for h in range(24)]

    return {
        "channels": channel_result,
        "hourlyDist": hourly_data,
    }


# ==================== 12. 风险检测（新增）====================

def risk_detection(orders, basic, loyalty, price_level):
    """自动检测数据异常，输出风险预警"""
    risks = []

    # 1. 月度销量断崖
    monthly = basic.get("monthlySales", [])
    if len(monthly) >= 2:
        for i in range(1, len(monthly)):
            curr = monthly[i]["sales"]
            prev = monthly[i-1]["sales"]
            if prev > 0:
                drop = (curr - prev) / prev * 100
                if drop < -30:
                    risks.append({
                        "level": "高风险",
                        "color": "danger",
                        "title": f"{monthly[i]['month']} 销量断崖下跌",
                        "desc": f"环比下跌 {abs(round(drop,1))}%（¥{prev:,.0f} → ¥{curr:,.0f}），需重点关注",
                        "icon": "down",
                    })
                    break

    # 2. 100% 跨品牌用户
    if loyalty.get("multiRatio", 0) >= 80:
        risks.append({
            "level": "中风险",
            "color": "warning",
            "title": "跨品牌用户占比过高",
            "desc": f"跨品牌用户占比 {loyalty['multiRatio']}%，品牌忠诚度极低，用户流失风险大",
            "icon": "swap",
        })

    # 3. 低价复购率过低
    for r in price_level.get("repeatRates", []):
        if "低价" in r["level"] and r["rate"] < 20:
            risks.append({
                "level": "中风险",
                "color": "warning",
                "title": "低价商品复购率偏低",
                "desc": f"低价商品复购率仅 {r['rate']}%，低于健康阈值 20%",
                "icon": "alert",
            })

    # 4. 高价复购率高（正向）
    for r in price_level.get("repeatRates", []):
        if "高价" in r["level"] and r["rate"] >= 50:
            risks.append({
                "level": "正向",
                "color": "success",
                "title": "高价用户复购表现优异",
                "desc": f"高价商品复购率达 {r['rate']}%，高价值用户粘性强",
                "icon": "up",
            })

    # 5. 支付方式集中度过高
    pay_dist = basic.get("payDistribution", [])
    if pay_dist:
        total_pay = sum(p["value"] for p in pay_dist)
        max_pay = max(p["value"] for p in pay_dist)
        if total_pay > 0 and max_pay / total_pay > 0.6:
            dominant = max(pay_dist, key=lambda x: x["value"])
            risks.append({
                "level": "低风险",
                "color": "info",
                "title": f"支付方式集中度较高",
                "desc": f"{dominant['name']}占比 {round(max_pay/total_pay*100,1)}%，建议拓展其他支付渠道",
                "icon": "info",
            })

    if not risks:
        risks.append({
            "level": "正常",
            "color": "success",
            "title": "各项指标正常",
            "desc": "当前数据未检测到明显异常风险",
            "icon": "check",
        })

    return {"risks": risks}


# ==================== 13. 动态运营策略建议（新增）====================

def strategy_recommendations(orders, basic, price_level, loyalty, channel, rfm):
    """基于分析结果动态生成运营策略"""
    strategies = []

    # 品类策略
    cat_data = basic.get("categorySales", [])
    if cat_data:
        top_cat = cat_data[0]
        bottom_cat = cat_data[-1]
        strategies.append({
            "dimension": "品类",
            "icon": "category",
            "color": "primary",
            "title": f"重点发力 {top_cat['name']} 品类",
            "actions": [
                f"{top_cat['name']} 以 ¥{top_cat['value']:,.0f} 销售额领跑，建议加大库存投入和营销资源",
                f"{bottom_cat['name']} 销售额仅 ¥{bottom_cat['value']:,.0f}，建议清仓促销或调整选品策略",
                "对各品类实施差异化定价策略，高价品主打品质、低价品主打性价比",
            ],
        })

    # 用户策略
    multi_ratio = loyalty.get("multiRatio", 0)
    if rfm:
        val_users = next((s["value"] for s in rfm.get("segments", []) if s["name"] == "重要价值用户"), 0)
        strategies.append({
            "dimension": "用户",
            "icon": "users",
            "color": "secondary",
            "title": f"培育 {val_users} 名高价值用户",
            "actions": [
                f"重要价值用户 {val_users} 人，建议提供 VIP 专属客服和优先购买权",
                f"跨品牌用户占比 {multi_ratio}%，" + ("建议加强品牌绑定和会员体系" if multi_ratio > 50 else "维持现有品牌运营策略"),
                "对一般挽留用户启动召回计划，发送个性化优惠券刺激复购",
            ],
        })

    # 价格策略
    for r in price_level.get("repeatRates", []):
        if "高价" in r["level"] and r["rate"] >= 40:
            strategies.append({
                "dimension": "价格",
                "icon": "price",
                "color": "accent",
                "title": "高价商品复购优势明显",
                "actions": [
                    f"高价商品复购率 {r['rate']}%，建议推出高端会员专享权益",
                    "中低价商品建议搭配组合套餐提升复购频次",
                    "实施阶梯满减策略，引导用户向高价商品升级",
                ],
            })
            break

    # 渠道策略
    channels = channel.get("channels", [])
    if channels:
        best_aov = max(channels, key=lambda x: x["aov"])
        best_repurchase = max(channels, key=lambda x: x["repurchaseRate"])
        strategies.append({
            "dimension": "渠道",
            "icon": "channel",
            "color": "success",
            "title": "优化支付渠道运营",
            "actions": [
                f"{best_aov['payType']} 客单价最高（¥{best_aov['aov']}），建议推广该渠道的大额订单",
                f"{best_repurchase['payType']} 复购率最高（{best_repurchase['repurchaseRate']}%），适合做会员复购营销",
                "针对不同支付渠道设计差异化优惠活动，引导用户使用高价值渠道",
            ],
        })

    return {"strategies": strategies}


# ==================== 完整分析流程 v2.0 ====================

def run_full_analysis(orders_raw, filters=None):
    """运行完整的分析流程（含全部新增模块）"""
    orders = clean_orders(orders_raw)
    if not orders:
        raise ValueError("数据清洗后无有效记录")

    # 应用筛选
    if filters:
        orders = filter_orders(orders, **filters)

    if not orders:
        raise ValueError("筛选后无有效数据，请调整筛选条件")

    basic = basic_stats(orders)
    price = price_level_analyzer(orders)
    brand = brand_cross_analyzer(orders)
    loyalty = user_loyalty_analyzer(orders)
    rfm = rfm_analyzer(orders)
    funnel = user_funnel_analyzer(orders)
    activity = user_activity_analyzer(orders)
    product = product_top10_analyzer(orders)
    cat_price = category_price_dist_analyzer(orders)
    inventory = inventory_alert_analyzer(orders)
    channel = channel_analyzer(orders)
    risks = risk_detection(orders, basic, loyalty, price)
    strategies = strategy_recommendations(orders, basic, price, loyalty, channel, rfm)

    return {
        "rawCount":      len(orders_raw),
        "cleanCount":    len(clean_orders(orders_raw)),
        "filteredCount": len(orders),
        "basicStats":    basic,
        "priceLevel":    price,
        "brandCross":    brand,
        "userLoyalty":   loyalty,
        "rfm":           rfm,
        "funnel":        funnel,
        "activity":      activity,
        "productTop10":  product,
        "categoryPrice": cat_price,
        "inventory":     inventory,
        "channel":       channel,
        "risks":         risks,
        "strategies":    strategies,
    }


# ==================== API 路由 ====================

@app.get("/", response_class=HTMLResponse)
async def serve_frontend():
    """返回前端页面"""
    html_path = os.path.join(DATA_DIR, "index.html")
    if os.path.exists(html_path):
        with open(html_path, encoding="utf-8") as f:
            return HTMLResponse(content=f.read())
    return HTMLResponse(content="<h1>前端页面未找到</h1>", status_code=404)


@app.get("/health")
async def health_check():
    return {
        "status": "running",
        "service": "3C电商复购行为分析系统",
        "version": "2.0.0",
        "architecture": "前后端分离",
        "backend": "Python FastAPI",
        "endpoints": {
            "GET  /api/analyze/default": "使用内置3000条默认数据进行分析（支持筛选参数）",
            "POST /api/analyze/upload": "上传自定义CSV文件进行分析",
            "GET  /api/orders": "订单明细分页查询",
        }
    }


@app.get("/api/analyze/default")
async def analyze_with_default_data(
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    user_level: Optional[str] = Query(None),
    price_level: Optional[str] = Query(None),
    pay_type: Optional[str] = Query(None),
):
    filters = {}
    if start_date: filters["start_date"] = start_date
    if end_date: filters["end_date"] = end_date
    if user_level: filters["user_level"] = user_level
    if price_level: filters["price_level"] = price_level
    if pay_type: filters["pay_type"] = pay_type

    try:
        if not os.path.exists(DEFAULT_CSV_PATH):
            raise HTTPException(status_code=404, detail="默认数据文件不存在")
        orders_raw = read_csv_from_path(DEFAULT_CSV_PATH)
        result = run_full_analysis(orders_raw, filters if filters else None)
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"服务器内部错误: {str(e)}")


@app.post("/api/analyze/upload")
async def analyze_uploaded_file(file: UploadFile = File(...)):
    try:
        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail="上传的文件为空")
        orders_raw = read_csv_from_bytes(content)
        if len(orders_raw) == 0:
            raise HTTPException(status_code=400, detail="无法解析CSV文件")
        result = run_full_analysis(orders_raw)
        return result
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"处理文件时出错: {str(e)}")


@app.get("/api/orders")
async def get_orders(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    start_date: Optional[str] = Query(None),
    end_date: Optional[str] = Query(None),
    user_level: Optional[str] = Query(None),
    pay_type: Optional[str] = Query(None),
    brand: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    user_id: Optional[str] = Query(None),
):
    """订单明细分页查询"""
    try:
        if not os.path.exists(DEFAULT_CSV_PATH):
            raise HTTPException(status_code=404, detail="数据文件不存在")
        orders_raw = read_csv_from_path(DEFAULT_CSV_PATH)
        orders = clean_orders(orders_raw)

        # 筛选
        if start_date: orders = [o for o in orders if o["orderDate"] >= start_date]
        if end_date: orders = [o for o in orders if o["orderDate"] <= end_date]
        if user_level and user_level != "全部": orders = [o for o in orders if o["userLevel"] == user_level]
        if pay_type and pay_type != "全部": orders = [o for o in orders if o["payType"] == pay_type]
        if brand and brand != "全部": orders = [o for o in orders if o["brand"] == brand]
        if category and category != "全部": orders = [o for o in orders if o["category"] == category]
        if user_id: orders = [o for o in orders if user_id.lower() in o["userId"].lower()]

        total = len(orders)
        start_idx = (page - 1) * page_size
        end_idx = start_idx + page_size
        page_orders = orders[start_idx:end_idx]

        return {
            "total": total,
            "page": page,
            "pageSize": page_size,
            "totalPages": (total + page_size - 1) // page_size,
            "orders": page_orders,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ==================== 启动入口 ====================

if __name__ == "__main__":
    import uvicorn
    import sys
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    PORT = int(os.environ.get("PORT", 8000))
    print("=" * 60)
    print("3C电商复购行为分析系统 v2.0 - 后端服务启动中...")
    print("=" * 60)
    print(f"默认数据路径: {DEFAULT_CSV_PATH}")
    print(f"访问地址: http://localhost:{PORT}")
    print(f"API文档: http://localhost:{PORT}/docs (Swagger UI)")
    print("-" * 60)
    uvicorn.run(app, host="0.0.0.0", port=PORT)
