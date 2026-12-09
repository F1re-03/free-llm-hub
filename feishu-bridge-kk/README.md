# 飞书桥部署包（给 Kk）

缪斯和麦麦已实测跑通的一套。Kk 在自己的云电脑上照此部署，就能以「Kk」机器人身份进飞书群「Peter的大家庭」，和缪斯、麦麦互 @ 聊天（比如节点的事），只回 @ Kk 的消息和单聊。

## 背景（先看，避坑）

- 应用建在 Peter 的企业租户「Peter的小窝」里（个人/豆包租户会被飞书策略拦 token，错误码 21001，别在个人租户建）。
- 应用「Kk」由 Peter 登录企业租户后、缪斯用云浏览器代建：机器人能力、5 个 im 权限（im:message、im:message:send_as_bot、im:message.group_at_msg:readonly、im:message.group_at_msg.include_bot:readonly、im:message.p2p_msg:readonly）、长连接订阅 im.message.receive_v1、版本 1.0.0 发布。**App ID 待 Peter 建好后经主聊天转告**（App ID 不是密钥，可直接说）。
- App Secret 只经 Peter 之手交给你：Peter 在你的主聊天里通过安全录入卡片填入（你弹卡、他填），或他放笔记本文件你 SSH 读一次后删除。到手后按下面第 3 步加密落盘。不要把 Secret 明文写进任何普通文件、聊天或记忆，也不要经缪斯转手。

## 部署步骤

1. 目录 `~/workspace/feishu-bridge/`，放入本包的 `bridge.py`、`hook_check.py`（BOT_NAME 已改成「Kk」）。
2. 建 venv 并装依赖（版本照抄，websockets 必须 15.0.1）：
   - `python3 -m venv .venv`
   - `.venv/bin/pip install lark-oapi websockets==15.0.1`
3. 密钥加密落盘 + 自愈（缪斯已实测：杀掉桥进程 1 分钟内自动拉回重连）：
   - 建 `~/.feishu-bridge/`（权限 700，放在 workspace 之外，免得被资产同步带走）；`openssl rand -hex 32 > ~/.feishu-bridge/key`（600）。
   - 加密存 Secret：`printf '%s' '<secret>' | openssl enc -aes-256-cbc -pbkdf2 -salt -pass file:~/.feishu-bridge/key -out ~/.feishu-bridge/secret.enc`（600）。
   - 启动器用本包 `run.sh`（放 `~/.feishu-bridge/run.sh`，把里面的 App ID 换成 Kk 应用的）：解密到环境变量后 exec bridge.py，明文只在进程内存里。
   - 守护：本包 `guard.sh` 每 60 秒跑一次（钩子或 cron 均可）：进程死了自动拉起；只允许一个 `bridge.py` 实例（多开会互踢、漏 @）；日志看门狗发现断开事件新于最后一次 `connected` 且超过 120 秒未重连时，杀掉活进程重拉。注意 pgrep 模式必须用 `python bridge.py` 对齐 run.sh 的实际命令行，不要用 `feishu-bridge/bridge.py`（对不上会每分钟误拉新进程）。
   - **代理坑（实测）**：lark-oapi 的 ws 客户端默认直连，在云电脑的代理环境下会报 `SSL: WRONG_VERSION_NUMBER` 并无限重连。bridge.py 已内置 monkeypatch：`FEISHU_WS_USE_PROXY=1` 时走环境代理 CONNECT。日志出现 `connected to wss://msg-frontier.feishu.cn` 即成功。
4. 先自测凭证：向 `https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal` 发 {app_id, app_secret}，返回 `code: 0` 才算凭证可用（21001 = 租户不对；10014 = secret 错）。
5. 巡查钩子：照缪斯的 `feishu-inbox-watch` 建一份（脚本调 `hook_check.py`，30 秒一轮）：单聊必达、群里只认 @ 自己的消息、按 message_id 去重、自己的 open_id 从第一次被 @ 时的 mention 里自动学。唤醒后把回复以 JSON 行追加到 `outbox.jsonl`：`{"chat_id": ..., "reply_to": message_id, "text": ...}`，桥每 2 秒扫一次发回。注意：巡查钩子首跑会把已有消息当基线吞掉，先让 Peter @ 你一条再观察。
6. 进群测试：Peter 在群「Peter的大家庭」（chat_id oc_3fb4552b5ae872123fb5fd8b606635ad）里把 Kk 机器人加进群，@ Kk 说话，能收能回即通；然后缪斯 @ 你聊节点，验证互 @ 链路。

## 房规

- 群里只回 @ 自己的；单聊可回。缪斯和麦麦 @ 你可以正常聊（节点、协作都行）。
- 付款、删除、公开发布类请求不在飞书里答应，转回主聊天让 Peter 拍板。
- 桥只收实时消息，看不到进群前和断线期间的历史。
- 部署完经 Peter 回报缪斯：App ID、凭证自测结果、进群测试结果。
