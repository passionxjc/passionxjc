#!/usr/bin/env python3
"""九层 v1.3 定价实验。Python 3.9+，离线，只读。

python3 tools/v13-prices.py          # 求解并模拟购买
python3 tools/v13-prices.py --check  # 再核对网页价格

以下是改价前的静态快照，不读取玩家存档。目标和容差是设计选择，
不是实测玩家偏好。最优仅指这些候选、约束和平方损失下的全局最优。
"""
import argparse
import json
import re
from itertools import product
from math import prod
from pathlib import Path

START, REWARD = 100_000, 10_000  # 通关一次、财神首日及每跨一个北京时间零点均为 R
R = REWARD
OLD = dict(climb=1000, kit=500, revive=11_000_000_000_000, gun=1_000_000_000_000,
           god=100_000, armor=10_000_000, scan=110_000_000, death=100_000_000,
           ice=1_000_000_000, fire=1_000_000_000)
# 两件新增永久装备只参与预算，不进入搜索空间，也不按消耗品重复计价。
FIXED = {"whistle": 3000, "jetpack": 3000}
PAIR = sum(FIXED.values())
PERM = ("god", "climb", "scan", "gun", "armor", "death", "ice", "fire", *FIXED)
SKILLS = ("death", "ice", "fire")
GAME = Path(__file__).resolve().parent.parent / 'index.html'
# 低价锚不涨价；吸盘是永久主动道具（6 秒/9 秒），不是消耗品。
KIT, CLIMB = OLD["kit"], OLD["climb"]
BASE = CLIMB + 2 * KIT
GRID = {
    "climb": (CLIMB,), "kit": (KIT,),
    "medal": range(1000, 5001, 250), "revive": range(4000, 10001, 500),
    "scan": range(2000, 10001, 1000), "gun": range(4000, 15001, 1000),
    "death": range(5000, 10001, 1000), "armor": range(8000, 25001, 1000),
    "ice": range(15000, 45001, 2500), "fire": range(20000, 55001, 2500),
    "god": range(30000, 60001, 5000),
}


def groups():
    """局部约束只含本组变量，先过滤再做笛卡尔积，不会丢弃可行解。"""
    def grid(*keys):
        return product(*(GRID[k] for k in keys))

    # 老档 1 万必能同时买哨、背包、2 枚及 1 箱。或买吸盘+2箱+1瓶。
    # 每份收入买不到 7 枚（84 秒）；复活单粒 2~4 箱，不贵于 12 秒全免。
    supply = [(m, v) for m, v in grid("medal", "revive")
              if PAIR + 2*m + KIT <= R < 7*m and BASE + v <= R
              and 10*KIT <= v <= 20*KIT and v <= 5*m]
    # 老档也可直接选死亡+基础包；+2 次收入拿下被动装备和死亡，
    # +3 次收入可拥有所有非顶级永久战斗/探索品。扫描只预警，铠甲自动防刺。
    gear = [(s, g, d, a) for s, g, d, a in grid("scan", "gun", "death", "armor")
            if s < g <= d < a and BASE + d <= R
            and CLIMB + s + d + a <= 3*R and PAIR + CLIMB + s + g + d + a <= 4*R]
    # 老档单独攒冰/火焰至多再等 2/3 次收入。财神按含首日在内 4~6 次回本。
    # 新档即便先买财神领首奖，也不能开局同时买齐三件顶级品。
    top = [(i, f, h) for i, f, h in grid("ice", "fire", "god")
           if i < f <= 4*R and i <= 3*R and 4*R <= h <= 6*R
           and i + f + h - R > START]
    return supply, gear, top


def terms(supply, gear, top):
    """每行=(名称,实际成本,目标成本,容差)，等权标准化平方偏差，金额单位金币。"""
    m, v = supply
    s, g, d, a = gear
    i, f, h = top
    lower = PAIR + CLIMB + s + g + d + a
    trial = lower + 3*m + 2*KIT + v
    return (
        # 预算硬上限内，尽量提高连续全免的消耗；5 枚约覆盖一分钟。
        ("老档·哨+背包+两枚一箱", PAIR+2*m+KIT, R, 500),
        ("一分钟全免", 5*m, 9*R//10, 1000),
        ("老档·死亡+基础包", BASE+d, 9*R//10, 1000),
        ("老档·吸盘+扫描+枪", CLIMB+s+g, R, 1000),
        ("老档+1·双被动+基础包", BASE+s+a, 19*R//10, 2000),
        ("老档+3·常规永久品含哨和背包", lower, 4*R, 2500),
        # 复活 5 粒，每粒满血 5 并保护 3 秒，按 3 箱估；两种局部清怪均 CD 10 秒。
        ("每粒约三箱", v, 5*3*KIT, 2000),
        ("枪与死亡接近", g, d, 2000),
        # 九层无冲刺步行约 9*1080/181+8*.3=56 秒；每局有效开冰 3 次，
        # 以永久投资回本上限 6 份收入为参照，6 局 × 3 次 × 8 秒 / 12 秒
        # 折算为 12 枚。火焰同为 8 秒/CD 18 秒，
        # 另清全图生物，溢价参考一项永久清怪技能；并不假设玩家实际每次开满。
        ("冰·六局保护替代", i, 12*m, 5000),
        ("火焰·额外清场", f, i+d, 2500),
        ("财神·含首日五次回本", h, 5*R, 5000),
        ("新档·先财神再试用", h-R+trial, START-R, 5000),
        ("新档·火焰试用路线", f+trial, START-R, 5000),
        ("永久全收集·净价", lower+i+f+h-R, START+5*R, R),
    )


def loss(rows):
    # 容差均整除 10,000；全程整数，无浮点排序误差。
    return sum(((cost-goal) * (10000//tol))**2 for _, cost, goal, tol in rows)


def solve():
    parts = groups()
    best, ties, feasible = None, 0, 0
    for supply, gear, top in product(*parts):
        m, v = supply
        s, g, d, a = gear
        i, f, h = top
        lower = PAIR + CLIMB + s + g + d + a
        trial = lower + 3*m + 2*KIT + v
        # 两条新手路线都必须可付，财神先全额支付才返首日奖励。
        # 永久全套不含消耗品；净价给开局后再赚 4~8 次收入留目标。
        if a >= i or h > START or trial + max(h-R, f) > START:
            continue
        if not START+4*R <= lower+i+f+h-R <= START+8*R:
            continue
        feasible += 1
        score = loss(terms(supply, gear, top))
        # 同分按上述组内字段顺序取字典序最小，确保复现。
        key = (score, supply, gear, top)
        if best is None or score < best[0]:
            best, ties = key, 1
        elif score == best[0]:
            best, ties = min(best, key), ties+1
    if best is None:
        raise RuntimeError("无可行解")
    score, supply, gear, top = best
    m, v = supply
    s, g, d, a = gear
    i, f, h = top
    prices = dict(climb=CLIMB, kit=KIT, medal=m, revive=v, gun=g, god=h, armor=a,
                  scan=s, death=d, ice=i, fire=f, **FIXED)
    print(f"原始 {prod(map(len, GRID.values())):,}，分组过滤后 {prod(map(len, parts)):,}，"
          f"可行 {feasible:,}，并列最优 {ties}，最小损失 {score/10**8:.6f}")
    for name, cost, goal, tol in terms(supply, gear, top):
        print(f"  {name}: {cost:,} / 目标 {goal:,} / 容差 {tol:,}")
    return prices


def checkout(prices, basket, veteran=False, wins=0, days=0):
    """按顺序模拟支付，旧档已拥有财神，1 万中已含首奖，绝不重发。
    wins / days 是购买前追加收入；下面跨日测试仅用于已拥有财神的旧档。
    """
    assert veteran or not days
    owned = {"god"} if veteran else set()
    cash = (R if veteran else START) + (wins+days)*R
    for k in basket:
        if k in owned or cash < prices[k]:
            return None
        cash -= prices[k]
        if k in PERM:
            owned.add(k)
        if k == "god":
            cash += R
    return cash


def verify(p):
    assert p.keys() == OLD.keys() | {"medal"} | FIXED.keys()
    assert all(type(v) is int for v in p.values())
    assert all(p[k] in candidates for k, candidates in GRID.items())
    assert p["whistle"] == p["jetpack"] == 3000
    assert all(checkout(p, [k, k], True) is None for k in FIXED)
    assert all(p[k] <= v for k, v in OLD.items())
    base = ("climb", "kit", "kit")
    common = ("climb", "scan", "gun", "death", "armor", *FIXED)
    trial = common + ("medal",)*3 + ("kit",)*2 + ("revive",)
    for title, basket, old, wins, days in [
        ("新档财神路线", ("god",)+trial, False, 0, 0),
        ("新档火焰路线", ("fire",)+trial, False, 0, 0),
        ("老档哨+背包+双金牌+药箱", (*FIXED, "medal", "medal", "kit"), True, 0, 0),
        ("老档复活药", base+("revive",), True, 0, 0),
        ("老档死亡技能", base+("death",), True, 0, 0),
        ("老档跨两天", ("ice",), True, 0, 2),
        ("老档两胜跨一天", ("fire",), True, 2, 1),
        ("老档三胜", common, True, 3, 0),
    ]:
        balance = checkout(p, basket, old, wins, days)
        assert balance is not None, title
        print(f"{title} 结余 {balance:,}")
    assert checkout(p, ("god", "ice", "fire")) is None
    assert checkout(p, ("medal",)*7, True) is None
    print(f"每次收入可买 {R//p['medal']} 枚，按不重叠使用名义覆盖 {12*(R//p['medal'])} 秒")
    for name, prices in (("旧价", OLD), ("新价", p)):
        for old, wins, days in [(False, 0, 0), (True, 0, 0), (True, 1, 0),
                                (True, 0, 2), (True, 2, 1)]:
            # 仅比较两版共有的商品，老档剔除已买的财神；每件独立试买。
            ids = [k for k in OLD if not (old and k == "god")]
            buyable = {k for k in ids if checkout(prices, [k], old, wins, days) is not None}
            print(f"{name} {'老' if old else '新'}档 +{wins}胜 +{days}天: "
                  f"单买 {len(buyable)}/{len(ids)}，技能 {len(buyable.intersection(SKILLS))}/3")
        for old in (False, True):
            basket = tuple(k for k in PERM if k in prices and not (old and k == "god"))
            net = sum(prices[k] for k in basket) - (0 if old else R)
            need = max(0, net - (R if old else START))
            n = (need + R - 1)//R
            assert checkout(prices, basket, old, wins=n) is not None
            assert n == 0 or checkout(prices, basket, old, wins=n-1) is None
            print(f"{name} {'老' if old else '新'}档永久品净支出 {net:,}，还需 {n:,} 次收入")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = solve()
    verify(result)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if args.check:
        catalog = GAME.read_text(encoding='utf-8').split('const goods={', 1)[1].split('};', 1)[0]
        actual = {key: int(price) for key, price in
                  re.findall(r"(\w+):\s*\['[^']+',\s*(\d+),", catalog)}
        if actual != result:
            raise SystemExit(f"网页与求解结果不一致：{actual}")
        print("全部网页商品价格核对通过")
