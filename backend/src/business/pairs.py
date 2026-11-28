"""同纸种历史样张的原测 / 复测成对读数。

历史成对读数只用来估计复测误差的分布，不参与分位基准与批次漂移的计算。
样张编号在成对读数集合内唯一；同一纸面可以有多条记录。
"""
from collections import defaultdict

from .profile import PROFILE

PAIR_COLUMNS = PROFILE["pair_columns"]


def error_deltas(rows):
    """按纸面返回 (density_delta, ink_mass_delta) 列表。

    delta = 复测读数 - 原测读数。两项指标成对保留，便于在模拟时保留同一
    张样张两项复测偏差之间的相关性。
    """
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["paper"]].append(
            (
                float(row["remeasure_density"]) - float(row["density"]),
                float(row["remeasure_ink_mass"]) - float(row["ink_mass"]),
            )
        )
    return dict(grouped)


def coverage(rows):
    """汇总每个纸面的成对读数条数与平均绝对复测偏差。"""
    totals = defaultdict(lambda: {"count": 0, "density_abs": 0.0, "ink_mass_abs": 0.0})
    for row in rows:
        item = totals[row["paper"]]
        item["count"] += 1
        item["density_abs"] += abs(float(row["remeasure_density"]) - float(row["density"]))
        item["ink_mass_abs"] += abs(float(row["remeasure_ink_mass"]) - float(row["ink_mass"]))
    result = {}
    for paper, item in sorted(totals.items()):
        count = item["count"]
        result[paper] = {
            "count": count,
            "density_mae": round(item["density_abs"] / count, 4),
            "ink_mass_mae": round(item["ink_mass_abs"] / count, 3),
        }
    return result
