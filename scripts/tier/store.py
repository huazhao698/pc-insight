# -*- coding: utf-8 -*-
"""天梯图用户数据（收藏 / 联动对比 / 价格提醒 / 本机价格快照记录）

写在 %APPDATA%\\pc_config_helper\\tier_user.json，与内置数据分离；
程序目录仍然零文件。写入采用临时文件 + 原子替换。
"""
import json
import os
from datetime import datetime

STORE_NAME = "tier_user.json"
MAX_COMPARE = 4
MAX_SNAPSHOT = 40


class TierStore(object):
    def __init__(self, app_data_dir):
        self.dir = app_data_dir
        self.path = os.path.join(app_data_dir, STORE_NAME)
        self.data = {"favs": [], "compare": [], "alerts": [],
                     "alert_log": [], "snapshots": {}, "updated": ""}
        self.load_error = ""
        self.load()

    # ---------------- 读写 ----------------
    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8-sig") as f:
                d = json.load(f)
            if isinstance(d, dict):
                for k, v in self.data.items():
                    if k in d and isinstance(d[k], type(v)):
                        self.data[k] = d[k]
        except FileNotFoundError:
            pass
        except Exception as exc:
            self.load_error = "收藏/提醒文件读取失败：%s（本次按空数据处理，不覆盖原文件）" % exc
            self.data = {"favs": [], "compare": [], "alerts": [],
                         "alert_log": [], "snapshots": {}, "updated": ""}

    def save(self):
        try:
            os.makedirs(self.dir, exist_ok=True)
            self.data["updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
            return True
        except Exception:
            return False

    @staticmethod
    def _key(cat, name):
        return {"cat": cat, "name": name}

    # ---------------- 收藏 ----------------
    def is_fav(self, cat, name):
        return any(x.get("cat") == cat and x.get("name") == name for x in self.data["favs"])

    def toggle_fav(self, cat, name):
        if self.is_fav(cat, name):
            self.data["favs"] = [x for x in self.data["favs"]
                                 if not (x.get("cat") == cat and x.get("name") == name)]
            on = False
        else:
            self.data["favs"].append(self._key(cat, name))
            on = True
        self.save()
        return on

    def favs(self, cat=None):
        return [x for x in self.data["favs"] if not cat or x.get("cat") == cat]

    def fav_set(self, cat=None):
        return {(x["cat"], x["name"]) for x in self.favs(cat) if x.get("name")}

    # ---------------- 联动对比 ----------------
    def compare(self):
        return self.data["compare"]

    def compare_add(self, cat, name):
        """加入对比：同类别、最多 4 款；返回 (ok, 提示语)"""
        cur = self.data["compare"]
        if any(x["cat"] == cat and x["name"] == name for x in cur):
            return False, "已在对比栏中"
        if cur and cur[0]["cat"] != cat:
            return False, "跨类别不能并排对比（当前对比的是%s）" % cur[0]["cat"]
        if len(cur) >= MAX_COMPARE:
            return False, "对比栏已满（最多 %d 款）" % MAX_COMPARE
        cur.append(self._key(cat, name))
        self.save()
        return True, "已加入对比（%d/%d）" % (len(cur), MAX_COMPARE)

    def compare_remove(self, cat, name):
        self.data["compare"] = [x for x in self.data["compare"]
                                if not (x["cat"] == cat and x["name"] == name)]
        self.save()

    def compare_clear(self):
        self.data["compare"] = []
        self.save()

    # ---------------- 价格提醒 ----------------
    def alerts(self):
        return self.data["alerts"]

    def alert_for(self, cat, name):
        for a in self.data["alerts"]:
            if a.get("cat") == cat and a.get("name") == name:
                return a
        return None

    def set_alert(self, cat, name, target):
        try:
            target = int(target)
        except Exception:
            return False, "目标价必须是整数元"
        if target <= 0:
            return False, "目标价必须大于 0"
        a = self.alert_for(cat, name)
        if a:
            a["target"] = target
            a["enabled"] = True
            a["updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        else:
            self.data["alerts"].append({
                "cat": cat, "name": name, "target": target, "enabled": True,
                "created": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "last_hit": "", "last_checked": "",
            })
        self.save()
        return True, "已设置提醒：不高于 %d 元时提示" % target

    def remove_alert(self, cat, name):
        self.data["alerts"] = [a for a in self.data["alerts"]
                               if not (a.get("cat") == cat and a.get("name") == name)]
        self.save()

    def log_alert(self, cat, name, price, target):
        self.data["alert_log"].insert(0, {
            "cat": cat, "name": name, "price": price, "target": target,
            "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
        self.data["alert_log"] = self.data["alert_log"][:60]
        a = self.alert_for(cat, name)
        if a:
            a["last_hit"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.save()

    def log(self):
        return self.data["alert_log"]

    # ---------------- 本机价格快照记录 ----------------
    def record_snapshot(self, name, price, date, platform=""):
        """把本次看到的快照记到本机历史（同一日期同一价格不重复记）"""
        if price is None:
            return
        h = self.data["snapshots"].setdefault(name, [])
        d = str(date or "")[:10]
        if h and h[-1].get("date") == d and h[-1].get("price") == price:
            return
        h.append({"date": d, "price": int(price), "platform": platform or ""})
        self.data["snapshots"][name] = h[-MAX_SNAPSHOT:]
        self.save()

    def snapshots(self, name):
        return self.data["snapshots"].get(name) or []