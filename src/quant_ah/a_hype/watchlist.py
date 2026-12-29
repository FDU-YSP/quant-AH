from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import re
import threading
import uuid
from pydantic import BaseModel

from quant_ah.core.config import DATA_DIR


class AHypeWatchItem(BaseModel):
    symbol: str          # e.g. "300308.SZ"
    code: str            # e.g. "300308"
    name: str = ""
    sector: str = "自选重点题材"
    hype_tag: str = "自选跟踪"
    added_at: str = ""


def normalize_ashare_symbol(raw: str) -> tuple[str, str] | None:
    """Normalizes flexible A-share code input ('300308', 'sz300308', '603986.SH') -> ('300308.SZ', '300308')."""
    s = (raw or "").strip().upper()
    m = re.search(r"(\d{6})", s)
    if not m:
        return None
    code = m.group(1)
    if code.startswith(("60", "68")):
        return f"{code}.SH", code
    if code.startswith(("00", "30")):
        return f"{code}.SZ", code
    if code.startswith(("43", "83", "87", "92")):
        return f"{code}.BJ", code
    return None


def resolve_ashare_board(code: str, name: str = "") -> tuple[str, int, int, bool]:
    """Returns (board_label_cn, limit_pct_rule, lot_size, is_20cm_or_30cm)."""
    is_st = "ST" in (name or "").upper()
    if code.startswith("688"):
        return "科创板 20cm", 20, 200, True
    if code.startswith(("300", "301")):
        return "创业板 20cm", 20, 100, True
    if code.startswith(("43", "83", "87", "92")):
        return "北交所 30cm", 30, 100, True
    if is_st:
        return "ST风险板 5cm", 5, 100, False
    if code.startswith("60"):
        return "沪市主板 10cm", 10, 100, False
    return "深市主板 10cm", 10, 100, False


# Built-in high-beta A-share theme universe (supplements live Eastmoney ZT pool discovery)
CURATED_HYPE_POOL: list[dict[str, str]] = [
    # 1. AI算力 · 光模块 · 液冷服务器
    {"symbol": "300308.SZ", "code": "300308", "name": "中际旭创", "sector": "光模块CPO", "theme": "AI算力与硬件"},
    {"symbol": "300502.SZ", "code": "300502", "name": "新易盛", "sector": "光模块CPO", "theme": "AI算力与硬件"},
    {"symbol": "300394.SZ", "code": "300394", "name": "天孚通信", "sector": "光器件CPO", "theme": "AI算力与硬件"},
    {"symbol": "601138.SH", "code": "601138", "name": "工业富联", "sector": "AI服务器", "theme": "AI算力与硬件"},
    {"symbol": "000977.SZ", "code": "000977", "name": "浪潮信息", "sector": "AI服务器", "theme": "AI算力与硬件"},
    {"symbol": "603019.SH", "code": "603019", "name": "中科曙光", "sector": "国产算力", "theme": "AI算力与硬件"},
    {"symbol": "002837.SZ", "code": "002837", "name": "英维克", "sector": "算力液冷", "theme": "AI算力与硬件"},
    {"symbol": "300442.SZ", "code": "300442", "name": "润泽科技", "sector": "智算中心AIDC", "theme": "AI算力与硬件"},
    {"symbol": "002261.SZ", "code": "002261", "name": "拓维信息", "sector": "华为昇腾算力", "theme": "AI算力与硬件"},
    {"symbol": "300496.SZ", "code": "300496", "name": "中科创达", "sector": "端侧AI系统", "theme": "AI算力与硬件"},
    # 2. 半导体 · 国产芯片 · 存储封测
    {"symbol": "688256.SH", "code": "688256", "name": "寒武纪-U", "sector": "AI芯片", "theme": "半导体与国产芯片"},
    {"symbol": "688981.SH", "code": "688981", "name": "中芯国际", "sector": "晶圆代工", "theme": "半导体与国产芯片"},
    {"symbol": "688347.SH", "code": "688347", "name": "华虹公司", "sector": "特色工艺代工", "theme": "半导体与国产芯片"},
    {"symbol": "603986.SH", "code": "603986", "name": "兆易创新", "sector": "存储芯片", "theme": "半导体与国产芯片"},
    {"symbol": "688041.SH", "code": "688041", "name": "海光信息", "sector": "国产CPU/DCU", "theme": "半导体与国产芯片"},
    {"symbol": "002371.SZ", "code": "002371", "name": "北方华创", "sector": "半导体设备", "theme": "半导体与国产芯片"},
    {"symbol": "600584.SH", "code": "600584", "name": "长电科技", "sector": "先进封装Chiplet", "theme": "半导体与国产芯片"},
    {"symbol": "002156.SZ", "code": "002156", "name": "通富微电", "sector": "先进封装AMD链", "theme": "半导体与国产芯片"},
    {"symbol": "300661.SZ", "code": "300661", "name": "圣邦股份", "sector": "模拟芯片", "theme": "半导体与国产芯片"},
    # 3. 人形机器人 · 具身智能 · 减速器丝杠
    {"symbol": "002050.SZ", "code": "002050", "name": "三花智控", "sector": "机器人执行器", "theme": "人形机器人与智造"},
    {"symbol": "601689.SH", "code": "601689", "name": "拓普集团", "sector": "机器人总成", "theme": "人形机器人与智造"},
    {"symbol": "603728.SH", "code": "603728", "name": "鸣志电器", "sector": "空心杯电机", "theme": "人形机器人与智造"},
    {"symbol": "688017.SH", "code": "688017", "name": "绿的谐波", "sector": "谐波减速器", "theme": "人形机器人与智造"},
    {"symbol": "300124.SZ", "code": "300124", "name": "汇川技术", "sector": "工业与伺服控制", "theme": "人形机器人与智造"},
    {"symbol": "002747.SZ", "code": "002747", "name": "埃斯顿", "sector": "工业机器人", "theme": "人形机器人与智造"},
    {"symbol": "603667.SH", "code": "603667", "name": "五洲新春", "sector": "行星滚柱丝杠", "theme": "人形机器人与智造"},
    {"symbol": "002896.SZ", "code": "002896", "name": "中大力德", "sector": "精密减速器", "theme": "人形机器人与智造"},
    # 4. 低空经济 · 商业航天 · 国防军工
    {"symbol": "002085.SZ", "code": "002085", "name": "万丰奥威", "sector": "低空eVTOL", "theme": "低空经济与商业航天"},
    {"symbol": "001696.SZ", "code": "001696", "name": "宗申动力", "sector": "低空航空动力", "theme": "低空经济与商业航天"},
    {"symbol": "300900.SZ", "code": "300900", "name": "广联航空", "sector": "航空无人机装备", "theme": "低空经济与商业航天"},
    {"symbol": "600118.SH", "code": "600118", "name": "中国卫星", "sector": "卫星互联网", "theme": "低空经济与商业航天"},
    {"symbol": "002465.SZ", "code": "002465", "name": "海格通信", "sector": "北斗与低轨通信", "theme": "低空经济与商业航天"},
    {"symbol": "300034.SZ", "code": "300034", "name": "钢研高纳", "sector": "商业航天高温合金", "theme": "低空经济与商业航天"},
    # 5. 智能驾驶 · 固态电池 · 新能源弹性
    {"symbol": "601127.SH", "code": "601127", "name": "赛力斯", "sector": "华为智选车", "theme": "智能驾驶与固态电池"},
    {"symbol": "600418.SH", "code": "600418", "name": "江淮汽车", "sector": "尊界鸿蒙智行", "theme": "智能驾驶与固态电池"},
    {"symbol": "002920.SZ", "code": "002920", "name": "德赛西威", "sector": "智驾域控制器", "theme": "智能驾驶与固态电池"},
    {"symbol": "002074.SZ", "code": "002074", "name": "国轩高科", "sector": "固态电池", "theme": "智能驾驶与固态电池"},
    {"symbol": "300073.SZ", "code": "300073", "name": "当升科技", "sector": "固态正极材料", "theme": "智能驾驶与固态电池"},
    {"symbol": "002709.SZ", "code": "002709", "name": "天赐材料", "sector": "固态电解质", "theme": "智能驾驶与固态电池"},
    {"symbol": "300274.SZ", "code": "300274", "name": "阳光电源", "sector": "大储与AIDC电源", "theme": "智能驾驶与固态电池"},
    # 6. AI应用 · 鸿蒙信创 · 数据要素 · 消费电子
    {"symbol": "300418.SZ", "code": "300418", "name": "昆仑万维", "sector": "AI大模型应用", "theme": "AI应用与鸿蒙信创"},
    {"symbol": "002230.SZ", "code": "002230", "name": "科大讯飞", "sector": "星火AI应用", "theme": "AI应用与鸿蒙信创"},
    {"symbol": "300339.SZ", "code": "300339", "name": "润和软件", "sector": "开源鸿蒙", "theme": "AI应用与鸿蒙信创"},
    {"symbol": "301236.SZ", "code": "301236", "name": "软通动力", "sector": "鸿蒙PC与信创", "theme": "AI应用与鸿蒙信创"},
    {"symbol": "300059.SZ", "code": "300059", "name": "东方财富", "sector": "互联网券商先锋", "theme": "互联网金融与新消费"},
    {"symbol": "601099.SH", "code": "601099", "name": "太平洋", "sector": "弹性券商", "theme": "互联网金融与新消费"},
    {"symbol": "002475.SZ", "code": "002475", "name": "立讯精密", "sector": "AI端侧果链", "theme": "消费电子与AI眼镜"},
    {"symbol": "002241.SZ", "code": "002241", "name": "歌尔股份", "sector": "AI智能眼镜", "theme": "消费电子与AI眼镜"},
    {"symbol": "600111.SH", "code": "600111", "name": "北方稀土", "sector": "战略稀土永磁", "theme": "稀土有色与涨价题材"},
    {"symbol": "000831.SZ", "code": "000831", "name": "中国稀土", "sector": "中重稀土", "theme": "稀土有色与涨价题材"},
]


class AHypeWatchlistStore:
    """Thread-safe atomic JSON persistence for user-added A-share hype watch symbols."""

    def __init__(self, storage_path: Path | None = None) -> None:
        self.storage_path = storage_path or (DATA_DIR / "a_hype_watchlist.json")
        self._lock = threading.RLock()

    def list_items(self) -> list[AHypeWatchItem]:
        with self._lock:
            if not self.storage_path.exists():
                return []
            try:
                raw = json.loads(self.storage_path.read_text(encoding="utf-8"))
                items = raw.get("items", []) if isinstance(raw, dict) else []
                return [AHypeWatchItem.model_validate(it) for it in items]
            except Exception:
                return []

    def _save_items(self, items: list[AHypeWatchItem]) -> None:
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "items": [it.model_dump(mode="json") for it in items],
        }
        tmp = self.storage_path.with_name(
            f".{self.storage_path.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp.json"
        )
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.storage_path)

    def add_symbol(
        self,
        raw_symbol: str,
        name: str = "",
        sector: str = "自选重点题材",
        hype_tag: str = "自选跟踪",
    ) -> AHypeWatchItem:
        norm = normalize_ashare_symbol(raw_symbol)
        if norm is None:
            raise ValueError("请输入有效的 6 位 A 股代码（例如 300308、603986 或 688256）")
        std_sym, code6 = norm
        with self._lock:
            items = self.list_items()
            now_s = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            for idx, existing in enumerate(items):
                if existing.symbol == std_sym:
                    updated = AHypeWatchItem(
                        symbol=std_sym,
                        code=code6,
                        name=(name or existing.name).strip(),
                        sector=(sector or existing.sector).strip() or "自选重点题材",
                        hype_tag=(hype_tag or existing.hype_tag).strip() or "自选跟踪",
                        added_at=existing.added_at or now_s,
                    )
                    items[idx] = updated
                    self._save_items(items)
                    return updated
            created = AHypeWatchItem(
                symbol=std_sym,
                code=code6,
                name=name.strip(),
                sector=sector.strip() or "自选重点题材",
                hype_tag=hype_tag.strip() or "自选跟踪",
                added_at=now_s,
            )
            items.insert(0, created)
            self._save_items(items)
            return created

    def remove_symbol(self, raw_symbol: str) -> bool:
        norm = normalize_ashare_symbol(raw_symbol)
        target = norm[0] if norm else raw_symbol.strip().upper()
        with self._lock:
            items = self.list_items()
            kept = [it for it in items if it.symbol != target and it.code != target]
            if len(kept) == len(items):
                return False
            self._save_items(kept)
            return True
