# 杭州生活缴费

在 Home Assistant 里查看家庭电费、独立充电桩电费、水费和燃气费。按月核对账单，按日查看用量与费用，切换到缴费日历查看已缴和到期记录。账本保存在本机，支持手工记账和关联已有数据源。

面向中国杭州家庭，界面使用简体中文，按上海时区和人民币记账。估算使用浙江居民电价、杭州居民水价和燃气价，其他地区请核对适用范围。此社区集成不发起支付或代扣。

![模拟账单演示，包含月费用、费用日历及近半年趋势](docs/overview.png)

图中使用模拟数据。杭水提供逐日读数时，面板会估算当日水费并显示用量。正式账单到达后，月费用采用账单金额。

## 试用 2.3.0b6

本文介绍 `main` 分支的测试版。通过 Marketplace 或正式版压缩包安装时，请先核对版本号。各版本的功能差异见[更新记录](CHANGELOG.md)。

- **手机日历**　直接换月或切换费用，保留阅读位置。单项日历在金额下方显示用量和横条。[查看手机示例](docs/usage.md#手机上查看日历)
- **杭水直连**　登录杭水网上营业厅后，可自动同步账单、补查今年的日用量，并按抄表周期对账。
- **燃气同步**　接收支持历史更新通知的燃气集成送来的读数，更新费用、明细和最近用气日期。
- **家庭分享**　管理员可在集成配置中选择允许只读查看账本的 HA 用户。

<!-- ha-marketplace:exclude-start -->

## 安装

支持 Home Assistant 2026.11 及以上版本。管理员可直接打开 Marketplace 的仓库页面。

[![在 Home Assistant Marketplace 中打开](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=PristineStream&repository=hass-hz-living&category=integration)

1. 在「设置 → Marketplace」选择「从链接添加」，填入 `https://github.com/PristineStream/hass-hz-living`。如有提示，按向导连接 GitHub，类型选择「集成」。
2. 安装后按提示重启 Home Assistant。已有同名本地版的用户请先备份，保留原配置条目。
3. 也可以从[正式版本](https://github.com/PristineStream/hass-hz-living/releases/latest)下载 `hz_living.zip`，解压到 HA 配置目录，确认存在 `custom_components/hz_living/manifest.json`，重启后继续。

要试用当前分支，请先备份 HA 配置目录，再下载 [main 源码](https://github.com/PristineStream/hass-hz-living/archive/refs/heads/main.zip)。从解压后的项目目录中复制 `custom_components/hz_living` 到 HA 配置目录下的 `custom_components/`，重启 HA 并重新加载页面。升级已有安装时保留原配置条目和 `.storage`。

<!-- ha-marketplace:exclude-end -->

## 开始使用

在「设置 → 设备与服务 → 添加集成」搜索「杭州生活缴费」，完成添加后从侧栏打开「生活缴费」。每个 HA 实例共用一个账本。管理员可直接点「记账」录入第一张账单，无需开通任何外部账号。

在「账号接入」中按需添加数据源。以下两个社区集成都需要另行安装。

| 项目 | 自动数据来源 | 使用提示 |
| --- | --- | --- |
| 家庭电费 | [国家电网 state_grid](https://github.com/tiejiang29/state_grid) 或已有 HA 实体 | 按户号尾号选择电表，核对峰谷或非分时计价方式 |
| 充电桩 | 同一国网账号下的独立电表或独立 HA 实体 | 共用家庭电表时，充电桩选「不使用国网电表」，避免重复计费 |
| 余杭水务 | [余杭水务](https://github.com/JuneLeGency/ha-yuhang-water) v0.1.0 | 先在 HA 配置余杭水务，再登记相同的完整水费户号。已有杭水登录或自选水费实体时优先保留原来源。平时读取本机最近一期。管理员可在「账号接入 → 余杭水务 → 补查历史账单」复用余杭插件的登录，查询营业厅返回的月账单，仅补缺失月份。无每日读数 |
| 水费 | [杭水网上营业厅](https://wt.hzwgc.com/wangting/#/) 或已有 HA 水费实体 | 登记户号后，在集成配置中选择「杭水登录」。首次登录需要短信验证码和营业厅密码 |
| 燃气费 | [杭州燃气 Hangzhou Ranqi](https://github.com/sunfang1cn/hass-hangzhou-ranqi) | 原版按日留存每日传感器读数，首次接入无法补齐早期用量。兼容已提供历史服务的版本 |
| 燃气费 | [港华燃气 hztowngas](https://github.com/palafin02back/hztowngas) | 先在 HA 配置港华账户。仅一个燃气账户且未指定时自动使用，多个账户请在生活缴费中选择。按日用量和单价估算，含今日暂估。月账单优先于估算，手工月账单优先于供应商账单。 |

图表按各数据源实际提供的日期生成。缺失日费显示「—」，已出账月份保留供应商金额，日估算差额不会平摊。手工月账单优先，删除手工记录可恢复已有自动数据。

点面板顶部的「刷新」可查询已接入的数据源。家庭和充电桩共用一次国网刷新。两次查询需间隔 60 秒。杭水登录后由 HA 直连网上营业厅，每 12 小时自动查询一次。仅登记水务户号不会发起查询。

缴费日历只按已确认的缴费日统计付款。没有缴费日期时，蓝点标出抄表或出账日期，账单金额在对应账期下方单列。国网没有日期的月账单不会自动记为已缴。余杭水务升级后可再次补查，给已保存的同一账单补齐日期。

在「账号接入 → 杭水直连」可补查今年已结束月份的用水记录。在「水费 → 历史账单」打开账单，按相邻抄表日期核对估算和实收，查看数据缺口。

燃气费卡片和明细显示所选月份的最新用气日期。支持历史更新通知的杭州燃气集成写入新读数后，生活缴费会立即重算费用并更新打开的明细。使用浏览器同步时，面板刷新会读取 HA 收到的记录。如需立即从服务厅取数，请在已连接的浏览器扩展里点「立即同步」。

[查看配置、计费参数和对账说明](docs/usage.md)

## 隐私与备份

- 默认仅管理员可用。在集成的「配置 → 查看权限」中可授权指定 HA 用户只读查看账单和日历。汇总传感器遵循 HA 实体权限，分享仪表盘时请检查可见范围。
- 账本保存在 HA 配置目录的 `.storage/hz_living`，包含账单、绑定关系、登记的户号和读数快照。移除配置条目后保留账本。升级、更换数据源前请备份，按敏感数据保护备份和导出文件。
- 国网和燃气登录由相应社区集成处理。杭水登录由本集成处理，登录会话与户号保存在 HA 私有文件 `.storage/hz_living.water_session`，不保存密码和验证码。请通过可信的加密连接登录，保护好备份和会话文件。
- [反馈问题](https://github.com/PristineStream/hass-hz-living/issues)时请附 HA 版本、集成版本和复现步骤。请隐藏住址、户号、账单、令牌及其他个人数据。

## 开发与验证

本地用浏览器打开 [手机端回归测试](tests/mobile.html)，检查不同屏幕尺寸下的日历筛选、月份联动、明细返回和滚动位置。页面使用模拟账本，测试完成后显示 `PASS` 或失败项。

运行 `python3 -B -m unittest discover -s tests -v` 和 `node --test tests/panel.test.cjs` 检查计费及界面逻辑。仓库中的 [HA 测试](.github/workflows/test.yaml) 在全新临时配置中检查安装、记账、可选集成、重载和卸载，不需要家庭配置或外部账号。

采用 [MIT 许可证](LICENSE)。
