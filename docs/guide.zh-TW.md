# NAIS 使用指南

[English](guide.md) | [繁體中文](guide.zh-TW.md)

安裝與設定請先閱讀 [README](../README.zh-TW.md)。下列指令使用 `nais`；
若從原始碼目錄執行，Windows 請改用 `.\nais.cmd`，macOS/Linux 請改用 `./nais.sh`。
選單名稱保留英文，以便對照介面。

## 技能

設定預設選取完整 NVIDIA 技能目錄。選擇 **Browse/search and select skills**
可挑選部分技能，或選擇 **No NVIDIA skills** 略過目錄下載與更新檢查。
也可在自訂選擇器中不選任何技能並完成設定。NAIS 內建工作流程技能仍會安裝。
使用方向鍵移動、Space 選取、直接輸入文字搜尋，按 Ctrl-D 完成。
純文字終端機提供編號選項；依序輸入 `/clear` 與 `/done` 可確認空白選取。
變更技能子集會移除未選取且由 NAIS 管理的技能；自訂及未受管理的技能會保留。
若受管理的技能有本機修改，系統會阻止覆寫。

套用前，可在設定過程中選擇 **Back** 返回上一題。第一個設定不提供 Back；
後續文字欄位提供 **Enter value / Back**，技能樹也有 **Back** 按鈕。
已完成的設定會保留在目前問題上方。修改某項設定時，系統會隱藏其過時答案，
並保留先前有效的答案。變更選項也會更新相依問題。

在 **Apply this configuration?** 選擇 **Review details**，即可開啟設定及目前值的可編輯清單。
選取設定可直接修改；未修改的答案會保留，新增必要欄位則會另外詢問。
編輯問題沒有 Back 選項，完成後會返回更新後的詳細設定。**Done** 返回確認選單。
Ctrl+C 或 Cancel 會離開，且不套用提出的設定。

```sh
nais skills list --search "dataframe GPU"
nais skills check
nais skills check --force
nais skills upgrade --revision EXACT_APPROVED_COMMIT
nais skills rollback
```

瀏覽技能目錄需要連線至 GitHub。啟用自動更新檢查後，每次啟動會檢查更新，並使用 24 小時快取。
檢查不會自動升級；套用前必須核准顯示的版本。回復舊版本也需要核准。

請在 `.nais/custom-skills` 編輯自訂技能的原始版本，再重新設定以更新安裝副本。
避免直接編輯代理程式資料夾中的受管理副本。

## 介面

啟動時選擇介面，或使用 `start --ui cli`、`--ui desktop`、`--ui browser`。
選單只會列出支援的選項。

| 設定 | 可用介面 |
|---|---|
| Codex 或 Claude Code，未使用模型代理服務 | CLI；Windows/macOS 本機桌面 |
| OpenClaw，未使用模型代理服務 | CLI；Gateway 瀏覽器儀表板 |
| OpenResearch 工作區，未啟用 Switchyard | CLI；瀏覽器儀表板 |
| 已啟用 Switchyard | 僅 CLI |
| Relay，未啟用 Switchyard | CLI；OpenResearch 瀏覽器儀表板 |

受管理的模型代理服務支援 Codex 與 Claude Code，不支援 OpenClaw。
桌面應用程式保留自己的供應商設定與 token 統計。

代理程式在啟動 NAIS 的機器上執行。TP-1 作業提交等遠端運算目標，與代理程式所在位置是分開的設定。

## 模型路由與驗證

在 `configure` 啟用 Switchyard，再選擇配方：

| 配方 | 需要選擇的模型 |
|---|---|
| Plan/worker | 規劃模型與執行模型 |
| Adaptive stage | 高能力模型與高效率模型 |
| Single model | 單一目標模型 |
| Task classifier | 高能力模型、高效率模型與分類模型 |
| Escalation | 高能力模型、高效率模型與升級判斷模型 |
| Composite | 高能力模型、高效率模型與層級分類模型 |
| Advisor gate | 執行模型與顧問模型 |
| Custom TOML config file | 自訂部署中的公開路由 |

Plan/worker 在辨識到編輯／寫入操作後交接，不會啟動不同的代理程式。
分類與顧問模型會增加模型呼叫，且需支援所要求的判定格式。
內建配方共用一個上游連線；若需不同供應商，請使用自訂部署。

若端點需要金鑰，請在設定前先設定憑證環境變數。設定程序會列出端點提供的模型；
若探索失敗，可重試或手動輸入。模型出現在清單中，不代表已確認適合你的工作負載。
公開路由別名預設為 `nais/research`。推理程度依模型角色設定；選擇 `default` 可保留代理程式／供應商的選擇。

直接啟動與僅使用 Relay 的工作階段會保留代理程式原生驗證。
API 路由則需要端點接受的憑證。

### Codex 網頁登入

僅使用 Codex 的 Switchyard 專案，可先在代理程式所在機器執行 `codex login`，
再於設定中選擇 **Codex web login (saved ChatGPT session)**，不需要 API 金鑰環境變數。
所有路由目標必須使用相同的 OpenAI 登入。此模式支援 CLI，包含 Relay 加 Switchyard；
混用不同代理程式的專案請改用 API 金鑰／無驗證設定。

### 自訂部署

輸入獨立的 schema-1 TOML 檔，可使用絕對路徑或相對於專案的路徑。
設定程序會讀取其公開路由並直接使用，不會改寫檔案。
模型定義與上游憑證由該檔案負責。Relay 合併片段不是獨立部署檔。

請確保執行 NAIS 的機器可存取該檔案。修改後重新啟動 Switchyard；
若選定的路由有變，也需重新設定。執行 `nais doctor` 可進行可用的試跑檢查。

範本位於 `nais/config/switchyard/`。驗證前請替換端點／模型佔位值，並設定參照的環境變數：

```sh
switchyard-server --config nais/config/switchyard/stage.toml --dry-run
```

NAIS 管理工作階段中的本機回送位址 Switchyard 服務，並在離開時停止服務。
設定的供應商 URL 指向上游模型服務。

## 可觀測性與用量

啟用 Relay 可設定模型流量可觀測性。預設僅記錄中繼資料；完整提示詞／回應擷取需要明確選擇。
產生的設定位於 `.nais/models/`。Relay 加 Switchyard 的請求路徑為：
代理程式 → Relay → Switchyard → 供應商。目前整合版本為 Relay 0.11.2 與 Switchyard 0.4.0。

結束時，受追蹤的工作階段會顯示各模型的供應商回報 token 數及專案累計值。
快取計數已包含在輸入中，推理計數已包含在輸出中；Switchyard 統計也包含路由與顧問呼叫。
計數與模型 ID 儲存在 `.nais/usage/sessions/`。供應商缺漏欄位或工作階段中斷可能造成統計不完整；
總量不是費用估算。未啟用這兩項整合的直接啟動，不會提供 NAIS token 統計。

模型追蹤不會自動追蹤實驗作業。

## OpenResearch

設定時選擇 **Research workspace = OpenResearch**。在終端機模式下，NAIS 會為 Codex
或 Claude Code 載入專案內的 OpenResearch CLI 技能。OpenResearch 負責研究專案、實驗樹、
執行、日誌及提交。缺少 `orx` 或技能衝突時會停止啟動。不支援 OpenClaw 終端機整合。

瀏覽器模式請在關閉 Switchyard 的情況下執行 `nais start --ui browser --host codex`
（或 `--host claude`）。Relay 可保持啟用。於儀表板開啟專案，並選擇啟動時顯示的後端；
其他後端不會繼承這個受管理的連線。

受管理的瀏覽器工作區將資料庫及代理程式帳號狀態儲存在 `.nais/openresearch/`。
需要時請在該處登入；不會複製全域登入資訊。請保持連接埠 4791 可用。
Ctrl+C 會停止工作區及受管理服務；關閉瀏覽器分頁不會停止它們。

## 研究與審查

`nais study init NAME` 會建立帶日期的執行資料夾。產生的檔案放在
`history/YYYY-MM-DD/<topic>/<run>/`；可重用資料放在 `reusable/`。
使用者明確要求的路徑優先。`.nais/` 儲存本機設定與執行狀態；勿將憑證放入任務產物。

[共用政策](agent-policy.zh-TW.md)定義 SDK 選擇、實驗隔離、有限預算及審查要求。
這些是代理程式指引，不是程序層級的沙箱或獨立預算強制機制。

```sh
nais review init my-change --files path/to/implementation.py
nais review check history/YYYY-MM-DD/my-change/RUN/review.json
```

檢查前請在產生的 JSON 中填寫發現與證據。檢查器驗證紀錄完整性、證據路徑及檔案雜湊，
不會執行測試或判定正確性。

TP-1 工具設定、參數及提交流程請見 [TP-1 API 參考](tp1-tools.zh-TW.md)。

## 疑難排解

- **設定選單無法使用：** 設定 `NAIS_PLAIN_PROMPTS=1`，改用純文字提示。
- **需要修復設定：** 執行 `nais configure`，接著執行 `nais doctor`。
- **Windows Switchyard 建置要求重新啟動：** 若 Microsoft Build Tools 要求重新啟動 Windows，
  請重新啟動後再次執行設定。設定程序可安裝缺少的 Rust/Cargo 與 C++ Build Tools；
  Microsoft 元件可能需要系統管理員核准。
- **受管理技能無法更新：** 重試前先檢查本機修改。若中斷的操作留下鎖定檔，
  請先確認沒有操作仍在執行，再移除鎖定檔。
- **看不到新的 TP-1 工具：** 啟動新的 NAIS 終端機工作階段。
  其他用戶端可透過 `nais tp1 config` 取得 MCP 註冊設定。

## 開發

執行必要的原始碼檢查：

```sh
python -m compileall -q nais tools
python bootstrap.py --help
```

執行 `python -m unittest discover -s tests -v` 及 `python tools/check_portability.py`。
CI 會在所有支援的平台執行這些檢查。使用 `python tools/check_wheel.py` 驗證建置的 Python 套件。
非互動設定可使用 `python -m nais.cli --project PATH configure --non-interactive CONFIG_JSON`。
