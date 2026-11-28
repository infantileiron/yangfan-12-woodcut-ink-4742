from random import Random

PAPERS = (("Z", "厚竹纸", 0.92, 370), ("C", "压光棉纸", 1.42, 680))
PAIR_COUNT = {"厚竹纸": 48, "压光棉纸": 40}


def pair_row(sample_id, paper, density, ink_mass, remeasure_density, remeasure_ink_mass):
    return {
        "sample_id": sample_id,
        "paper": paper,
        "density": round(density, 2),
        "ink_mass": round(ink_mass),
        "remeasure_density": round(remeasure_density, 2),
        "remeasure_ink_mass": round(remeasure_ink_mass),
    }


def pair_rows():
    """历史原测 / 复测成对读数：复测偏差带少量系统偏移与随机噪声。

    竹纸复测墨层偏重、棉纸偏轻，检验风险估计能区分两种纸面的复测误差。
    """
    rng = Random(50719)
    rows = []
    for prefix, paper, density, ink in PAPERS:
        bias = -0.012 if prefix == "Z" else 0.009
        ink_bias = 9.0 if prefix == "Z" else -6.0
        for index in range(1, PAIR_COUNT[paper] + 1):
            base_density = density + rng.gauss(0, 0.22)
            base_ink = ink + rng.gauss(0, 88)
            rows.append(pair_row(
                f"HP-{prefix}{index:03}", paper, base_density, base_ink,
                base_density + bias + rng.gauss(0, 0.035),
                base_ink + ink_bias + rng.gauss(0, 24),
            ))
    return rows
