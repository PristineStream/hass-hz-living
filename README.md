# 杭州生活缴费

在 Home Assistant 里查看家庭电费、独立充电桩电费、水费和燃气费。按月核对账单，按日查看用量与费用，切换到缴费日历查看已缴和到期记录。账本保存在本机，支持手工记账和关联已有数据源。

面向中国杭州家庭，界面使用简体中文，按上海时区和人民币记账。估算使用浙江居民电价和杭州居民燃气价参数，其他地区请核对适用范围。此社区集成不发起支付或代扣。

![模拟账单演示，包含月费用、费用日历及近半年趋势](docs/overview.png)

图中使用模拟数据。水费按月记录，因此本月费用合计包含水费，日费小计只包含有逐日金额的项目。

<!-- ha-marketplace:exclude-start -->

## 安装

支持 Home Assistant 2026.11 及以上版本。管理员可直接打开 Marketplace 的仓库页面。

[![在 Home Assistant Marketplace 中打开](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=PristineStream&repository=hass-hz-living&category=integration)

1. 在「设置 → Marketplace」选择「从链接添加」，填入 `https://github.com/PristineStream/hass-hz-living`。如有提示，按向导连接 GitHub，类型选择「集成」。
2. 安装后按提示重启 Home Assistant。已有同名本地版的用户请先备份，保留原配置条目。
3. 也可以从[正式版本](https://github.com/PristineStream/hass-hz-living/releases/latest)下载 `hz_living.zip`，解压到 HA 配置目录，确认存在 `custom_components/hz_living/manifest.json`，重启后继续。

<!-- ha-marketplace:exclude-end -->

## 开始使用

在「设置 → 设备与服务 → 添加集成」搜索「杭州生活缴费」，完成添加后从侧栏打开「生活缴费」。每个 HA 实例共用一个账本。管理员可直接点「记账」录入第一张账单，无需开通任何外部账号。

在「账号接入」中按需添加数据源。以下两个社区集成都需要另行安装。

| 项目 | 自动数据来源 | 使用提示 |
| --- | --- | --- |
| 家庭电费 | [国家电网 state_grid](https://github.com/tiejiang29/state_grid) 或已有 HA 实体 | 按户号尾号选择电表，核对峰谷或非分时计价方式 |
| 充电桩 | 同一国网账号下的独立电表或独立 HA 实体 | 共用家庭电表时，充电桩选「不使用国网电表」，避免重复计费 |
| 水费 | 已有 HA 水费实体 | 杭州水务户号仅作本地登记。可手动记录支付宝生活缴费中的账单，不会自动查询支付宝或水务平台 |
| 燃气费 | [杭州燃气 Hangzhou Ranqi](https://github.com/sunfang1cn/hass-hangzhou-ranqi) | 原版按日留存每日传感器读数，首次接入无法补齐早期用量。兼容已提供历史服务的版本 |

图表按各数据源实际提供的日期生成。缺失日费显示「—」，已出账月份保留供应商金额，日估算差额不会平摊。手工月账单优先，删除手工记录可恢复已有自动数据。

[查看配置、计费参数和对账说明](docs/usage.md)

## 隐私与备份

- 面板和账本接口仅管理员可用。汇总传感器遵循 HA 实体权限，分享仪表盘时请检查可见范围。
- 账本保存在 HA 配置目录的 `.storage/hz_living`，包含账单、绑定关系、登记的户号和读数快照。移除配置条目后保留账本。升级、更换数据源前请备份，按敏感数据保护备份和导出文件。
- 登录由相应社区集成的配置流程处理。生活缴费不会在账本中保存密码和验证码。请仅在可信网络中授权并核对第三方集成来源。
- [反馈问题](https://github.com/PristineStream/hass-hz-living/issues)时请附 HA 版本、集成版本和复现步骤。请隐藏住址、户号、账单、令牌及其他个人数据。

## 开发与验证

运行 `python3 -B -m unittest discover -s tests -v` 和 `node --test tests/panel.test.cjs` 检查计费及界面逻辑。仓库中的 [HA 测试](.github/workflows/test.yaml) 在全新临时配置中检查安装、记账、可选集成、重载和卸载，不需要家庭配置或外部账号。

采用 [MIT 许可证](LICENSE)。
