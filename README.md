# Blueprint Query

**[免安裝互動 Demo](https://blueprint-query-demo.pages.dev/)**　·　繁體中文　|　[日本語](docs/ja/README.ja.md)　|　[English](docs/en/README.en.md)

用 30 秒回答一個 SAP 採購問題。工廠 A（1100）和工廠 B（1200）共用哪個採購組織？

開啟「工廠對照」，點圖中央的 **P100**，就會看到「總公司採購」。再點「工廠與採購組織分配」，即可核對兩筆指派。Demo 使用虛構資料，無須 SAP 帳號。

[![工廠 A 與工廠 B 採購組織對照，點 P100 查看名稱，再核對 1100 與 1200 兩筆指派](docs/assets/plants-zh-Hant.gif)](https://blueprint-query-demo.pages.dev/?lang=zh-Hant)

## 企業資安與系統影響

| IT 審查項目 | 本機版的行為 |
|---|---|
| SAP 端安裝 | 無須安裝 SAP 端客製程式。需由管理員確認標準 ADT 服務和帳號權限。 |
| 讀取範圍 | 經 SAP ADT 唯讀擷取固定範圍的設定與物件目錄。更新前可查看預估筆數與時間，確認後才重新擷取。首次啟動自動讀取核心設定。 |
| 資料位置 | 快照存於本機 `local/`，可離線查詢。查詢不傳送資料到公開 Demo。更新會重新讀取 SAP，請考量主機負載及儲存空間。 |
| ABAP 原始碼 | 使用者另行確認後才依權限即時讀取。程式不將原始碼寫入本機快照、日誌或 HTML 檔。 |
| 連線與保護 | Windows 使用者帳號保護 `ADT.ini`。快照預設保留原值，請保護本機資料夾。新連線預設略過主機憑證驗證，正式使用前請啟用驗證並確認企業信任鏈。 |

## 顧問與 IT 可以一起查什麼？

- **組織與模組設定**　從公司代碼找工廠與採購組織，或核對請購單 ZR 對應的採購單 ZP。
- **客製程式影響**　開啟採購套件，在示範資料中追查哪些主程式引用 `ZMM_COMMON`。18 筆引用是待確認的清單，實際使用與測試範圍仍需訪談。
- **技術轉移**　顧問示範一次，客戶 IT 重查並記錄步驟、快照日期、結果與負責人。系統依 ECC 6.0 或 S/4HANA 選擇適用表與欄位，實際可讀範圍仍取決於後端服務、欄位與權限。

## 從原始碼啟動

1. 在 Windows x64 安裝含 Tcl/Tk 的 Python 3.10 以上版本。執行本機版只需標準函式庫。
2. 完整解壓原始碼，雙擊 **Blueprint Query.bat**，在本機設定視窗填寫已授權的連線資料。請將 `ADT.example.ini` 保持空白。
   - **SMICM** → **Goto → Services**（Shift+F1）。在 Active Services 查看 HTTPS 列的 **Service Name/Port**。網址只填 `https://主機:連接埠`，`44300` 是範例。若透過代理伺服器，請向 SAP Basis 確認對外網址。
   - **SICF** → 在「虛擬主機」輸入 `DEFAULT_HOST`，按 F8，展開 `default_host → sap → bc → adt`（ABAP Development Tools）。確認 `/sap/bc/adt` 及上層節點已啟用。未啟用或無權查看時，請洽 SAP Basis。
3. 選擇登入語言、主機憑證驗證與是否去識別化，再儲存。首次擷取後即可離線查詢。介面與 SAP 登入語言各自設定，支援繁中、英文、日文、簡中。

<details>
<summary>SAP 連線操作圖 · SMICM 與 SICF</summary>

首次設定可點圖放大，小螢幕請按「查看操作圖」。進入系統後，點左下角 **連線設定 → 查看操作圖** 即可重看。Windows 的「修改登入與擷取設定」視窗也有同一個按鈕。圖檔在本機開啟，保留尚未儲存的輸入內容。圖片是操作範例，實際服務狀態請在 SAP GUI 確認。

**SMICM**　選擇 Services，核對 HTTPS 連接埠。

![Goto 選單中的 Services](docs/assets/smicm-services.png)　![HTTPS 列的 44300 為範例](docs/assets/smicm-https.png)

**SICF**　展開服務樹，找到 ABAP Development Tools。

![default_host 下的 sap、bc 和 adt 節點](docs/assets/sicf-adt.png)

</details>

[四分鐘操作影片（繁中字幕）](https://youtu.be/bYBY81MYlzM)　·　[產品簡介 PDF 下載表單](https://blueprint-query-demo.pages.dev/?lang=zh-Hant&action=pdf)　·　[技術轉移](https://blueprint-query-demo.pages.dev/?lang=zh-Hant&action=transfer)

## 授權與作者

**Blueprint Query｜Created by Anderson**

企業內部 IT 與 SAP 顧問可依 [LICENSE](LICENSE) 免費用於日常查詢及專案技術轉移。介面、匯出清單與文件必須保留 `Created by Anderson`，禁止移除署名、白牌化及重新包裝轉售。

[Anderson Chen · LinkedIn](https://www.linkedin.com/in/anderson-chen-28b84181/)　·　[Email](mailto:anderson.chen.work@gmail.com)

## 開發與驗證

應用程式版本為 1.8.0。啟動檔使用已安裝的 Python。若需含執行環境的 Windows 版，請在已安裝完整 Python 的 Windows x64 電腦執行「建立可攜移機包.bat」，輸出會放在「發行」資料夾。

- [查詢表與欄位](查詢範圍.md)
- [模組參數對照](手冊參數對照.md)
- [離線測試與使用限制](驗證紀錄.md)

請勿將連線、憑證、快照、SAP 原始資料或含有客戶資訊的畫面提交至儲存庫或公開議題。
