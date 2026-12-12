# HolyCrab CLI 使用指南


## v0.10.5 素材库、积分与尾帧

`holycrab credits balance` 显示订阅、充值、赠送、通用券、专用券和合计。普通可用积分 `credit` 已含通用券，`totalCredit` 另外计入专用券。生成时查看报价中的 `frozenCredit` 和该模型的 `modelAvailableCredit`。

```bash
holycrab assets list
holycrab assets list --type IMAGE --tag demo --all
holycrab tags list --kind task
holycrab tasks list --tag-id 8 --folder-id 1
holycrab tasks list --untagged
holycrab folders list --kind asset
holycrab folders current --kind task --item TASK_ID
holycrab download TASK_ID --last-frame --output frame.jpg
```

素材列表默认显示未归类内容，有搜索条件时跨文件夹查找。用 `--root` 限定根目录，`--all` 查询全部，或用 `--folder-id` 指定文件夹。`--name` 按名称搜索，`--tag` 可重复，`--status 0` 查询处理中，`--status 1` 查询已结束（含失败）。任务筛选中的标签 ID 与未标记条件互斥。请将示例数字替换为实际 ID。

`folders` 支持 `list`、`get`、`create`、`rename`、`sort`、`current`、`move`、`clear` 和 `delete`。例如 `holycrab folders create --kind task --name Demo` 创建任务文件夹，`holycrab folders move --kind task --item TASK_ID --folder-id 1` 移入任务。素材用 `--kind asset`。排序按 `--ids` 从前到后排列。移出用 `clear`，删除文件夹需 `--confirm`，内容保留。

HappyWan 和 HappyWan Prime 可在生成请求中设置 `returnLastFrame: true`。默认只下载视频，已有尾帧时可单独下载。`--last-frame` 与 `--index` 互斥。

## Magi-2 视频

运行 `holycrab models show magi-2` 查看参数。以下命令为一条 5 秒、16:9 的文生视频估价：

```sh
holycrab generate estimate --kind video --json '{"model":"magi-2","prompt":"海浪轻轻拍岸","duration":5,"aspectRatio":"16:9"}'
```

图视频混排时用有序 `references`，每项携带 `type`（`image` 或 `video`）与该账号的素材 `assetId`。最多 10 张图片和 5 段视频，每段视频长 2–30 秒、合计最多 30 秒。可以指定 `generateAudio`、`enhancePrompt` 和 `seed`。确认报价后用同一 JSON 执行 `generate create --kind video`，再用 `tasks get`、`tasks wait` 和 `download` 获取结果。

## HappyWan 视频

用 `holycrab models show happywan` 或 `holycrab models show happywan-prime` 查看参数。两个模型均支持 480P、720P、1080P 和 2–45 秒，可按顺序引用已上传的图像、视频和音频素材。运行 `generate estimate` 查看预扣积分，确认后用同一组参数创建，再用 `tasks wait` 和 `download` 取回成片。智能时长按 45 秒预扣，任务完成后按实际用量结算。

## v0.8.0 新增能力

- Seed Audio 1.5 支持音频创作、视频配音、视频翻译及音轨分离。CLI、MCP 和 Skill 共享这四种模式。
- 可查看音轨描述，并按顺序逐轨下载。省略模型时继续使用 Seed Audio 1.0。

## v0.7.5 新增能力

- WAN 3.0 使用 `wan3-stand`、`wan3-stand-pro`、`wan3-prime`、`wan3-prime-pro`。旧 `berry-*` 请求和已保存的工作流仍可使用，待执行的步骤可重新估算后确认。
- Kling Image 4.0 支持 2K / 4K / 8K、独立图片和连贯组图。先用 `holycrab models show kling-image-4.0` 查看参数，再通过 `holycrab generate estimate --kind image` 获取服务端报价。组图完成后按结果顺序下载。

## v0.7.4 新增能力

- 视频选择 Seedance 2.5 Flash 时支持 480p/720p、4–30 秒，以及参考、首尾帧、编辑和延长；不支持样片。
- Seedance 2.5 支持普通 4K，以及 480p 样片转 1080p/4K 正片。每个样片只关联一个正片；已有正片分辨率不同会停止并提示任务 ID。
- 图片选择 Seedream 5.5 时支持 1K/1.5K/2K、PNG（默认）或 JPEG。参考图使用素材 ID 或 URL，不能混用。
- 使用 `holycrab models show MODEL_ID` 查看所选模型参数，先预估后确认；不支持的服务环境会明确拒绝，不自动换模型或降分辨率。

这份指南让你从一台普通 Mac、Linux 或 Windows 电脑出发，装好 HolyCrab CLI、Skill 和本地 MCP，然后完成 API Key 配置、真人授权、素材上传、估价、生成和下载。

整套工具直接使用 HolyCrab 现有正式服务，不需要等待新 OAuth 或新 MCP 后端上线。

```mermaid
flowchart TD
    A["运行一条安装命令"] --> B["CLI + Skill + 本地 MCP 装到电脑"]
    B --> C["网页注册 HolyCrab 并创建 API Key"]
    C --> D["holycrab setup 隐藏输入并验证 Key"]
    D --> E["查模型和余额"]
    E --> F["写生成要求或上传本地素材"]
    F --> G["先估积分"]
    G --> H{"你确认生成吗？"}
    H -- "不确认" --> I["停止，不创建订单"]
    H -- "确认一次" --> J["创建一个任务"]
    J --> K["查询或等待任务"]
    K --> L["下载结果"]
    L --> M{"还想用同样提示词抽一次？"}
    M -- "是" --> G
    M -- "否" --> N["完成"]
```

## 1. 安装

支持 macOS、Linux 和 Windows，需要 Python 3.10+；macOS/Linux 还需要 `curl`。使用对应系统的官方稳定入口。

这些官方命令始终安装最新正式版。只有通过发布验证并上传安装器的稳定版本才会更新入口；Draft 和预发布版本不会进入普通用户的安装流程。内部测试人员仍应使用下面的仓库源码安装方式。

macOS / Linux：

```bash
curl -fsSL https://holycrab.ai/cli/install.sh | sh && export PATH="$HOME/.local/bin:$PATH"
```

Windows PowerShell：

```powershell
irm https://holycrab.ai/cli/install.ps1 | iex
```

当前仓库尚未发布时，可以在仓库目录里测试完全相同的安装过程：

```bash
HOLYCRAB_INSTALL_SOURCE_DIR="$PWD" sh install.sh
```

安装器会完成三件事：

1. 安装 `holycrab` 命令。
2. 给 Codex 和 Claude Code 安装 HolyCrab Skill。
3. 检测到 Codex 或 Claude Code 时，登记本地 `holycrab mcp serve`。

它不会要求 sudo，也不会在安装阶段索要 API Key。

macOS/Linux 安装器会把 `~/.local/bin` 保存到 zsh、bash 或 POSIX shell 的启动配置。当前终端仍找不到 `holycrab` 时运行：

```bash
export PATH="$HOME/.local/bin:$PATH"
```

PowerShell 安装器会同时更新当前会话和用户级 PATH。如果看到 `sh is not recognized`，说明误用了 macOS/Linux 命令；请改用上面的 `irm ... install.ps1 | iex`。缺少 Python 时，按安装器提示运行 `winget install --id Python.Python.3.12 -e`，然后重新安装 HolyCrab。

然后自检：

```bash
holycrab doctor --json
```

看到 `"ok": true` 就说明本地文件齐了。`checks.config.keyConfigured` 为 `false` 很正常，因为还没配置 API Key。需要连网复核版本、Key 和 MCP 登记时运行 `holycrab doctor --json --online`。

覆盖安装或升级时直接重新运行安装命令，不需要先卸载；本机保存的 Key 和任务记录不会被安装器删除。完整卸载命令见仓库 README。

## 2. 注册并配置 API Key

1. 打开 [HolyCrab API Key 页面](https://generate.holycrab.ai/user-tokens)。
2. 没有账号就先注册、登录。
3. 创建或复制一个 API Key。建议给这个 Key 设置合理的积分额度。
4. 回到终端运行：

```bash
holycrab setup
```

终端会隐藏你粘贴的内容。CLI 验证成功后，把 Key 保存在本机。macOS/Linux 的默认配置文件位置如下（这是路径说明，不是命令）：

```text
~/.config/holycrab/config.json
```

macOS/Linux 上这个文件只有当前电脑用户可读写；Windows 使用当前 Windows 用户的 DPAPI 加密，旧版明文会在首次读取后自动迁移。不要把 Key 发到聊天里，也不要写进提示词。

### 连接账号后向 Agent 提出需求

`v0.5.0` 会在连接成功后介绍可用场景，并询问你想先完成哪项工作。例如：

> 帮我把这些产品照片制作成电商商品主图，突出产品卖点，风格简洁。
>
> 把这几张产品图片做成一段适合社交媒体投放的广告视频，重点展示产品的使用场景。
>
> 把这段产品介绍制作成自然、清晰的中文配音，用于产品宣传视频。

告诉 Codex 或 Claude Code 你的用途、选用的素材和期望效果即可，不需要先学习命令。Agent 会确认方案和费用，再等待你的执行确认；上传素材另行确认。真人授权后还需要选择文件、上传并等待素材可用。

普通 `doctor` 只检查本地环境，有 Key 时显示“API Key 已配置”，不会重复提示账号未验证。`auth status` 和 `doctor --online` 才联网检查账号是否有效。完整场景介绍不会在每次查询或更新时重复出现。

如果终端原来设置过 `HOLYCRAB_API_KEY`，它会优先于刚保存的 Key。CLI 会显示提醒；运行下面这条命令即可切回本地配置：

```bash
unset HOLYCRAB_API_KEY
```

检查 Key 状态和余额：

```bash
holycrab auth status
holycrab credits balance
```

## 3. 看看能生成什么

```bash
holycrab models list
holycrab models show dreamina-seedance-2-5-260628
holycrab models show MiniMax-H3
```

先查再用，不要凭记忆猜时长、清晰度或素材数量。CLI 和 MCP 读取随本版本发布的公开能力快照，并在 JSON 结果中标明快照版本；`v0.6.0` 的模型快照版本为 `2026-10-23`，合计 16 个模型。`estimate` 和 `create` 检查请求结构与生成输出参数；素材业务规则由服务端统一判断，错误会具体指出素材、字段、实际值和要求。

## 4. 第一次生成图片

先估积分，不创建任务：

```bash
holycrab generate estimate --kind image \
  --json '{"prompt":"A tiny red crab reading beside a rainy window","model":"seedream-5-0-lite-260128","size":"2K"}'
```

确认模型、尺寸和积分后，运行创建命令：

```bash
holycrab generate create --kind image \
  --json '{"prompt":"A tiny red crab reading beside a rainy window","model":"seedream-5-0-lite-260128","size":"2K"}'
```

CLI 会再显示估算并问：

```text
Create one billable task with this request? [y/N]
```

输入 `y` 才会创建一个付费任务。记下返回的 `taskId`。

自动化脚本可以使用 `--yes`，但只能在用户已经明确确认后使用：

```bash
holycrab generate create --kind image --yes \
  --json '@/absolute/path/image-request.json'
```

## 5. 生成视频或音频

Seedance 2.5 视频估算示例：

```bash
holycrab generate estimate --kind video \
  --json '{"model":"dreamina-seedance-2-5-260628","prompt":"A paper boat crosses a neon puddle","duration":8,"resolution":"720p","ratio":"16:9","videoTaskType":"reference"}'
```

Seedance 视频默认生成伴随音频。要生成静音视频，请在 JSON 中加入 `"generateAudio": false`。MiniMax H3 不支持自动生成音频，CLI 不会给 H3 添加这个字段。

MiniMax H3 视频估算示例：

```bash
holycrab generate estimate --kind video \
  --json '{"model":"MiniMax-H3","prompt":"Morning fog moves through a pine forest","duration":5,"resolution":"768P","ratio":"16:9"}'
```

Seed Audio 1.0 估算示例：

```bash
holycrab generate estimate --kind audio \
  --json '{"textPrompt":"A calm narrator welcomes the listener.","audioConfig":{"format":"mp3","sample_rate":24000}}'
```

Seed Audio 1.5 在同一条命令里使用显式模型和模式。可以用 `--json @request.json` 从文件读取请求，方便保留长提示词和术语表。

```sh
holycrab models show seed-audio-1.5
holycrab generate estimate --kind audio --json '{"model":"seed-audio-1.5","operation":"generate","textPrompt":"Read in English: Welcome to HolyCrab."}'
```

[四种模式与素材示例](holycrab/references/api.md#72-seed-audio-15)。翻译时提供源视频及目标语言，分离时提供源音频并描述需要哪些音轨。多轨任务完成后，按任务详情中的顺序使用 `holycrab download TASK_ID --index 0 --output track-1.wav`。后续音轨使用不同索引及文件名。

把 `estimate` 换成 `create` 后仍会先询问确认。

## 6. 使用本地素材

```bash
holycrab assets upload /absolute/path/reference.mp4 \
  --duration-seconds 8
```

CLI 先显示解析后的真实路径、名称、类型、大小和已知时长，再只询问一次。确认后才会按列表顺序完成预签名上传和 multipart 素材登记；不需要另外编写上传脚本。最多 10 个文件，任一文件本地校验失败时整批不会产生上传请求，确认后文件被替换或修改也会终止。

上传成功后只保留返回的素材 ID。临时上传地址不会显示在终端或 Agent 回复里。

### 真人素材：先扫码授权，再上传

本节对应 `v0.5.0`。线上需要配套 API 和官方回调页；不要把单元测试通过当成真实授权通过。

固定七步：

1. 先运行 `real-human groups list`，决定复用已有分组还是新授权。
2. 新授权只创建一次，核对人物名称、有效期、私密链接和二维码。
3. 由本人在手机完成验证并点击最终确认；Agent 不能代做。
4. 始终查询同一个 `AUTHORIZATION_ID`，不因等待或断网重复创建。
5. 成功后核对人物分组名称和 `group.uniqId`，再准备上传。
6. 上传前查看目标人物和全部文件，只确认一次；授权成功本身不是上传确认。
7. 等全部素材 `ready: true` 后，把素材 ID 放进生成请求，先估积分，再另行确认付费生成。

先创建一次授权，名称用于区分人物，不要求输入证件姓名：

```bash
holycrab real-human start --name "小林"
```

返回的 `authorizationId` 用来查状态，`h5Link` 是临时授权链接，`qrPath` 是本机二维码 PNG 的绝对路径。本人打开链接或扫码，按页面提示完成验证，最后点击完成返回官方回调页。不要把链接或二维码发到公开群、公开文档或第三方二维码网站。

Agent 不能替本人刷脸。二维码保存失败时，继续使用已返回的链接，不要再创建一条授权。手机端不需要登录桌面上的 HolyCrab 网页账号来提交回调。

```bash
holycrab real-human get AUTHORIZATION_ID
holycrab real-human wait AUTHORIZATION_ID --interval 5 --timeout 600
```

状态含义：`CREATED` 等待本人操作，`SUCCEEDED` 授权成功，`FAILED` 验证失败，`EXPIRED` 会话过期。成功返回的 `group.uniqId` 就是后续上传使用的 `GROUP_ID`。等待超时返回退出码 2，保留授权 ID 后可继续查；失败或过期返回退出码 1，不会自动重新授权。

输入 API Key 后，终端会提示正在验证；成功后显示账号连接结果和主要用途，不再重复输出 JSON 和完整对话示例。授权、上传和等待结果会分段显示必要信息及下一步。需要完整自检数据时运行 `holycrab doctor --json`；脚本、管道调用和 MCP 保留结构化数据，不输出过程噪声。无法直接给出命令时，Agent 会先询问文件、保存位置或具体要求。

安装进度分为 5 个阶段；重复安装和更新不会重复首次使用介绍。上传前请核对目标和完整文件清单，确认后才执行。结果会分别列出已上传、失败或不明确、未执行的文件；已上传不代表已经处理完成。提交结果不明确时，先查询已有记录，不要直接重新提交。

`Ctrl+C` 返回退出码 130，只停止本机等待，不取消线上任务或授权。写入已经开始时，保留已知 ID 和上传批次清单，先查询结果，不重复提交。下载中断会清除临时残片，不破坏已有文件。更新或卸载中断后，按提示检查本机状态，不能假定操作已完成或已全部恢复。

| 状态 | 含义 | 下一步 |
| --- | --- | --- |
| `CREATED` | 等本人扫码、验证并最终确认 | `holycrab real-human wait AUTHORIZATION_ID --timeout 600` |
| `SUCCEEDED` | 人物分组已创建，尚未创建或上传素材 | 选择对应人物的文件，预览清单并确认上传到该分组 |
| `FAILED` | 本次没有完成 | 解释原因，先问用户是否重试，再新建授权 |
| `EXPIRED` | 私密链接已过期 | 先征得同意，再新建授权 |
| wait 超时 | 只是暂时没等到 | 保留 ID，运行 `holycrab real-human get AUTHORIZATION_ID` |
| 素材处理中 | 文件已登记但尚未就绪 | `holycrab assets wait ASSET_ID [ASSET_ID ...] --timeout 600` |
| `UPLOADED_TO_ARK` / `ready: true` | 素材可以进入生成请求 | 说明生成需求，按下文完整示例估算费用，再确认 |
| 素材 `FAILED` | 线上处理失败 | 显示公开错误，禁止自动重传 |
| 上传结果不明确 | 不知道线上是否已登记 | 保留资产 ID/分组 ID并查询，禁止重复上传 |

已经授权过的人可以直接查列表。列表支持分页，遇到同名人物先确认分组，不要猜：

```bash
holycrab real-human groups list --page 1 --page-size 20
holycrab real-human assets list --group GROUP_ID --page 1 --page-size 50
holycrab assets upload /absolute/path/front.jpg /absolute/path/profile.mp4 --real-human-group GROUP_ID
holycrab assets get ASSET_ID
holycrab assets wait ASSET_ID --timeout 600
```

`ASSET_ID` 使用上传返回的 `assetUniqId`，或列表中的 `uniqId`。真人分组支持图片和视频；上传视频时可加 `--duration-seconds 8`。省略 `--real-human-group` 会走普通素材流程，不能用来绕过真人验证。

删除不可恢复。删除人物会同时删除该组全部素材和上游人物分组；删除单个素材会清理存储、上游记录和数据库记录。命令会先显示目标并询问确认：

```bash
holycrab real-human assets delete ASSET_ID --group GROUP_ID
holycrab real-human groups delete GROUP_ID
```

脚本或 Agent 只有在用户明确要求删除该具体对象后才能加 `--yes`。MCP 的 `real_human_group_delete` 和 `real_human_asset_delete` 同样要求 `confirmed: true`。授权成功、素材上传成功或确认生成都不能替代删除确认。删除结果遇到超时、断线、5xx 或异常响应时不要再次提交，先重新查询人物或素材列表确认实际状态。

`ready` 表示处理状态，不保证满足所选模型要求；估算接口执行最终素材校验。元数据缺失、处理中或失败不构成 CLI 额外阻断。素材返回 `FAILED` 时先看 `error`，不要自动重传。上传登记遇到连接中断、502/504 或无效响应时，保存提示里的素材 ID、分组 ID，先查单个素材或分组列表，不能把它当作“肯定没上传”。

本地文件格式识别范围沿用现有支持。真人素材的格式、大小和类型合规由后端判断，例如真人视频不得超过 50 MiB；本地不重复执行这些模型业务门槛。尺寸、比例、帧率、2–15 秒时长及 H.264/H.265、AAC/MP3 等编码限制仍由线上处理确认；本地预检通过不是“保证可用”。批量执行遇到首个失败或结果不明确就停止，并分别列出 `uploaded`、`failedOrUnknown`、`notAttempted`。

素材就绪后，将公开 ID 放入原有视频请求，不传人物分组 ID或上游素材 ID：

```bash
holycrab generate estimate --kind video \
  --json '{"model":"dreamina-seedance-2-5-260628","prompt":"参考人物在咖啡店向镜头挥手，保持外观一致","duration":8,"resolution":"720p","ratio":"16:9","videoTaskType":"reference","imageAssetIds":["REPLACE_WITH_ASSET_ID"]}'
```

确认积分后才执行 `generate create`。真人授权成功不代表同意付费生成，重复抽卡仍需新的生成确认。

本机二维码位于 HolyCrab 配置目录的 `real-human` 子目录，文件仅当前用户可读。查到终态时清理；后续 CLI/MCP 调用会清理过期文件。程序不在后台运行，不会自动清理聊天记录中的图片；不再使用 CLI 时可手动删除遗留二维码。

## 7. 查任务、等待和下载

```bash
holycrab tasks list
holycrab tasks list --start-date 2026-09-01 --end-date 2026-10-09 --type AUDIO
holycrab tasks get TASK_ID
holycrab tasks wait TASK_ID --timeout 600
holycrab download TASK_ID --output ./result.mp4
```

日期筛选必须成对提供；列表是“当前 HolyCrab 用户下的任务”，不是“只有当前 API Key 创建的任务”。音频任务的原始 `audioIds` JSON 字符串会统一解析为 `audioUrls`，同样可用 `download` 下载。下载默认不覆盖已有文件，确实要替换时加 `--force`。

`step=2` 表示完成，`step=3` 表示失败。等待超时只代表“暂时没等到”，CLI 不会偷偷再生成一次。

## 8. 同样的提示词多抽几次

允许。每次你明确确认，都是一个新订单：

```text
第一次确认 → attempt A → task A
第二次确认 → attempt B → task B
第三次确认 → attempt C → task C
```

本地防重只阻止同一个 attempt 被网络重试两次，不会阻止你主动再抽一次。

断网、超时、HTTP 408/5xx、异常成功响应、或 2xx 没有合法任务 ID 时，attempt 会记为 `unknown`，绝不自动再次 POST：

```bash
holycrab generate attempts list
holycrab generate attempts get ATTEMPT_ID
holycrab tasks list --page 1 --page-size 20
```

最近任务里查不到，也不能证明线上没有创建。换电脑、删除本地记录或绕开 CLI 时，本地防重无法提供全局绝对保证。

## 9. 在 Codex 或 Claude Code 里使用

检查 MCP 是否已经登记：

```bash
codex mcp get holycrab
claude mcp get holycrab
```

然后可以直接对 Agent 说：

```text
用 HolyCrab 查一下现在的视频模型。我要做 8 秒、16:9 的雨夜街景，先给我模型建议和积分估算，不要直接生成。
```

Agent 应该按这个顺序工作：查能力 → 组参数 → 估积分 → 等你确认 → 为本次生成创建一个稳定 attempt ID → 提交一次 → 返回任务 ID → 查结果。网络中断后保留 ID 并查询记录，不重新提交；只有你明确同意创建另一个付费任务时，才使用新 ID。

真人场景可以这样说：

```text
用 HolyCrab 帮我发起“小林”的真人授权，给我链接和二维码。我完成后再把我指定的照片上传到该人物分组，等素材处理成功后估算一个 8 秒视频的积分，先不要生成。
```

MCP 发起工具会返回二维码图片和临时链接；Agent 用短查询检查授权与素材，不会长期阻塞整个 MCP 服务。若当前客户端不能展示图片，仍可使用链接或本机 `qrPath`。

## 10. 更新与启动自检

每次启动会检查 Python 3.10+、CLI/能力清单/Skill/二维码依赖、安装清单、配置与 attempt 是否可安全读取；提示写入 stderr，不污染 JSON 或 MCP stdout。联网版本检查每 24 小时最多一次、正常命令最多等待 2 秒，失败不影响业务命令，也不会静默更新。

```bash
holycrab update --check
holycrab update
holycrab update --yes
```

只接受版本更高、非 Draft、非 prerelease 的严格语义版本。更新器校验 GitHub Release 的 SHA-256 `digest`，安装器再校验内部文件；更新后的 `doctor` 不通过会恢复旧托管文件和原配置。`v0.4.0` 没有更新命令，需要重新运行正式安装命令升级至 `v0.5.0`。受管或离线环境可设置 `HOLYCRAB_NO_UPDATE_CHECK=1`。

## 11. 安全卸载

交互式卸载会先显示程序、MCP、Skill、PATH 和本地数据的处理方式，只询问一次：

```text
holycrab uninstall
holycrab uninstall --yes
holycrab uninstall --purge
holycrab uninstall --purge --yes
```

默认模式只移除当前安装器管理的 CLI、真实命令仍指向当前安装位置的 MCP 登记，以及没有被修改的 Skill 文件。API Key、attempt、上传计划和真人授权临时记录保留在本机，重新安装后可以继续使用。脚本环境只有在用户已经看过完整预览并明确同意时才能加 `--yes`。

`--purge` 会清理 HolyCrab 已知的本地凭据和记录，但不会调用 HolyCrab API，也不会删除云端任务、素材或授权。需要让 API Key 彻底失效时，仍须前往 [API Key 页面](https://generate.holycrab.ai/user-tokens)撤销。修改过的 Skill、额外文件、其他 MCP 和共享 `.local/bin` 中的其他程序不会删除；旧安装缺少 PATH 所有权记录时，命令会保留 PATH 并显示人工处理提示。

卸载是本机用户操作，不提供 MCP 工具。Agent 必须先用用户当前语言说明默认卸载与 `--purge` 的区别，并获得对应模式的明确授权。

## 12. 常见问题

`holycrab: command not found`

```bash
export PATH="$HOME/.local/bin:$PATH"
```

Key 验证失败：如果输出显示 `"credentialSource": "environment"`，先运行 `unset HOLYCRAB_API_KEY`，再运行 `holycrab setup`；否则回到网页确认 Key 仍然启用。

网络中断：先运行 `holycrab tasks list` 查看最近任务。不要立刻重复相同 attempt；如果你明确想重新抽一次，再发起一个新创建命令。

清除本机保存的 Key：

```bash
holycrab auth clear-key
```

这只删除本机保存的 Key。需要彻底撤销时，还要去 HolyCrab 网页禁用该 Key。

## 13. 隐私、条款与支持

HolyCrab CLI 不额外收集遥测数据；服务使用遵循 HolyCrab 隐私政策和服务条款。

- [Privacy Policy](https://holycrab.ai/privacy/)
- [Terms of Service](https://holycrab.ai/terms/)
- 普通使用问题：`cs@holycrab.ai`

## 新增模型（v0.5.0）

先运行 `holycrab models list` 或 `holycrab models show MODEL_ID`。本版有 7 个视频、4 个图片、1 个音频模型，模型列表无需联网。

- MiniMax H3 Max：`MiniMax-H3-Max`，480P / 768P，5–15 整数秒；使用 `duration/resolution`。仅音频参考不支持。
- Agnes Video 2.5：`agnes-video-2.5`，720P / 1080P / 1K / 2K，4–12 整数秒；使用 `seconds/size/ratio`。1K 仅 1:1，允许仅音频及仅尾帧。
- Agnes Image 2.5 Flash：`agnes-image-2.5-flash`，1K / 2K / 3K / 4K；使用 `size/ratio/imageAssetIds`，不支持 `outputFormat` 或自定义尺寸。

连接账号后用 `holycrab models list` 查看型号。估算失败时请检查原请求。新增模型的完整请求见 [API 文档](holycrab/references/api.md)。

## 上传记录与故障恢复（v0.6.0）

每次上传返回 `uploadPlanId`。即使终端退出，也可以查询本机保存的批次记录：

```bash
holycrab assets uploads get PLAN_ID
```

`prepared` 表示尚未开始，`executing` 表示可能已开始，`completed` 表示本批已登记完成，`failed` / `unknown` 表示失败或结果不明确。素材是否已处理可用仍需查询素材。已执行计划不能再次执行；不要删除计划来重试。

若显示本地记录保存失败，请保留输出中的任务 ID、素材 ID 和未执行文件清单，按下一步提示查询。CLI 会在网络提交前冻结整批已确认文件，需要足够的临时磁盘空间；源文件之后变化不会改变本次上传内容。

`doctor` 会将损坏的任务记录报告为异常，但重装程序不会删除这些记录。重装能修复程序，无法证明不明确的线上任务是否创建成功。


## 素材信息和 WAN 3.0 模型

`holycrab assets get ASSET_ID` 现在显示服务端返回的精确时长、格式、宽高、大小、帧率、编码和元数据状态。需要重新读取时运行 `holycrab assets metadata retry ASSET_ID`，MCP 对应 `asset_metadata_retry`。这项请求只执行一次；服务端冷却期内可能仍返回原状态，不代表重试已经完成。

图片请求可使用 `imageAssetIds`，同时存在非空 ID 和 `imageUrls` 时以 ID 为准。Seed Audio 1.0 的音频参考支持 `{assetId,type:"audio"}`、`{assetId,type:"image"}`、`audio_url` 或 `image_url`；旧 Base64/speaker 写法先显式上传，再改用 ID 或 URL。音频估算会发送完整请求，提前获取后端错误。

WAN 3.0 Stand / Prime 支持 480p、720p、1080p，Stand Pro / Prime Pro 支持 1080p、2k、4k。时长为 2–30 整数秒，默认 5 秒、1080p、adaptive，输出音频开启。先用 `holycrab models show wan3-stand` 获取参数，再估算和确认生成。

### Nano Banana 3

从 CLI 0.10.3 起，可用 `holycrab models show gemini-nano-banana-3` 查看四种模式。
全能参考默认 1K，可选 2K；v0.10.4 起也支持 4K。直接写提示词即可生图，也可按顺序添加最多 14 张参考图。抠图提交一张原图和提示词。
超分一次一张，选 4K / 8K。拆层提交一张原图，输出 PNG。
[查看四种模式的请求示例](holycrab/references/api.md#nano-banana-3)。
