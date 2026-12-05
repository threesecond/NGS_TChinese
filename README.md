# NINJA GAIDEN Σ 繁體中文化模組

> **Traditional Chinese (繁體中文) Localization Mod for *NINJA GAIDEN Σ* (NINJA GAIDEN: Master Collection, Steam PC)**
>
> - **純繁體中文化**：不含任何角色服裝、模型或外觀 Mod。
> - **不修改任何原版遊戲檔案**：以代理 `dinput8.dll` 在記憶體中改寫文字，並在遊戲讀取 databin 時替換字型、圖片與文字資源；刪除檔案即可完全移除。
> - **替換日文模式**：遊戲文字語言設為「日文」時顯示繁體中文，英文等其他語言不受影響；語音可照常選擇英語或日語。

### 檔案下載
> **[前往 Releases 頁面下載最新版安裝包](https://github.com/threesecond/NGS_TChinese/releases/latest)**
>
> 一般玩家請直接從 Releases 下載打包好的壓縮檔，**無須**下載本頁原始碼（`Code → Download ZIP`）。
>
> 另有 [Nexus Mods 版](https://www.nexusmods.com/ninjagaidenmastercollection/mods/559)（解壓即用、可用 Vortex 安裝，不做原版校驗，相容性請自行排除）。
>
> 安裝包採差異補丁格式，**不含任何原版遊戲素材**，安裝時會從您電腦上的原版遊戲資料產生中文化檔案，因此需要**未修改的 Steam 原版遊戲**。

---

## 實機畫面預覽

### 裝備選單與道具說明
![裝備選單與道具說明](screenshots/01_equipment_menu.jpg)

### 秘傳書與招式指令
![秘傳書與招式指令](screenshots/02_secret_scroll.jpg)

### 日記與信件
![日記與信件](screenshots/03_diary.jpg)

### 苦無信件
![苦無信件](screenshots/04_kunai_letter.jpg)

### 村正商店對話
![村正商店對話](screenshots/05_muramasa_shop.jpg)

### 繁中重繪地圖（維戈爾帝都導覽地圖）
![繁中重繪地圖](screenshots/06_vigoor_map.jpg)

### 漢字字表總覽（32×32 點陣 / 2048 格，藍底為新增的繁體中文用字）
![漢字字表總覽](screenshots/font_atlas_overview.png)

---

## 繁體中文化範圍

全遊戲文字共 3,403 筆，其中 819 筆為數字、符號、指令字串等不需翻譯的項目。

| 類別 | 涵蓋內容 | 數量 |
| :--- | :--- | :--- |
| **主程式文字表（GetText）** | 系統訊息與確認、道具名稱與說明、選項、魔神文獻、商人對話、章節名稱與導言、提示、任務模式、生存模式、秘傳書、古書、主選單與難度、影片字幕等 | 1,494 筆 |
| **武器招式表** | 全武器招式名稱與出招條件 | 449 筆 |
| **PC 版系統訊息** | 主程式內不經文字表的硬編碼字串（解鎖訊息等） | 40 筆 |
| **資源文字（MESSTR）** | 武器／道具名稱與說明、取得訊息、服裝名稱與說明、章節、區域樓層名、地點名、曲名等 | 809 筆 |
| **場景互動文字** | 場景內調查、機關提示、日記與任務模式場景文字 | 359 筆 |
| **即時演算過場字幕** | 劇情過場對話字幕 | 252 筆 |
| **全遊戲地圖圖片** | 全 50 張探索地圖，擦除日文後以霞鶩文楷 TC 重繪地名 | 50 張（234 筆標註） |
| **介面圖片** | 開機版權警告畫面、選項畫面的「亮度」「攻擊」圖片 | 3 處 |
| **字型** | 遊戲點陣字型的所有漢字格以思源黑體繁中 Bold 重繪，並補入 516 個繁體中文用字 | — |

譯名與用語沿用姊妹作 [Ninja Gaiden Black 繁體中文化（NGB_TChinese）](https://github.com/threesecond/NGB_TChinese)的術語表；兩作共通的文字（1,828 筆）直接沿用 NGB 譯文。

### 保留原文的項目
- **畫面下方按鈕說明列**：該處使用的字型沒有漢字，原版日文模式也顯示英文，因此維持英文。
- **選單標題列圖片**：原版只有英文／歐語版本的圖片，沒有日文版，維持原樣。

---

## 安裝前準備

1. **原版遊戲**：Steam 版 **NINJA GAIDEN: Master Collection** 的 *NINJA GAIDEN Σ*。
   - 安裝程式會比對原版資料的 SHA-256；若 Steam 更新造成遊戲檔案改變，安裝程式會中止，主程式文字修補也會自動停用（遊戲仍可正常啟動），需等待本模組更新。
2. **關閉遊戲**：安裝或移除前請先關閉遊戲。

---

## 安裝方式

1. 至 **[Releases 頁面](https://github.com/threesecond/NGS_TChinese/releases/latest)** 下載最新版的 `NGS_TChinese_v*.zip`，解壓縮到任意資料夾。
2. 雙擊 **`install.bat`**。安裝程式會從 Steam 設定自動尋找遊戲資料夾；找不到時會跳出視窗請您選取 `NINJA GAIDEN SIGMA.exe`。
3. 確認畫面列出的動作後輸入 `Y` 開始安裝（數秒內完成）。
4. 照常從 Steam 啟動遊戲，在遊戲選項中將**文字語言設為日文**，即會顯示繁體中文。

<!-- TODO：確認 Master Collection 設定文字語言的實際位置後補上。 -->

### 移除

關閉遊戲後雙擊 **`uninstall.bat`**。移除程式依安裝紀錄（`NGS_TChinese\installed.json`）刪除 `dinput8.dll` 與 `NGS_TChinese\` 資料夾。

---

## 技術說明：安裝程式做了什麼？

發布包**不含任何原版遊戲資料**。安裝程式讀取您電腦上的原版 `databin\databin`，取出需要的項目，套用只含異動位元組的差異補丁（`NGSP v1`），驗證成品的 SHA-256 後壓縮寫入 `NGS_TChinese\data\`。原版 `databin` 與主程式都不會被修改。

| 遊戲資料夾內的位置 | 檔案 | 說明 |
| :--- | :--- | :--- |
| `dinput8.dll` | 代理 DLL | 遊戲原本沒有此檔。啟動時把主程式內日文欄的字串指標改指向中文字串、替換主漢字字型的字集，並在遊戲讀取 `databin` 時以 `NGS_TChinese\data\` 的資料取代對應項目（只攔截主程式匯入的檔案讀取函式，不改寫程式碼）；呼叫 `DirectInput8Create` 時轉送給系統的 `dinput8.dll`。 |
| `NGS_TChinese\text.tsv` | 主程式文字譯文 | 由 `dinput8.dll` 讀取。 |
| `NGS_TChinese\charset36.txt` | 主漢字字型的字集 | 必須和 `data\02771.z` 一起使用。 |
| `NGS_TChinese\ngs_tchinese.ini` | 設定檔 | `Enable=0` 可停用所有修補。重新安裝時保留您的設定。 |
| `NGS_TChinese\ngs_tchinese.log` | 執行紀錄 | 每次啟動時寫入，可用來確認修補是否成功、版本是否相符。 |
| `NGS_TChinese\installed.json` | 安裝紀錄 | 移除程式依此刪檔。 |
| `NGS_TChinese\data\02771.z` | 字型貼圖 | 漢字格以思源黑體 Bold 重繪並補入繁中用字。 |
| `NGS_TChinese\data\02784.z` | 資源文字（MESSTR） | |
| `NGS_TChinese\data\02773.z`、`02777.z` | 介面圖片 | 版權警告畫面、選項畫面圖片。 |
| `NGS_TChinese\data\NNNNN.z`（51 個） | 地圖 | 50 張日文版地圖（其中一張在 databin 內重複出現兩次）。 |
| `NGS_TChinese\data\NNNNN.z`（214 個） | 劇情文字 | 場景互動文字與過場字幕。 |

`NNNNN` 是 databin 的項目編號；`.z` 為 zlib 壓縮的完整項目。

### 與其他 Mod 共存
- **放在遊戲資料夾的其他 DLL Mod**：官方主程式會檢查遊戲資料夾內載入的 DLL 數量，多出來就直接結束（看起來像閃退）。本模組的 `dinput8.dll` 已處理自己；其他 DLL Mod（如 ReShade 的 `dxgi.dll`）可能會讓遊戲無法啟動。
- **會直接改寫原版檔案的 Mod**（例如 **NGBR**，NINJA GAIDEN Black 風格整合 Mod，會重建 `databin` 並更換主程式）：目前**不支援**。安裝程式會在校驗原版資料時中止；請先移除該 Mod 並透過 Steam「驗證遊戲檔案完整性」還原原版後再安裝。
- **`dinput8.dll`**：若遊戲資料夾已有其他 Mod 的 `dinput8.dll`，安裝程式會中止，不會覆蓋。

---

## 常見問題（FAQ）

**Q：進遊戲後還是英文？**  
A：請確認遊戲的文字語言設為**日文**。本模組替換的是日文欄位，英文模式不受影響。

**Q：還是日文，或只有部分變成中文？**  
A：請查看 `NGS_TChinese\ngs_tchinese.log`。若紀錄顯示版本不符，代表遊戲主程式已更新，需等待本模組更新；紀錄中的 `databin: serving 269 items` 表示資源替換正常。

**Q：中文字顯示成方塊或錯字？**  
A：`NGS_TChinese\charset36.txt` 與 `NGS_TChinese\data\02771.z` 必須是同一版本，請重新執行 `install.bat`。

**Q：啟動後遊戲立刻關閉？**  
A：請確認遊戲資料夾沒有其他 Mod 的 DLL（見「與其他 Mod 共存」），並查看 `ngs_tchinese.log` 第二行是否為 `module check: hidden from K32EnumProcessModulesEx`。

**Q：可以和其他也使用 `dinput8.dll` 的 Mod 一起用嗎？**  
A：**不行**。本模組靠遊戲資料夾裡的 `dinput8.dll` 載入，而 Nexus Mods 上有好幾個 Mod 也是用同名的 `dinput8.dll`。同一個資料夾只能放一個 `dinput8.dll`，後放的會蓋掉先放的，被蓋掉的那個 Mod 就不會生效；改名也沒用，遊戲只會載入名為 `dinput8.dll` 的檔案。
- 安裝程式發現遊戲資料夾已有別的 `dinput8.dll` 時會中止，不會覆蓋。
- 用 Vortex 或手動解壓 Nexus 版時，若出現檔案衝突，請只保留其中一個 Mod。
- 中文突然消失、`NGS_TChinese\ngs_tchinese.log` 也不再更新時，多半是其他 Mod 的 `dinput8.dll` 蓋掉了本模組：移除那個 Mod 後重新執行 `install.bat` 即可。

**Q：安裝時顯示「databin 項目 … 與本模組建置時的原版不同」？**  
A：遊戲已更新，或 `databin` 被其他工具修改過。可透過 Steam「驗證遊戲檔案完整性」還原；若是遊戲更新，請等待本模組更新。

---

## 專案結構與自行建置（開發者）

```text
.
├── README.md
├── LICENSE
├── dll/
│   ├── ngs_tchinese.c                 # 代理 dinput8.dll 原始碼（文字指標、字集修補與 databin 項目替換）
│   ├── ngs_tchinese.ini               # 設定檔範本
│   └── build.ps1                      # 以 zig cc 編譯 dinput8.dll
├── release_kit/                       # 發布包範本（install／uninstall 腳本、玩家用 README.txt）
├── screenshots/                       # 實機截圖與漢字字表總覽圖
├── translation/
│   ├── text_table.csv                 # 主翻譯表（原文、ID、譯文、狀態、備註；共 3,403 筆）
│   ├── ngs_zh_tw_translation.xlsx     # 翻譯表工作簿（翻譯稿／術語表／說明），人工校對用
│   ├── machine_translation.tsv        # 新增字串的機器翻譯初稿
│   ├── map_labels.json                # 50 張地圖的日文、譯文、擦除框與排版設定
│   ├── ui_images.json                 # 介面圖片的替換設定
│   └── ngb_reference/                 # NGB 繁中化的翻譯表與術語表（譯名統一用）
├── fonts/
│   └── OFL.txt                        # 字型授權（字型檔請另行下載，見下方）
└── tools/
    ├── databin.py                     # 讀取 databin 任一項目
    ├── font.py                        # 匯出原版字集與字型貼圖
    ├── text_table.py                  # 翻譯表擷取、xlsx 互轉、建置 text.tsv 與 02784.dat
    ├── story.py                       # 場景互動文字與過場字幕的解析與改寫
    ├── font_build.py                  # 產生中文字型貼圖與 charset36.txt
    ├── font_overview.py               # 產生漢字字表總覽圖（screenshots/font_atlas_overview.png）
    ├── map_tool.py                    # 地圖擷取、偵測日文、擦字重繪中文、打包
    ├── ui_tool.py                     # 介面圖片替換
    ├── test_dll.py                    # DLL 離線測試（不啟動遊戲）
    └── build_release.py               # 產生 NGSP 差異補丁並打包發布 ZIP
```

### 環境需求
1. Python 3.11 以上，並安裝套件：
   ```bash
   pip install pefile pillow numpy opencv-python-headless openpyxl ziglang
   ```
2. 在 `fonts/` 放入以下兩套開源字型（SIL OFL 1.1）：
   - `NotoSansCJKtc-Bold.otf`（[Noto CJK](https://github.com/notofonts/noto-cjk)）
   - `LXGWWenKaiTC-Medium.ttf`（[LXGW WenKai TC](https://github.com/lxgw/LxgwWenKaiTC)）

### 建置流程

以下 `<exe>` 為 `NINJA GAIDEN SIGMA.exe`、`<databin>` 為 `databin\databin`、`<遊戲目錄>` 為遊戲資料夾的路徑。

```powershell
# 1. 擷取（第一次或遊戲更新後）
python tools/font.py "<exe>" "<databin>" extracted/font          # 原版字集與字型貼圖
python tools/text_table.py extract "<exe>" "<databin>"           # 建立／合併 translation/text_table.csv

# 2. 翻譯（在 xlsx 校對後寫回 CSV）
python tools/text_table.py import-xlsx

# 3. 建置
python tools/text_table.py build "<databin>"                     # build/NGS_TChinese/text.tsv、build/mods/02784.dat 與劇情檔
python tools/font_build.py "<databin>" --preview                 # build/mods/02771.dat、build/NGS_TChinese/charset36.txt
python tools/map_tool.py extract "<databin>"
python tools/map_tool.py build                                   # 重繪 50 張地圖
python tools/map_tool.py pack "<databin>"                        # build/mods/ 地圖檔
python tools/ui_tool.py build "<遊戲目錄>"                         # build/mods/02773.dat、02777.dat
pwsh -NoProfile -File dll/build.ps1                              # dll/build/dinput8.dll

# 4. 離線測試（不啟動遊戲、不寫入遊戲目錄）
python tools/test_dll.py "<exe>" <測試資料夾>

# 5. 打包發布 ZIP（build/mods 只能有本次建置的成品）
python tools/build_release.py --version 1.0 --databin "<databin>"   # release/NGS_TChinese_v1.0.zip
```

修改譯文後須重跑 `text_table.py build` **與** `font_build.py`（新譯文可能用到新字），再以 `test_dll.py` 檢查。

---

## 授權與聲明

- **本專案程式碼、工具與翻譯稿**：採用 **[MIT License](LICENSE)** 授權。
- **思源黑體繁中（Noto Sans CJK TC Bold）**：遊戲字型與介面圖片繪製用，依 **SIL Open Font License 1.1** 授權。
- **霞鶩文楷 TC（LXGW WenKai TC Medium）**：50 張地圖地名重繪用，依 **SIL Open Font License 1.1** 授權。
- 完整字型授權條款見 [`fonts/OFL.txt`](fonts/OFL.txt)。
- 感謝原版 *NINJA GAIDEN Σ* 開發團隊 Team NINJA。

*NINJA GAIDEN* 為 Koei Tecmo 之註冊商標。本專案為非官方社群繁體中文化模組，與 Koei Tecmo、Team NINJA 無關。
