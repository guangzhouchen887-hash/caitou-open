# 菜投 · A 股基本面研究工具

**[打开菜投在线版](https://caitou-full-web.onrender.com/)** · [在线演示（虚构数据）](https://caitou-full-web.onrender.com/demo)

在线版无需安装。可搜索名称或六位代码，首页展示每日 20 家，榜单随取数完成陆续填入。

**搜一家公司，在同一页看历史和最新市赚率、杜邦拆解、神奇公式原值。** 菜投用来缩小研究范围，最终要结合公司公告和商业模式判断。

[![菜投离线演示首页](docs/preview.png)](index.html)

## 30 秒体验

**看真实公司**。Windows 双击带版本号的启动文件。首页先显示四家真实年报入口，并链接到原公告。联网依赖可用时，当天 20 家陆续形成三榜，也可搜索名单外公司。

1. 下载并解压后，双击 [index.html](index.html)。支持离线打开，页面顶部标明所有示例财务数据均为虚构。
2. 在首页切换「市赚率」「杜邦 ROE」「神奇公式」三个榜单。每张榜展示同一组 20 家示例公司。
3. 搜索 **青禾制造**，点进详情。先看历史市赚率如何变化，再看 ROE 由利润、周转和杠杆怎样组成，最后展开神奇公式的计算原值。

## 在本机运行 Python 版

使用 Python 3.10 或更新版本。在项目目录运行以下命令，然后访问 [本机研究版](http://127.0.0.1:8046/)。

```text
python -B hosted.py
```

直接运行上述命令默认进入虚构演示。要用真实数据，运行 `python -B hosted.py --real`。Windows 启动文件默认进入真实模式。如果缺少联网依赖，首页仍能查四家年报。联网无需填写 Token。

### 使用免费联网来源

联网模式由运行者显式启用。请先确认数据源允许对应的使用方式，尤其是公开托管、缓存和二次分发。联网后用真实名称或六位股票代码查询。免费接口可能延迟、限流或缺项。

```powershell
python -m pip install -r requirements-web.txt
$env:CAITOU_ENABLE_AKSHARE = '1'
python -B hosted.py
```

如有获准发布的 JSON 快照，可通过 `CAITOU_PUBLIC_SNAPSHOT` 加载，格式见 `program/demo_snapshot.json`。选择部署方允许的模式后，容器从环境变量读取配置，健康检查入口为 `/healthz`。

## 指标怎么看

| 指标 | 计算和比较边界 |
| --- | --- |
| 市赚率 | TTM PE 除以连续五年披露的年报加权 ROE 均值，20% 按 20 计。最新值使用行情时点能确认已披露的利润。历史值使用明确标记的历史 TTM PE 与当时可用的 ROE。 |
| 杜邦 | 合并净利率 × 总资产周转率 × 权益乘数。排行榜比较同一财年的完整拆解；有反推净利率会标注。 |
| 神奇公式 | 按同一行情日、同一财报期，分别对盈利收益率和资本回报率排位，再按两项名次和升序排列。免费数据下采用详情列明的近似口径。金融、公用事业、经营资本过小及缺项公司不参与排名。 |

实时行情是带时间戳的快照。每张榜比较的是页面列出的同一组样本，历史 PE 来源未提供修订档案。工具用于个人研究与学习，不提供个性化交易或投资建议。

方法参考 [丁宁市赚率原文](https://xueqiu.com/9363345092/60094939) 和 [Joel Greenblatt 神奇公式](https://magicformulainvesting.com/Home/Faqs)。

## 复现和发布状态

```text
python -B build_demo.py
python -B -m unittest discover -v
```

`build_demo.py` 使用确定性的虚构财务原值生成快照和单文件演示。目录内的 SHA-256 清单记录打包文件。当前版本为 **v2.38.23**。项目自有代码按 [MIT](LICENSE) 发布。第三方来源、公告及数据沿用各自的权利和使用条件。勘误与权利问题可通过 [Issues](https://github.com/guangzhouchen887-hash/caitou-open/issues) 反馈。详见 [发布核对](PUBLIC_RELEASE.md)。
