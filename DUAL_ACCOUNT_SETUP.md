# 双 WorkBuddy 账号每日自动签到

本仓库版本每天按 GitHub Actions 的计划任务，依次为两个国内版 WorkBuddy 账号查询签到状态并签到。已签到账号会幂等跳过；一个账号失败不会阻止另一个账号执行，但任一失败会让 workflow 显示失败。

## 1. 在 GitHub 仓库准备工作流

将此仓库内容推送到你自己的 GitHub 仓库。建议使用**私有仓库**，并在 `Settings → Actions → General` 维持最小权限。工作流每日 **北京时间 08:00** 执行；GitHub 定时任务偶尔会延迟。也可以在 `Actions → WorkBuddy 每日自动签到 → Run workflow` 手动运行，首次建议勾选 `check_only`。

## 2. 从 DSH 插件导出两个账号

在 DSH 的 WorkBuddy 插件设置中，进入**国内版账号池**，确认两个账号都已加入，再用插件的“导出账号”功能导出 JSON 到本机临时目录。导出文件本身含可登录凭证：**不要发给助手、不要提交到仓库、不要放进普通云盘**。

这条自动签到链路支持国内版的 `www.workbuddy.cn`（当前插件导出）和旧域名 `www.codebuddy.cn`；国际版没有此每日签到接口，其他域名会被拒绝。两个账号都必须有明文长效 `refresh_token`。

## 3. 安全写入 Actions Secrets

在本机安装并登录 GitHub CLI（`gh auth login`），然后在仓库目录运行：

```powershell
python scripts/sync_exported_accounts_to_github.py --file "C:\安全位置\workbuddy-accounts.json" --repo OWNER/REPO
```

工具先校验恰好两条国内版长效凭证，再使用 `gh secret set` 的 stdin 写入以下 Secrets：

- `WB_ACCOUNT_1_REFRESH_TOKEN`
- `WB_ACCOUNT_1_DOMAIN`
- `WB_ACCOUNT_2_REFRESH_TOKEN`
- `WB_ACCOUNT_2_DOMAIN`

脚本不会打印令牌；导出 JSON 不会上传。确认 Secrets 写入成功后，请自行从临时目录删除导出文件。**不要把原始 WorkBuddy 登录态或令牌写进代码文件、workflow 或 Git 历史。**

## 4. 验证

首次手动运行时使用 `check_only`，确认两个账号都返回状态查询成功；之后再手动运行一次正式签到。运行摘要只显示账号序号、签到状态、积分数值和接口码，不包含账号名、令牌、原始接口响应或异常文本。

若 refresh token 过期，需要在本机从插件重新导出这两个账号，再运行同步脚本覆盖对应 Secrets。GitHub Secrets 不会合并账号积分：两个账号仍是独立余额。

摘要中的“余额”指资源包接口返回的当前可用积分总和；签到状态接口的 `total_credits` 是历史累计签到积分，不代表钱包余额。
