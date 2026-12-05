# 菜投 · A 股基本面研究工具

[![线上历史巡检](https://github.com/guangzhouchen887-hash/caitou-open/actions/workflows/live-history.yml/badge.svg)](https://github.com/guangzhouchen887-hash/caitou-open/actions/workflows/live-history.yml)

**用市赚率看估值，用杜邦拆解看 ROE 从哪来。**

搜一家公司，把当前估值、历史变化和盈利质量放在同一页看。关键指标可以展开核对行情日期、财报期和计算原值。

**[打开联网版](https://caitou-full-web.onrender.com/)**　·　[直接看美的集团](https://caitou-full-web.onrender.com/#code=000333)　·　[体验离线演示](https://caitou-full-web.onrender.com/demo)

[![菜投联网版的美的集团个股概览](docs/midea-overview.png)](https://caitou-full-web.onrender.com/#code=000333)

*美的集团详情节选。行情和财报以打开页面时显示的日期为准。*

## 从一家公司开始

1. **看市赚率。** 展开 TTM PE 和最近五年年报加权 ROE 均值，核对当前估值如何算出。再看用 TTM ROE 计算的对照值，判断当前盈利能力和过去五年有多大差距。
2. **看 ROE 为什么变。** 打开「杜邦」，比较净利率、资产周转率和权益乘数。结合归母利润、扣非利润和经营现金流，看看变化来自哪里。
3. **回到历史和公告。** 打开「历史估值」，查看可计算的市赚率和当时可用的财报。遇到同源同口径的数据，可以进一步拆看 PE 和 ROE 对市赚率变化的影响。「原始财报」保留来源和日期。

首页每天轮换 **20 家 A 股研究样本**，可以在样本里排序和筛选，也可以直接搜索样本外的公司。发现想跟踪的公司，就加入观察名单，或选 **2–4 家**并排比较。观察名单和筛选设置保存在当前浏览器。

进阶可看神奇公式的盈利收益率和资本回报率，也可打开「研究回测」，对比同一历史入场样本的三种退出方式。低市赚率可能来自阶段性高利润，回测和指标用于核对研究假设。

## 数据覆盖与计算口径

- **联网版**无需安装或填写 Token。免费来源可能延迟、缺项或限流。页面分别显示行情时间、财报期和查询时间，有内置财报档案时可以先看档案。
- **样本排序**在可比较的共同交易日或财报期内进行，并显示参与家数。同一天的行情来源和采集时刻可能不同。「各公司最新数据」保留各自的日期。
- **港股**支持五位代码（如 `01211`）、带市场的代码（如 `01211.HK`）和港股名称查询。展示可用行情、币种与财报。港股估值暂未接入可核验的口径。
- **离线演示**使用虚构数据。可搜索「青禾制造」体验完整的估值历史和杜邦拆解。

<details>
<summary>查看公式、财报时点与来源</summary>

| 指标 | 菜投的计算口径 |
| --- | --- |
| 市赚率 | TTM PE ÷ 连续五份年报披露的加权 ROE 算术均值。ROE 为 20% 时分母按 20 计。对照口径用 TTM 归母利润和两端平均归母净资产估算 TTM ROE。 |
| 杜邦 | 合并净利率 × 总资产周转率 × 权益乘数。使用同源年报，资产和权益使用期初、期末均值。拆出的合并 ROE 与公告披露的归母加权 ROE 口径不同，反推值另有标注。 |
| 神奇公式 | 在同一行情日和财报期内，分别比较盈利收益率和资本回报率，再按两项名次和排序。详情展示免费数据下的近似口径，以及金融、公用事业、经营资本过小等不适用原因。 |

**一个实际的数据问题**

回看某天的估值，只能使用当时可确认已披露且可用的 ROE。菜投会列出历史 PE 来源与分母采用的年报。若五年 ROE 缺项，或同一天的估值原值冲突，就显示原因。上游历史 PE 未提供底层财报版本时，计算依据会保留这项限制。

筛选中的「单季扣非利润大幅下降」比较最新单季与上年同季。上年同季至少盈利 100 万元且本期转亏或同比下降至少 50% 时触发。行业或财报版本无法核对时标记待复核，金融企业单独处理。

方法参考 [丁宁市赚率原文](https://xueqiu.com/9363345092/60094939) 和 [Joel Greenblatt 神奇公式](https://magicformulainvesting.com/Home/Faqs)。

</details>

### 联网来源与缺项处理

目前在美的集团、贵州茅台、苏泊尔、招商银行四个重点样本使用已核对的 2016–2025 年度披露数据。历史估值卡显示每家公司覆盖的报告年度和可追溯点数。苏泊尔的调整值按调整公告日期生效。其他公司的可用历史依赖带日期的供应商快照，缺失的报告期逐项显示。历史 PE 沿用行情供应商口径。

默认部署配置展示少量真实年报样本。运营者显式启用 `CAITOU_ENABLE_AKSHARE=1` 并安装联网依赖后，才会启动联网模式。可通过 `/healthz` 确认实际模式和程序版本。

本仓库的 `render.yaml` 用于自行部署样本版。官方联网站点由独立的 `caitou-full-web` 部署仓库管理，其生产 Blueprint 明确启用联网财报并关闭进程内查询。

公开联网服务部署后，检查 `/healthz` 返回预期版本且 `mode` 为 `live`。联网财报默认使用可在超时后结束的查询子进程。进程内模式可用 `CAITOU_INPROCESS_FETCH=1` 启用，超时后仍在执行的请求会占用并发名额直到结束。

| 数据 | 联网来源与缺项处理 |
| --- | --- |
| A 股结构化财报 | 东方财富财务分析接口优先，数据中心仅补缺失的报表期。二者共享数据提供商。原始披露可在[巨潮资讯](https://www.cninfo.com.cn/)或相应交易所核对。 |
| A 股行情与历史估值 | 现有行情入口使用东方财富，部分实时市值可回退到腾讯行情。历史估值优先使用东方财富历史 TTM PE，可回退至 AKShare 提供的百度估值接口。 |
| 港股财报 | 保留既有港股查询。披露文件可在[披露易](https://www.hkexnews.hk/index.htm?sc_lang=en)核对。 |
| 每日样本 | 联网模式下，本轮失败或仅取到旧财报的公司最多再试两次。页面保留可用财报和报告期，服务重启后进程缓存会重新建立。 |

## 本地运行与部署

**离线浏览**

下载并解压仓库，双击 `index.html`。单文件演示可直接打开。

**本地联网**

需要 Python 3.10 或更新版本。在仓库根目录执行，然后打开[本机页面](http://127.0.0.1:8046/)。

```sh
python -m pip install -r requirements-web.txt
python -B hosted.py --real
```

直接运行 `python -B hosted.py` 进入虚构演示。Windows 也可以双击带版本号的启动文件。真实模式缺少联网依赖时仍可查看随项目提供的财报档案。

<details>
<summary>部署、查询限额和回归测试</summary>

- 部署配置见 [Dockerfile](Dockerfile) 和 [render.yaml](render.yaml)。`CAITOU_ENABLE_AKSHARE=1` 启用免费联网，`CAITOU_PUBLIC_SNAPSHOT` 可指定获准发布的 JSON 快照，健康检查入口是 `/healthz`。
- [线上冒烟检查](.github/workflows/live-history.yml) 每天北京时间 08:17 检查四家重点样本，也可从 GitHub Actions 手动运行。每家至少应有 20 个可计算点，且所有可计算点的五年 ROE 都应能追溯到公告。基线是每家 21 个点，预留一个点给行情缺期。
- 线上未命中缓存的手动查询受每 IP 每分钟 20 次、滚动 24 小时 200 次限制。缓存命中、样本进度和内置档案不计入这项限额。上游失败后通常至少等五分钟才重试。
- 复现离线演示和运行测试的命令如下。

```sh
python -B build_demo.py
python -B -m unittest discover -v
```

</details>

## 贡献公司公告 ROE 核验档案

开源版历史市赚率的公信力来自逐年可点开的官方年报 PDF 链接。欢迎按以下流程通过 PR 补充新的公司公告核验数据：

1. 从巨潮资讯或交易所官网找到目标公司连续年份的原始年度报告 PDF（记录报告期 `period`、首次披露日 `ann`、版本可用日 `available_at`、加权平均 ROE 原值 `roe` 与官方 HTTPS 链接 `source_url`）。
2. 按现有格式同步补充 [disclosed_roe_catalog.json](disclosed_roe_catalog.json) 与 [program/disclosed_roe.py](program/disclosed_roe.py)。
3. 在仓库根目录运行校验脚本与离线测试，确保全部通过后再提交 PR：

```sh
python -B check_disclosed_roe_catalog.py
python -B -m unittest discover -v
```

## 项目作者与协作

- **项目作者 [@guangzhouchen887-hash](https://github.com/guangzhouchen887-hash)** 负责产品方向、基本面研究框架和实际使用验收。
- **Codex** 参与主要开发、回归测试、文档与发布。
- **DeepSeek（DS Harness）** 参与独立代码复核和财务口径交叉检查。

当前程序版本 **v2.38.51**。自有代码按 [MIT 许可](LICENSE) 发布。第三方来源、公告和数据沿用各自的使用条件。菜投用于个人研究与学习，不提供个性化投资建议。 [版本记录](PUBLIC_RELEASE.md) · [问题与勘误](https://github.com/guangzhouchen887-hash/caitou-open/issues)
