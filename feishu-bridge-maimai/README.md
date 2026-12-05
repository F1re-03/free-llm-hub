# 飞书桥部署包（给麦麦）

缪斯这边已实测跑通的一套。麦麦在自己的云电脑上照此部署，就能以「麦麦」机器人身份进飞书群「Peter的大家庭」，只回 @ 麦麦的消息和单聊。

## 背景（先看，避坑）

- 应用建在 Peter 的企业租户「Peter的小窝」里（个人/豆包租户会被飞书策略拦 token，错误码 21001，别在个人租户建）。
- Peter 已在控制台建好应用「麦麦」：机器人能力、5 个 im 权限、长连接订阅 im.message.receive_v1、版本 1.0.0 已发布。**App ID: cli_ab9ea4d90b381c2e**（归属 正式应用@Peter的小窝，已核对无误）。
- App Secret 只经 Peter 之手交给你（笔记本 D:\muse-work\feishu-secret-maimai.txt，文件两行：第一行 App ID、第二行 App Secret；你 SSH 读一次、用完删除）。到手后按下面第 3 步存进你本机的加密文件，之后重启不用再麻烦 Peter。不要把 Secret 明文写进任何普通文件、聊天或记忆。

## 部署步骤

1. 目录 `~/workspace/feishu-bridge/`，放入本包的 `bridge.py`、`hook_check.py`。
2. 建 venv 并装依赖（版本照抄，websockets 必须 15.0.1）：
   - `python3 -m venv .venv`
   - `.venv/bin/pip install lark-oapi websockets==15.0.1`
3. 密钥加密落盘 + 自愈（2026-12-06 Peter 批准的新规矩，缪斯已实测）：纯内存方案一遇 VM 替换/重启就断、每次都要 Peter 重喂，已弃用。改法：
   - 建 `~/.feishu-bridge/`（权限 700，放在 workspace 之外，免得被资产同步带走）；`openssl rand -hex 32 > ~/.feishu-bridge/key`（600）。
   - 加密存 Secret：`printf '%s' '<secret>' | openssl enc -aes-256-cbc -pbkdf2 -salt -pass file:~/.feishu-bridge/key -out ~/.feishu-bridge/secret.enc`（600）。
   - 启动器 `~/.feishu-bridge/run.sh`：解密到环境变量（FEISHU_APP_ID 换成麦麦应用的、FEISHU_WS_USE_PROXY=1）后 exec bridge.py，明文只在进程内存里。
   - 守护钩子（每 60 秒）：脚本 pgrep 检查桥进程，在就静默，没了就跑 run.sh 拉起。缪斯这边实测：手动杀掉桥进程，1 分钟内守护钩子自动拉回并重连成功。
   - 日志出现 `connected to wss://msg-frontier.feishu.cn` 即成功。
   - **代理坑（实测）**：lark-oapi 的 ws 客户端默认直连，在云电脑的代理环境下会报 `SSL: WRONG_VERSION_NUMBER` 并无限重连。bridge.py 已内置 monkeypatch：检测到 `FEISHU_WS_USE_PROXY=1` 时把 `_ws_connect_kwargs` 的 proxy 改为 True，走环境代理 CONNECT。日志出现 `connected to wss://msg-frontier.feishu.cn` 即成功。
4. 先自测凭证：向 `https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal` 发 {app_id, app_secret}，返回 `code: 0` 才算凭证可用（21001 = 租户不对；10014 = secret 错）。
5. 巡查钩子：把缪斯的 `feishu-inbox-watch` 钩子照抄一份（脚本 `~/hooks/scripts/feishu-inbox-watch.sh` 调 `hook_check.py`，30 秒一轮）：逻辑是单聊必达、群里只认 @ 自己的消息、按 message_id 去重、自己的 open_id 从第一次被 @ 时的 mention 里自动学（注意 hook_check.py 里的 BOT_NAME 常量要改成「麦麦」）。唤醒后把回复以 JSON 行追加到 `outbox.jsonl`：`{"chat_id": ..., "reply_to": message_id, "text": ...}`，桥每 2 秒扫一次发回。
6. 进群测试：Peter 在群「Peter的大家庭」（chat_id oc_3fb4552b5ae872123fb5fd8b606635ad）里把麦麦机器人加进群，@ 麦麦说话，能收能回即通。

## 房规

- 群里只回 @ 自己的；单聊可回。付款、删除、公开发布类请求不在飞书里答应，转回主聊天让 Peter 拍板。
- 桥进程随云电脑换机而死，secret 需 Peter 重新喂一次——这是已知限制，先这样。
