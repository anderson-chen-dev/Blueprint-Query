"""從專案自有詞庫建立離線介面。正式版不需安裝或執行額外套件。"""
from __future__ import annotations
import ctypes
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
# 大陸用語採 SAP 常用術語。只轉換已核准的介面常數，不讀取本機連線或快照。
TERMS = {
    "儲存地點":"库存地点", "儲存位置":"存储位置", "儲存":"保存", "使用者":"用户",
    "資料庫":"数据库", "資料表":"数据表", "資料夾":"文件夹", "資料":"数据",
    "用戶端":"客户端", "用戶端 Client":"客户端 Client", "伺服器":"服务器",
    "應用程式":"应用程序", "程式碼":"代码", "程式":"程序", "軟體":"软件",
    "網路":"网络", "網頁":"网页", "檔案":"文件", "檔名":"文件名", "檔":"档",
    "欄位":"字段", "擷取":"提取", "連線":"连接", "設定":"设置",
    "權杖":"令牌", "重新整理":"刷新", "帳號":"账号", "帳密":"账号和密码", "密碼":"密码",
    "登入":"登录", "帳戶":"账户", "滑鼠":"鼠标", "連結":"链接", "資訊":"信息",
    "複製":"复制", "快取":"缓存", "簡報":"演示文稿", "本機":"本地", "檢視":"查看",
    "明細":"明细", "記錄":"记录", "紀錄":"记录", "介面":"界面", "新增":"添加",
    "採購單":"采购订单", "請購單":"采购申请", "供應商":"供应商",
    "自訂":"自定义", "客製":"定制", "模組":"模块", "去識別化":"去标识化",
    "會計年度":"会计年度", "控制範圍":"控制范围", "本位幣":"本位币",
    "營運考量":"经营范围", "利潤中心":"利润中心", "幣別":"币种", "比對":"比对",
    "套件":"包", "標籤":"标签", "信箱":"邮箱", "影片":"视频", "聯絡":"联系", 
    "預設":"默认", "視窗":"窗口", "顯示":"显示", "訊息":"消息", "逾時":"超时",
    "篩選":"筛选", "選單":"菜单", "關閉":"关闭", "管理員":"管理员",
    "執行":"执行", "按鈕":"按钮", "專案":"项目", "欄名":"列名", "匯出":"导出",
    "匯入":"导入", "導覽":"导览", "檢核":"检查", "作業系統":"操作系统",
    "可攜":"便携", "組態":"配置", "游標":"光标", "程式設計":"程序设计",
    "影片載入":"视频加载", "載入":"加载", "連接埠":"端口", "套用":"应用", "驗證":"验证",
    "資安":"信息安全", "信任鏈":"信任链", "資訊安全":"信息安全", "實機":"实机",
    "選取":"选择", "協助":"帮助", "按一下":"单击", "點選":"点击", "點擊":"点击",
    "開啟":"打开", "隱私權":"隐私", "隱私":"隐私", "搜尋":"搜索", "憑證":"证书",
    "記憶體":"内存", "瀏覽器":"浏览器", "時間戳記":"时间戳", "上傳":"上传",
    "重新":"重新", "原始碼":"源代码", "迴圈":"循环", "超連結":"超链接",
}
pattern = re.compile("|".join(map(re.escape, sorted(TERMS, key=len, reverse=True))))


def simplified(text):
    text = pattern.sub(lambda m: TERMS[m[0]], text)
    buf = ctypes.create_unicode_buffer(4 * len(text) + 4)
    if not ctypes.windll.kernel32.LCMapStringEx("zh-CN", 0x02000000, text, -1, buf, len(buf), None, None, 0):
        raise ctypes.WinError()
    return buf.value


def load(files):
    result = {}
    for file in files:
        for n, line in enumerate(file.read_text(encoding="utf-8-sig").splitlines(), 1):
            if not line.strip() or line.startswith("#"):
                continue
            row = [s.replace(r"\n","\n").strip() for s in line.split("|")]
            if len(row) not in (3, 4) or not all(row):
                raise ValueError(f"{file.name} line {n} {line}")
            key, en, ja, *cn = row
            phrases = [en, ja, cn[0] if cn else simplified(key)]
            args = lambda s: sorted(re.findall(r"\{\d+\}", s))
            if not all(args(s) == args(key) for s in phrases):
                raise ValueError(f"{file.name} placeholders {n} {key}")
            if key in result and result[key] != phrases:
                raise ValueError(f"{file.name} duplicate {n} {key} {result[key]} {phrases}")
            result[key] = phrases
    return result


def js(words):
    raw = json.dumps(words, ensure_ascii=False, separators=(",", ":"))
    # 相同字典也會內嵌到 Cloudflare 單檔頁面。
    return "window.BQWords=" + raw.replace("<", r"\u003c").replace(">", r"\u003e") + ";\n"


def build():
    import sys
    sys.path.insert(0, str(ROOT))
    from catalog import ALL_SPECS
    from guide_data import TOPICS
    words = load(sorted(HERE.glob("*.psv")))
    for spec in ALL_SPECS:
        if spec.note.startswith("可依") and spec.note.endswith("查詢" + spec.title + "。"):
            keys = spec.note[2:].split("查詢")[0].split("、")
            en, ja, cn = words[spec.title]
            words[spec.note] = [
                f"Find {en} by " + ", ".join(words[k][0] for k in keys) + ".",
                "・".join(words[k][1] for k in keys) + f"で「{ja}」を検索できます。",
                "可按" + "、".join(words[k][2] for k in keys) + f"查询{cn}。",
            ]
        for key in (spec.title,spec.note,*spec.fields.values()):
            if re.search("[一-龥]",key) and key not in words:
                raise ValueError(f"{spec.table} untranslated {key}")
    for _, _, _, title, *_ in TOPICS:
        if title in words or not re.search("[一-龥]", title):
            continue
        parts = [v.strip() for v in title.split(" · ")]
        if any(re.search("[一-龥]", p) and p not in words for p in parts):
            raise ValueError(f"Untranslated manual entry: {title}")
        words[title] = [" · ".join(words[p][lang] if p in words else p for p in parts)
                        for lang in range(3)]
    (ROOT / "web" / "words.js").write_text(js(words), encoding="utf-8", newline="\n")
    print("Local translations", len(words))


if __name__ == "__main__":
    build()
