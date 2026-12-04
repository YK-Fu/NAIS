# TP-1 工具

[English](../nais/tp1-tools.md) | [繁體中文](tp1-tools.zh-TW.md) · [使用指南](guide.zh-TW.md)

同一個 MCP 伺服器也提供 `nais_environment()`，不需連線參數即可唯讀探索本機環境。
回報內容包含作業系統／架構、WSL、用戶端路徑、設定的運算目標、圖形介面／資源配置線索，
以及可能的 TP-1 登入節點。它不會開啟瀏覽器、修復設定、連線或提交作業。
CLI 可使用 `nais environment` 或 `nais tp1 call nais_environment --arguments '{}'`。
實際 TP-1 驗證及 Slurm 檢查仍由 `tp1_preflight` 負責。

NAIS 透過本機 stdio MCP 伺服器（協定 2025-06-18）提供 `tp1_preflight`、`tp1_login`、
`tp1_upload`、`tp1_editor` 及 `tp1_submit`。不需 HTTP 接聽服務或額外 Python 相依套件。
工具探索在本機進行，不會連線至叢集。

NAIS 啟動 Codex／Claude **終端機**時，會提供限於該工作階段的 MCP 註冊，
包含 Relay 與 Switchyard 終端機啟動。既有工作階段需重新啟動。
桌面應用程式、OpenClaw 及 OpenResearch 瀏覽器後端使用自己的工具設定：
請執行 `nais tp1 config` 取得註冊資訊，再透過該應用程式支援的方式加入。
這不會變更全域代理程式設定。伺服器在其程序所在的機器執行；
Windows 圖形應用程式應使用 Windows 原生伺服器，從 WSL 操作時亦然。

使用 `nais tp1 tools` 查看結構定義。不支援 MCP 的主機可使用相同 API：

```sh
nais tp1 call tp1_login --arguments @login.json
nais tp1 serve
```

`login.json` 內容為 `{"host":"trdc01.taipei-1.dev","username":"YOUR_USER"}`。
指令也接受行內 JSON。原始碼目錄可用 `python -m nais.cli` 取代 `nais`；
`--project PATH` 應放在 `tp1` 之前。Python API 為
`nais.tp1_mcp.call(project_path, tool_name, arguments)`。

所有 TP-1 操作都需要使用者授權的任務，並明確提供 SSH 主機與 Linux 使用者名稱。
連線前會確認原生 SSH 設定符合要求的主機名稱／帳號，以及已安裝的 cloudflared 代理與憑證路徑。
缺少的項目會建立；目標項目不符時，會先在 SSH 設定旁建立逐位元組相同的備份再替換。
符合的受管理項目不會變更。無關項目會保留，包含共用 Host/Match 區塊內的其他別名。
精確目標項目會排在萬用字元／Include 預設設定之前。

工具使用原生憑證儲存區、批次模式及嚴格主機金鑰檢查，並驗證遠端使用者名稱。
token、OTP 或瀏覽器驗證輸出不會進入工具結果或歷史紀錄。
遠端帳號需要 Python 3.11 以上版本以執行輕量主機操作；這是主機工具，不是實驗環境。

每個操作都會執行共用前置檢查：修復 SSH 設定、檢查必要軟體／擴充套件，並驗證遠端帳號。
缺少軟體時會回報下一步，不會安裝應用程式或擴充套件。
`tp1_preflight(operation="login"|"upload"|"editor"|"submit", ...)`
可單獨執行這些檢查，不執行所要求的工作。原生提交會載入站點 Slurm 模組，
探索目前分配及限制。只有選用的 OpenResearch 後端需要轉接器設定。

所有操作皆接受選用的 `email`。SSH 回報驗證失敗時，工具會在開始上傳、
開啟編輯器視窗或標記提交嘗試之前，回傳 `status="user_action_required"`。
若已提供 email，會開啟偏好的瀏覽器；否則會要求呼叫瀏覽器登入操作。
SSH 檢查期間，cloudflared 憑證 Match 指令本身也可能啟動 SSO。
email／驗證碼／MFA 都在瀏覽器輸入。驗證完成後，呼叫端需重新執行操作，並再次驗證存取。
工具不會自動重試會變更狀態的操作。若上傳或提交已開始才失敗，仍需檢查部分傳輸或核對作業。

WSL 下的 NAIS 瀏覽器連結與 TP-1 cloudflared 憑證／token 提示會開啟 Windows 預設瀏覽器。
私有的 `~/.local/share/nais/browser/xdg-open` 橋接程式及 TP-1 SSH 指令的 PATH
會轉送 cloudflared 直接呼叫的 xdg-open。需要可用的 Windows PowerShell 互通功能。
WSL 保留自己的 SSH 金鑰／憑證；瀏覽器交接不會切換 SSH 用戶端。
缺少互通功能時會回報需要介面交接，不會改用 Linux 瀏覽器。

主機金鑰變更／信任未知及網路失敗有各自的錯誤碼，不會觸發工具的瀏覽器登入處理。
驗證失敗輸出只在記憶體分類，不會回傳，以免洩漏持有者 URL 或 token。

- `tp1_login`：`action="configure"` 僅確認 SSH 設定，不連線。
  `action="check"` 確認設定並探測 SSH 身分。`action="browser"` 使用提供的註冊
  `email`，為文件指定的主機開啟 Edge／Chrome。email 表單、OTP 與 MFA 由使用者在瀏覽器處理；
  工具不會提交 email 表單或驗證碼。設定的 Cloudflare Match 指令會依站點程序在連線時取得 SSH 憑證。
  子程序失敗輸出不會公開，因為 Cloudflare 可能印出持有者 URL。
  未知 SSH 錯誤需在用戶端診斷，不應盲目重試。尚不存在的簡單別名預設對應
  `trdc01.taipei-1.dev`。若要改寫已指向其他位置的別名，請明確使用
  `action="configure", hostname="..."`。email 不會寫入 SSH 設定，也不會用來推測 Linux 帳號。
  SSH 與 cloudflared 必須事先安裝；缺少用戶端時會在修改設定前回報。
  原生 Windows 與 WSL 設定彼此獨立。
- `tp1_upload`：`source` 是本機絕對路徑；`destination="home"` 或既有遠端目錄的絕對路徑。
  複製時保留來源的檔名／目錄名，絕不覆寫既有目標。優先使用原生 Unix rsync，否則使用原生 SFTP。
  會先檢查 rsync 能力；舊版若不支援受保護的遠端參數，會在傳輸前改用 SFTP。
  SFTP 本機路徑使用原生用戶端引號規則，包括字面括號的平台差異處理。
  不會借用 WSL 憑證。拒絕符號連結及特殊檔案。來源與目標的完整 SHA-256 清單用來驗證內容。
  會檢查檔案系統剩餘空間，但使用者配額明確標示為未驗證。
  失敗時會保留部分目標；重試前需先檢查，且續傳需要另行授權。
  傳輸時來源變更會造成雜湊失敗。檔案雜湊清單不保證中繼資料及空目錄的保留。
- `tp1_editor`：`application="vscode"|"cursor"`；`folder="home"` 或既有資料夾的絕對路徑。
  使用編輯器自己的 Remote-SSH 擴充套件並開啟新的原生視窗。
  結果會區分 SSH 驗證、編輯器介面驗證及 Slurm 終端機驗證。
  首次終端機／設定檔設定仍依 `skills/tp1-editor/references/manual.md`；開啟編輯器不會配置節點。
  macOS 即使 PATH 未設定，也會探索標準應用程式套件內的 CLI 路徑。
  Linux 啟動編輯器需要圖形工作階段；無圖形介面時會回報需要介面交接。
  WSL 開啟 Windows 編輯器視窗時使用 Windows 原生工具伺服器。
- `tp1_submit`：優先使用的原生 Slurm SSH 提交工具，不依賴 OpenResearch。
  安裝工具本身不代表授權提交作業。

在原始碼目錄執行 `python tools/check_portability.py`，可離線檢查原生 MCP／JSON 進入點、
SSH 設定、瀏覽器／編輯器分派、上傳選擇、提交用戶端狀態及 Git 更新檢查。
CI 在 Windows、macOS、Linux 執行此檢查。測試中的外部瀏覽器／編輯器／叢集操作使用模擬；
通過不代表已驗證實際登入、圖形介面可用性或作業執行。

上傳與提交結果儲存在帶日期的 `history/` 執行資料夾。上傳會記錄預期清單。
`.nais/tp1-submissions/` 的提交狀態可跨程序重新啟動保留；勿刪除它來重試狀態不明的作業。

## 原生提交（預設）

新請求預設使用 `backend="native"`，未安裝 OpenResearch 也可使用，不需要 `.nais/tp1.json`
或 `orx`。既有請求 ID 保留原始後端，包括較舊的轉接器紀錄。
工具會拒絕明確變更後端；不可建立另一個請求來繞過尚未釐清的嘗試。

準備一份具有 Bash shebang、且不含 `#SBATCH` 指示的 Bash 腳本。腳本會在批次節點執行；
分散式任務可依需要使用 `srun`。SDK 選擇、工作負載環境驗證及研究總預算仍是代理程式的責任；
工具控制的是單次 Slurm 資源配置，不是腳本內的任意指令。

```json
{
  "host": "trdc01.taipei-1.dev",
  "username": "YOUR_USER",
  "action": "prepare",
  "request_id": "unique-job-id",
  "job": {
    "script": "/absolute/local/job.sh",
    "partition": "auto",
    "nodes": 1,
    "gpus": 1,
    "wall_time_minutes": 1,
    "total_budget_minutes": 1
  }
}
```

Windows 的 `script` 請使用 Windows 絕對路徑；也可改用 `workload` 指定遠端 Bash 檔的絕對路徑。
兩者必須擇一，檔案上限 1 MiB。選用欄位包括每個任務的 `cpus`（預設 1）、
每個節點的 `memory_mb`（預設 1024）、遠端絕對路徑 `working_directory`（預設家目錄）、
`account` 與 `qos`。每個要求的節點配置一個任務；`gpus` 是每個節點的數量。
未知欄位、無效預算及內嵌排程指示都會被拒絕。

`partition="auto"` 優先選擇群組符合遠端帳號，且目前節點資源可滿足請求的已分配分區。
`assigned` 禁止退回共用分區；也接受明確指定的已分配分區名稱。
共用分區要求使用整個節點的 GPU 數，並會回報目前的時間／搶占／寬限政策。
不會默默增加資源。容量未知或忙碌時會回報，讓使用者明確決定排隊、等待或修改；
可用性檢查不會預留節點。

準備階段會正規化換行，在遠端帳號的 `~/.local/state/nais/tp1-jobs/<token>/`
儲存腳本快照、檢查 Bash 語法，並呼叫 `sbatch --test-only`，不會配置作業資源。
請檢視回傳的計畫與警告。提交已授權計畫時，使用相同的 host、username、request_id，
指定 `action="submit"` 並省略 `job`。系統會重新檢查腳本雜湊及目前資源。
明確的 Slurm 資源旗標會取代繼承的 `SBATCH_*` 環境變數，這些變數會被清除。
重新排隊已停用，每個請求只允許一次提交嘗試。

嘗試後請使用 `action="status"`，尤其是連線中斷時。
本機與遠端紀錄，加上唯一排程名稱，可核對排隊與記帳系統中的作業。
查無紀錄不代表中斷的提交沒有建立作業。勿刪除紀錄或盲目重試。
原生 `job_id` 是 Slurm 的數字識別碼。

`action="logs"` 回傳各 `slurm.out`／`slurm.err` 最後 64 KiB，附路徑、位元組數及截斷標記；
日誌內文不會自動複製到本機稽核歷史。`action="cancel"` 只會在檢查排程擁有者／名稱後取消已記錄的作業。
準備好的計畫可直接取消，不需呼叫排程取消。對執行中作業的取消回應只代表已提出要求，
不代表作業已終止；請再次查詢狀態。

原生提交回應區分 `submission_phase`（請求生命週期）及 `job_state`（觀察到的排程狀態）。
有 `job_state` 時，`status` 會依照該值，因此已取消／完成的作業不會只顯示為已提交。

## 選用的 OpenResearch 提交轉接器

由 OpenResearch 管理的工作，準備時請明確使用 `backend="openresearch"`。
後續呼叫可省略 backend，系統會保留原始管理者。已嘗試的 OpenResearch 請求不可退回原生提交。

`nais tp1 orx-adapter --config PATH` 提供有限範圍的 OpenResearch 診斷轉接器。
設定會固定 `host`、`username`、已分配的 `partition`、`experiment_id`、本機 Git `source`
及 `commit`。只接受一個節點、一張 H100、一分鐘執行上限及一分鐘總預算。
它會重新檢查已分配的 Unix 群組與閒置分區、驗證來源提交版本、保留準備好的計畫，
且僅透過 `orx exp run --backend slurm` 啟動。
所設定的 OpenResearch 版本必須使用 `--no-requeue` 提交（已驗證 v0.2.31）。
不會加上 `--force` 或盲目重複啟動。

轉接器 `job_id` 明確標記為 `id_type="openresearch_run"`，代表所屬 OpenResearch 執行，
不是 Slurm 作業編號。請從該次執行的日誌及排程狀態取得 Slurm ID 與記帳資訊。
此轉接器用於固定的診斷任務，不是通用訓練／環境驗證器。
使用過的診斷設定需保留，以便核對已記錄的請求；不同研究請使用不同設定。

TP-1 的非互動 OpenResearch 輔助程序與互動終端機都需要 Slurm 模組。
已驗證的 TP-1 設定是在一般非互動返回判斷之前加入帳號專屬 Bash hook，
且僅匹配 OpenResearch 的 `ORX1` 啟動指令。它會載入已驗證的
`/etc/profile.d/modules.sh` 及 `slurm`；傳輸 shell 與無關指令不會匹配。
請保留備份，設定後執行 `orx compute test slurm --host HOST --json`。
變更 OpenResearch 版本時需重新驗證啟動條件。此診斷整合曾以實際完成的作業驗證；
證據位於 `history/2026-12-03/tp1-gpu-minute/`。

管理者提供 `.nais/tp1.json`：

```json
{
  "submission": {
    "owner": "openresearch",
    "command": ["/absolute/path/to/owner-supplied-adapter"]
  }
}
```

可執行檔從 stdin 接收一個 JSON 物件，向 stdout 回傳一個 JSON 物件，直接呼叫而不經 shell。
請求包含 `action`、`request_id`、`host`、`username`、`job` 及 `previous`（上次轉接器回應）。
請使用可執行檔的絕對路徑。OpenResearch 專案或目前的 OpenResearch 終端機要求
`owner="openresearch"`；轉接器必須使用已安裝的 `orx` 工作流程及實際專案／實驗 ID。
否則轉接器依照提供的站點程序執行。此設定僅適用於明確選取的轉接器後端。

1. `prepare`：`job` 必須提供 `partition`、`nodes`、`gpus`（CPU 作業為零）、
   `wall_time_minutes`、`total_budget_minutes` 及 `workload`。其他站點欄位原樣傳遞。
   在不提交的情況下探索目前資源配置、可用性、限制與檢查點政策。
   回傳 `{"ready":true,"summary":"..."}` 及精確站點計畫／參考資料。
   摘要必須涵蓋選定分區、要求資源、目前有效限制、替代選擇原因，以及適用的共用／搶占警告。
   代理程式會在提交前呈現；既有授權可涵蓋具體計畫。
2. `submit`：工具提供相同的已儲存作業與準備回應；呼叫端不能替換作業。
   轉接器必須重新檢查可用性／限制、驗證選定 SDK 與隔離環境，並在所有嘗試／重新排隊間
   強制執行已授權的**總**預算。若情況需要改變已審查計畫，應回報失敗，而非默默變更。
   成功時回傳非空白 `job_id` 及觀察到的排程狀態。
3. `status`：以持久化請求 ID 核對所屬工作流程的作業，包含先前狀態不明的提交。
   絕不可提交或重新啟動工作。

NAIS 只允許第一次提交嘗試。逾時、格式錯誤回應或缺少作業 ID 會標示為狀態不明。
請使用 `status`；第二次提交會遭拒絕。計畫綁定其主機、帳號及轉接器。
本機鎖定會防止同時提交。轉接器／站點的強制執行是信任邊界，
不代表 NAIS 可獨立強制執行排程預算或工作負載隔離。

## 參考資料

- [MCP stdio 傳輸](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports)
- [MCP 工具與結構化結果](https://modelcontextprotocol.io/specification/2025-06-18/server/tools)
- [MCP 生命週期](https://modelcontextprotocol.io/specification/2025-06-18/basic/lifecycle)
- [VS Code 命令列](https://code.visualstudio.com/docs/configure/command-line)
- [VS Code Remote SSH](https://code.visualstudio.com/docs/remote/ssh)
- [TP-1 站點指南](https://hackmd.io/-avT02tsQxK3HDr3CnNuvQ)（實作期間無法存取；未據此推測新的排程程序）
- [Cloudflare 短效憑證設定](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/non-http/short-lived-certificates-legacy/)
- [OpenSSH 設定優先順序](https://man.openbsd.org/ssh_config.5)
