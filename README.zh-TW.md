# NAIS

[English](README.md) | [繁體中文](README.zh-TW.md)

NAIS 可在 Windows、macOS 與 Linux 上，為 Claude Code、Codex 和 OpenClaw
建立以 NVIDIA 技術為核心的研究專案。

## 功能

- **設定與啟動代理程式：** 在目前的機器上設定代理程式，並選用支援的終端機、桌面或瀏覽器介面。
- **NVIDIA 技能：** 瀏覽及安裝 [NVIDIA/skills](https://github.com/NVIDIA/skills)
  技能目錄，檢查更新並在核准後升級。原始碼與 Python 套件安裝皆包含 NAIS 內建工作流程技能。
- **研究工作流程：** 提供 NVIDIA SDK 選擇、實驗環境隔離、可重現性及實作審查的指引。
- **運算整合：** 設定本機或叢集執行環境，並透過原生 Taipei-1 工具處理登入、上傳、遠端編輯器及作業管理。
- **選用整合：** alphaXiv OpenResearch 管理實驗；NeMo Switchyard 處理模型路由；
  NeMo Relay 提供可觀測性及供應商回報的 token 用量。

## 安裝

### 從原始碼安裝

開啟已下載的儲存庫目錄並執行：

```powershell
# Windows
.\nais.cmd
```

```sh
# macOS / Linux
./nais.sh
```

原始碼安裝需要 Python 3.11 以上版本及 Git。若缺少 Python，Windows 安裝程式可提供
winget 安裝選項；Unix 安裝程式可使用已安裝的 uv。否則請先安裝 Python，再重新執行。
安裝尚未安裝的程式開發代理程式需要 Node.js LTS/npm。執行安裝程式前，NAIS 會先徵求核准。

## 設定

首次啟動會開啟設定精靈。首先選擇 **Project directory（專案目錄）**：
NAIS 會在此儲存 `.nais/project.toml`、安裝專案技能並啟動代理程式。
若要設定另一個專案，請選擇實際工作專案的資料夾，而非 NAIS 原始碼目錄。

新專案與既有專案使用相同的設定流程；若已有儲存的答案，系統會預先填入。
選用問題會依照你的選擇出現。以下保留英文選單名稱，方便對照目前的介面。

設定過程中，可選擇 **Back（返回）** 回到上一題；第一個設定以外的問題皆提供此選項。
在 **Agent hosts** 等核取方塊選單中，將游標移至 Back 並按 Enter 即可。
文字欄位提供 **Enter value / Back** 選項，技能選擇樹也有 Back 按鈕。
已完成的設定會保留在目前問題上方；修改時會隱藏已過時的答案。Ctrl+C 可取消設定。

### 代理程式與運算

![Local 表示在執行 NAIS 的機器上執行工作；Taipei-1 或 Other cluster 表示在選定的叢集執行工作。](docs/images/compute-targets.png)

- **Compute cluster（運算叢集）：** 決定實驗的執行位置。**Local** 使用執行 NAIS
  的機器，可以是筆電、工作站或伺服器；**Taipei-1** 使用原生 TP-1 工具；
  **Other cluster** 需要提供 SSH／存取資訊及該站點的執行程序。此選項不會移動代理程式或提交作業。
- **Job submission tool（作業提交工具）：** 本機或其他叢集可選擇 **python/bash**
  直接執行、**slurm** 排程作業，或選擇 **other** 並提供提交程序。
  Taipei-1 會自動使用原生提交流程。執行前仍需確認站點帳號、分區及限制。
- **Agent hosts（代理程式應用程式）：** 執行助理的應用程式，可選 Codex、Claude Code
  或 OpenClaw，且可複選。此設定與選擇模型或 GPU 不同。
- **Research workspace（研究工作區）：** **Standalone** 直接啟動代理程式並使用 NAIS
  指引；**OpenResearch** 透過 `orx` 加入專案與實驗管理。
  若希望由 OpenResearch 管理實驗執行、日誌及作業提交，請選擇此模式。

### NVIDIA 技能

技能提供 SDK 操作指引與工作流程，不會安裝 SDK 執行套件。預設選取完整 NVIDIA 技能目錄；
也可瀏覽／搜尋並選取部分技能，或選擇 **No NVIDIA skills（不安裝 NVIDIA 技能）**。
自訂選擇器也允許不選任何技能。選擇不安裝會略過目錄下載及更新檢查，但仍保留 NAIS 內建工作流程技能。

變更選取項目時，系統會移除未選取且由 NAIS 管理的 NVIDIA 技能，同時保留自訂技能並保護本機修改。
選用的啟動時更新檢查使用 24 小時快取；更新安裝前需要核准。

### 模型基礎設施

此處決定如何處理代理程式的模型請求。基本設定可將兩項整合都關閉，沿用代理程式原有的模型與登入方式。

- **NeMo Relay：** 提供模型流量可觀測性及回報的 token 用量。
  單獨使用 Relay 時會保留原生模型選擇與驗證方式，除非另外指定上游 URL。
- **NeMo Switchyard：** 在模型之間路由請求。可選單一模型、規劃／執行，或高能力／高效率模型的自適應路由等配方。
  Switchyard 目前僅支援 CLI 工作階段。
- **Upstream connection and authentication（上游連線與驗證）：** 供應商 URL 是 Switchyard
  呼叫的模型服務，可使用代理程式預設值或相容的自訂端點。API 金鑰模式要求填寫環境變數名稱，而非金鑰本身。
  僅使用 Codex 的專案，也可先執行 `codex login`，再選擇 **Codex web login**。
  無驗證模式適用於接受未驗證請求的端點。
- **Models and route（模型與路由）：** 選擇配方所需的上游模型。公開路由 ID 預設為
  `nais/research`，是代理程式呼叫的別名。Reasoning effort 設定各角色要求的推理程度；
  `default` 保留代理程式／供應商的選擇。已有 Switchyard 部署時，可使用自訂 TOML 檔。

配方與自訂部署詳見[模型路由與驗證](docs/guide.zh-TW.md#模型路由與驗證)。
NAIS 管理的代理服務支援 Codex 與 Claude Code。

### Relay 可觀測性

啟用 Relay 後可設定此項。選擇 **Disabled** 不匯出追蹤資料、**Local** 儲存至本機、
**OpenTelemetry collector** 傳送至收集器，或選擇 **Both** 同時使用兩者。
收集器模式需要端點，並可選填憑證環境變數名稱。完整提示詞／回應擷取需要另外明確啟用；
保持關閉時僅記錄中繼資料。不匯出追蹤資料時，仍可統計供應商回報的 token 用量。

### 桌面捷徑

在圖形桌面環境中，可選擇建立捷徑，用來開啟此專案的 NAIS 終端機啟動選單。
這不代表選擇代理程式的桌面介面。

### 檢視與套用

在 **Apply this configuration?（套用此設定？）** 選擇：

- **Review details（檢視詳細設定）：** 查看設定及目前值，選取答案即可直接修改。
  編輯問題沒有 Back 選項；確認後會返回更新後的詳細設定。未修改的答案會保留，
  新增的必要欄位會依需要詢問。選擇 **Done** 返回套用選單。
- **Apply（套用）：** 儲存 `.nais/project.toml` 並繼續安裝。
- **Cancel（取消）：** 不套用這次提出的設定。

完成設定後，再次執行啟動器即可啟動代理程式並選擇支援的介面。
日後若要重新設定，Windows 執行 `.\nais.cmd configure`；macOS/Linux 執行 `./nais.sh configure`。

## 常用指令

將下列指令接在啟動器之後：

| 指令 | 用途 |
|---|---|
| `start` | 選擇代理程式與介面 |
| `start --ui cli` | 啟動終端機工作階段 |
| `configure` | 逐項設定專案並檢視變更 |
| `doctor` | 檢查設定及相依套件 |
| `skills list --search "dataframe GPU"` | 搜尋技能目錄 |
| `skills check` | 檢查技能更新 |
| `study init my-study` | 建立研究資料夾 |
| `uninstall` | 移除受管理的檔案，保留研究與設定 |

例如：執行 `.\nais.cmd doctor` 或 `./nais.sh doctor`。
未提供參數時，啟動器會開啟設定精靈或啟動選單。

## 文件

- [使用指南](docs/guide.zh-TW.md)：技能、介面、模型路由及疑難排解
- [TP-1 工具 API](docs/tp1-tools.zh-TW.md)
- [研究與環境政策](docs/agent-policy.zh-TW.md)
