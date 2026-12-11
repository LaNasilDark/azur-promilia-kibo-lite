"""Read and validate KiboLite snapshots. No game-process or network access."""
from __future__ import annotations

import json
import math
import os
import time
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
STALE_SECONDS = 5.0
MAX_BYTES = 262144
MAX_TARGETS = 64
DIRECTIONS = ("北", "东北", "东", "东南", "南", "西南", "西", "西北")


def _result(status: str, message: str, path: str = "") -> dict[str, Any]:
    return dict(status=status, message=message, updated_at=None,
                scene_id=None, session_id=None, context_key=None, player=None,
                targets=[], truncated=False, source_path=path)


def _number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("坐标必须是数字")
    value = float(value)
    if not math.isfinite(value) or abs(value) > 1e9:
        raise ValueError("坐标超出有效范围")
    return value


def _point(value: Any) -> dict[str, float]:
    if not isinstance(value, dict):
        raise ValueError("坐标对象缺失")
    return {axis: _number(value.get(axis)) for axis in ("x", "y", "z")}


def _identifier(value: Any, label: str) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError(f"{label}缺失")
    text = str(value).strip()
    if not text or len(text) > 128 or any(ord(c) < 32 for c in text):
        raise ValueError(f"{label}无效")
    return text


def bearing_label(bearing: float | None) -> str:
    if bearing is None:
        return "—"
    return DIRECTIONS[int((bearing + 22.5) // 45) % 8]


def _target(raw: Any, player: dict | None) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("目标条目格式错误")
    target_id = _identifier(raw.get("worldMapId"), "目标 ID")
    point = _point(raw.get("position"))
    count = raw.get("consecutiveSamples")
    if isinstance(count, bool) or not isinstance(count, int) or count < 2:
        raise ValueError("目标尚未通过连续采样确认")
    target = dict(id=target_id, **point, distance=None, bearing=None,
                  height_delta=None, direction="—")
    if player is not None:
        dx, dz = point["x"] - player["x"], point["z"] - player["z"]
        target["distance"] = math.hypot(dx, dz)
        target["bearing"] = math.degrees(math.atan2(dx, dz)) % 360
        target["height_delta"] = point["y"] - player["y"]
        target["direction"] = bearing_label(target["bearing"])
    return target


def resolve_snapshot(path: str | os.PathLike | None) -> Path | None:
    if path is None or not str(path).strip():
        path = os.environ.get("KIBO_LITE_STATE", "")
    if not path:
        return None
    location = Path(path).expanduser()
    if location.is_file() or location.name.lower() == "snapshot.json":
        return location
    candidates = (location / "snapshot.json",
                  location / "kibo.lite" / "snapshot.json",
                  location / "state" / "kibo.lite" / "snapshot.json")
    return next((candidate for candidate in candidates if candidate.is_file()), candidates[0])


def _freshness(raw: dict, mtime: float, clock: float) -> tuple[float, float]:
    if mtime - clock > 30:
        raise ValueError("文件时间在未来，请检查系统时钟")
    age, updated = clock - mtime, mtime
    generated = raw.get("generatedAtUnixMs")
    if generated is not None:
        stamp = float(generated) / 1000 if isinstance(generated, (int, float)) and not isinstance(generated, bool) else None
        if stamp is None or not math.isfinite(stamp) or stamp <= 0:
            raise ValueError("采集时间格式错误")
        if stamp - clock > 30:
            raise ValueError("采集时间在未来，请检查系统时钟")
        age, updated = max(age, clock - stamp), stamp
    return age, updated


def load_snapshot(path: str | os.PathLike | None, now: float | None = None) -> dict:
    """Return display data. Invalid/mismatched state never inherits old targets.

    A fresh heartbeat is the freshly replaced snapshot file itself. The producer
    writes every second, even when targets do not change. This differs from
    AzurLua-KIBO's targets.txt contract, which this tool does not consume.
    """
    clock = time.time() if now is None else float(now)
    try:
        location = resolve_snapshot(path)
    except (OSError, ValueError, TypeError):
        return _result("invalid", "数据路径无效，请重新选择。")
    if location is None:
        return _result("disconnected", "请选择采集脚本的 snapshot.json 或状态目录。")
    source = str(location)
    try:
        before = location.stat()
        if before.st_size > MAX_BYTES:
            raise ValueError("状态文件过大")
        with location.open("rb") as stream:
            body = stream.read(MAX_BYTES + 1)
        after = location.stat()
        if len(body) > MAX_BYTES:
            raise ValueError("状态文件过大")
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            return _result("loading", "状态文件正在更新，等待下一次采样。", source)
        raw = json.loads(body.decode("utf-8-sig"))
        if not isinstance(raw, dict) or type(raw.get("schemaVersion")) is not int or raw["schemaVersion"] != SCHEMA_VERSION:
            raise ValueError("不支持的状态格式，需要 KiboLite schemaVersion 1")
        state = raw.get("status")
        if state not in {"ready", "context_unavailable", "world_unavailable", "map_transition", "error", "stopped"}:
            raise ValueError("未知采集状态")
        age, updated = _freshness(raw, after.st_mtime, clock)
        if state != "ready":
            labels = {"context_unavailable": "等待角色和地图信息。", "world_unavailable": "等待进入大世界。",
                      "map_transition": "正在切换地图，等待稳定数据。", "error": "采集脚本读数失败，请查看加载器日志。",
                      "stopped": "采集脚本已停止。"}
            result = _result("invalid" if state == "error" else "disconnected" if state == "stopped" else "loading", labels[state], source)
            if age > STALE_SECONDS and state != "stopped":
                result.update(status="stale", message="采集已超过 5 秒未更新；上一状态：" + labels[state])
            result["updated_at"] = updated
            return result
        session = _identifier(raw.get("sessionId"), "会话")
        context = raw.get("context")
        if not isinstance(context, dict):
            raise ValueError("地图上下文缺失")
        scene = _identifier(context.get("mapId"), "地图")
        account_token = _identifier(context.get("accountToken"), "会话账号标记")
        player = None if raw.get("player") is None else _point(raw["player"])
        entries = raw.get("targets")
        if not isinstance(entries, list) or len(entries) > MAX_TARGETS:
            raise ValueError("目标列表格式或数量无效")
        targets = [_target(entry, player) for entry in entries]
        if len({target["id"] for target in targets}) != len(targets):
            raise ValueError("目标 ID 重复")
        targets.sort(key=lambda target: (target["distance"] is None, target["distance"] or 0, target["id"]))
        if type(raw.get("truncated", False)) is not bool:
            raise ValueError("截断标志无效")
        # Demo fixtures cannot be mistaken for live data even if copied today.
        status = "demo" if raw.get("demo") is True else "stale" if age > STALE_SECONDS else "live"
        message = ("演示数据，不来自当前游戏。" if status == "demo" else
                   "采集已超过 5 秒未更新；下列是旧快照，不代表目标仍存在。" if status == "stale" else
                   "采集正常；仅显示客户端当前已知的特殊目标。")
        if player is None:
            message += " 等待玩家坐标，暂不计算距离。"
        result = _result(status, message, source)
        result.update(updated_at=updated, session_id=session, scene_id=scene,
                      context_key=(session, account_token, scene), player=player,
                      targets=targets, truncated=raw.get("truncated", False))
        return result
    except FileNotFoundError:
        return _result("disconnected", "尚未找到状态文件，请确认采集模块已启用并进入大世界。", source)
    except PermissionError:
        return _result("invalid", "无法读取状态文件，请检查文件访问权限。", source)
    except (OSError, UnicodeError, ValueError, TypeError, OverflowError) as error:
        return _result("invalid", f"状态文件暂不可用：{error}", source)


def demo_snapshot() -> dict:
    player = {"x": 100.0, "y": 20.0, "z": 100.0}
    positions = [(150, 23, 180), (40, 5, 115), (220, 20, -70), (-110, 31, 290)]
    targets = [_target(dict(worldMapId=str(900001 + i), position=dict(zip(("x", "y", "z"), pos)), consecutiveSamples=2), player)
               for i, pos in enumerate(positions)]
    targets.sort(key=lambda target: target["distance"])
    result = _result("demo", "演示数据，不来自当前游戏；关闭演示后选择真实状态目录。")
    result.update(updated_at=time.time(), scene_id="DEMO", session_id="demo", context_key=("demo", "demo", "DEMO"),
                  player=player, targets=targets)
    return result
