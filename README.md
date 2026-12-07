# ZJU-ICAL-PY

当前维护仓库：[Ayanami-WU/zju-ical-py_Beta](https://github.com/Ayanami-WU/zju-ical-py_Beta)。

> [!NOTE]
> 本仓库基于 [Xecades/zju-ical-py](https://github.com/Xecades/zju-ical-py) 继续开发，保留原上游的实现、署名和来源说明。
>
> 本项目是基于 [ZJU-ICAL 项目](https://github.com/cxz66666/zju-ical)的 Python 重构版本，更换了调用 API，目前**支持本科生和研究生的课程表**生成。本文档部分参考原项目的 README。
>
> 原项目按 LGPL-2.1 协议开源，本项目继承了原项目的协议。
>
> 研究生系统的 API 调用参考了 [Celechron 项目](https://github.com/Celechron/Celechron/blob/main/lib/http/zjuServices/grs_new.dart)。

将 ZJU 本科生/研究生课程表转换为 iCal 日历格式，方便地导入到 Windows/macOS/Linux/Android/Harmony OS/iOS/iPadOS/watchOS/Wear OS 上，支持：

- 自动调休安排（由作者不定期维护）
- 考试安排，包括考点教室、考试座位（**目前仅支持本科生**）

## Docker 多用户订阅服务

新增独立的 Web 管理页与后台刷新 worker。用户在学校官方页面登录后，按路径提供本科教务 `JSESSIONID` 和教务 `JSESSIONTOKEN`，或研究生 `X-Access-Token`，即可获取独立的私人订阅 URL；**服务不接收统一认证密码或全局 SSO Cookie**。本科节点 Cookie 可在首次成功查询后自动学习并加密保存。支持定时更新、链接撤销/重置、管理密钥找回和删除数据；原 CLI 与单用户 `webical.py` 保留。

网页也提供本机账号密码助手：密码仅用于本机向学校认证，生成教务专用会话文件后在网页导入。部署步骤及会话获取方式见 [Docker 服务文档](docs/docker-service.md)。学校会话过期后需要重新提供，研究生考试与服务版待办暂不支持。

手机本科用户可通过学校页面的本机采集脚本获取课程与考试，再上传课表快照；不读取或上传登录 Cookie、密码，更新时需要重新采集上传，原订阅链接保持不变。iOS Safari 可配合 Userscripts，Android Firefox 可配合 Violentmonkey；手机实机兼容性需验证。当前 iOS Cookie-Editor 无法取得所需的 HttpOnly JSESSIONID，不能用于会话授权路径。

服务持久化使用 PostgreSQL，支持注入文件路径、数据库双向 TLS、原生 Web mTLS 与精确 Peer URI 校验，以及可选的标准 OTEL 追踪。平台部署声明与环境参数在独立部署仓库维护；本仓库只保留本机开发示例。旧 SQLite 安装使用保留订阅密钥的[迁移流程](docs/docker-service.md#sqlite--postgresql-迁移)。

> [!WARNING]
> 当前项目仍处于测试阶段，可能存在未知的问题，欢迎向[当前维护仓库提交 Pull Request](https://github.com/Ayanami-WU/zju-ical-py_Beta/pulls)。

## 免责声明

**该项目仅供学习交流使用，作者不对产生结果正确性与时效性做实时保证，使用者需自行承担因程序逻辑错误或课程时间变动导致的后果。**

CLI 默认在使用者本机运行。多用户订阅服务在部署者的服务器上加密保存教务专用会话与日历缓存，不接收统一认证密码；部署者对服务器与加密密钥拥有控制权，使用前请确认信任该部署者。

## 开始使用

首先从当前维护仓库克隆本项目：

```sh
git clone https://github.com/Ayanami-WU/zju-ical-py_Beta.git
cd zju-ical-py_Beta
```

安装 **3.12** 及以上的 Python 环境（更低版本未经测试），然后使用以下命令安装依赖库：

```sh
pip install -r requirements.txt
```

> [!CAUTION]
> 由于所有代码均在本地运行，请在使用前使用 `git pull` 确保代码是最新的，**尤其是调休安排发生了更新的时候**，你也可能希望在考试安排出来之后重新运行程序来获得考试地点、座位等信息。

`zjuical.py` 即为主程序，使用以下命令运行：

```sh
python zjuical.py -u [username] -p '[password]'
```

其中 `[username]` 为浙江大学统一身份认证用户名（即学号），`[password]` 为统一认证密码，无需方括号，外部引号需保留（防止密码中有特殊字符导致参数传递错误）。例如，假如你的学号为 3230100000，密码为 123456，那么你需要运行：

```sh
python zjuical.py -u 3230100000 -p '123456'
```

运行后默认按 `学院_专业_行政班_姓名_学号_学期课程与考试表.ics` 命名；无法获取学生信息时只使用学期和内容类型。使用 `-o zjuical.ics` 可指定固定文件名，已有文件需添加 `-f` 才会覆盖。更多参数请使用 `python zjuical.py --help` 查看。

默认配置已更新为上游的 **2026–2027 秋冬学期**，包含节假日调休安排。旧学期仍可通过 `-c configs/config.2025-2026.FW.json` 等配置文件选择。

### 导出筛选与登录选项

- `--exams-only`：只导出考试；仍会读取课表以匹配考试所属课程和教师。
- `--courses-only`：只导出课程，不请求考试接口。
- 两个筛选参数互斥；不指定时导出课程和考试，动态文件名同步体现内容类型。
- `--delay 1.5`：指定请求间隔，单位为秒，默认 1.5；允许设为 0，不接受负数。
- `--skip-verification-and-use ugrs` / `grs`：指定本科生或研究生登录途径。
- 原 `--skip-verification` 参数继续兼容；无法识别学号时使用本科生途径，研究生请明确指定 `grs`。

## 代码更新

由于代码完全在本地运行，所以**需要用户手动更新仓库**，强烈建议在每次运行前使用 `git pull` 命令更新代码，以确保获取到最新的调休安排和考试安排。

## 进阶使用 / 生成待办 DDL 日历

通过添加 `--include-todos` 参数，可以一并生成**来自学在浙大的课程作业待办事项**日历，方便在日历应用中查看课程作业的截止时间。 例如：

```sh
python zjuical.py -u 3230100000 -p '123456' --include-todos
```

在作业完成后，再次生成日历文件时，已完成的作业会自动从日历中移除。因此推荐配合 `webical.py` 使用，以实现自动更新（见下文）。

`--include-todos` 可与导出筛选参数或 `--all` 组合；显式指定后会额外加入待办事项，即使同时使用 `--exams-only` 或 `--courses-only`。

## 进阶使用 / 生成多学期日历

默认情况下，`zjuical.py` 只会生成当前学期的课程表。如果你想**生成所有学期的课程表**，可以通过添加 `--all / -a` 参数来实现，例如：

```sh
python zjuical.py -u 3230100000 -p '123456' -a
```

该功能的实现原理是枚举合并 `configs/` 目录下的所有配置文件，**目前支持从 2022-2023 秋冬学期开始的所有学期**。

## 进阶使用 / `webical.py`

如果你想省去每次**代码更新**、**手动运行**的麻烦，可以使用 `webical.py` 脚本，它会在后台自动更新自身代码、运行并生成日历文件，并提供 HTTP 服务，从而能够在日历软件中直接订阅。

> [!CAUTION]
> 部分日历软件要求订阅链接**可在公网访问**，例如 Apple Calendar。因此以下步骤假定你已拥有一个公网 IP 或域名。除此之外，**理论上**日历的爬取是需要 ZJU 校网的，因此可能需要使用 [zju-connect](https://github.com/Mythologyli/zju-connect) 等工具在服务器上部署校网 VPN。（但是本人在测试的时候发现不需要校网也能访问，如果你能正常使用可以忽略这一步）
>
> **注意**：当前 `webical.py` 未做 HTTP Auth 鉴权，因此任何人只要知道你的公网 IP 和端口号就能访问你的日历文件，存在一定的隐私风险，请谨慎使用，见 [\#6](https://github.com/Xecades/zju-ical-py/issues/6)。

在安装完依赖后，使用以下命令运行：

```sh
python webical.py "[传递给zjuical.py的参数]"
# 例如:
# python webical.py "-u 3230100000 -p '123456' -f"
```

注意，**引号必须保留**，其内部的值会被直接传递给 `zjuical.py` 作为参数。默认设定每隔 1 小时自动更新并运行一次日历爬取。订阅服务会在未指定输出路径时自动补充 `-o zjuical.ics`，确保动态命名不会影响订阅；如自行传入 `-o`，应保持为 `zjuical.ics`。你**必须在其中添加 `-f` 参数**以强制覆盖之前的文件，否则会导致日历文件无法更新。

除此之外，可通过 `-p` 参数指定 HTTP 服务端口，默认端口为 5273。开启服务后，你可以在日历软件中订阅 `http://[你的公网IP]:5273/zjuical.ics`。使用 `--help` 可查看更多参数。

## 开发计划

- [x] 提供网页版订阅，自动推送更新
- [x] 支持研究生课程表 by [\#11](https://github.com/Xecades/zju-ical-py/pull/11)
    - [ ] 支持研究生考试安排
- [ ] 提供更安全的传参方式
- [ ] 整合 zju-connect

## 贡献代码

欢迎向[当前维护仓库提交 Pull Request](https://github.com/Ayanami-WU/zju-ical-py_Beta/pulls)！请在贡献代码前，安装 `ruff` 并使用

```sh
ruff format .
ruff check --fix .
```

对代码进行格式化和检查，以保证代码风格一致。

离线回归测试使用模拟接口响应，不需要账号或联网：

```sh
pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```

### 历史配置合并说明（2026-11-09）

合并 `Ayanami-WU/main` 的历史时，保留当前功能、上游的 2026–2027 秋冬默认配置，以及 `configs/config.2025-2026.SS.json` 等历史配置。三个独有提交均保留在 Git 历史中，未重新应用其中被上游拒绝的旧调休规则。

| 提交 | 与上游的关系和处理方式 |
| --- | --- |
| `bcd680e` | 春夏学期选择和起止日期已由上游 `945f724` 包含；清明、春季校运会、劳动节及端午的调休差异未被采纳，保留上游历史配置。 |
| `4bf6887` | 合入的上游 `19d1521` 及其代码更新已在当前历史中；本次保留此合并提交本身。 |
| `ce2b2cd` | 将当时默认配置的 `lastUpdated` 改为 `20260302`；当前默认配置已采用上游的 `20260917`，历史配置保留其自身更新时间。 |

这三个提交曾提交为 [上游 PR #15](https://github.com/Xecades/zju-ical-py/pull/15)，于 2026-03-02 关闭、未合并。[维护者的说明](https://github.com/Xecades/zju-ical-py/pull/15#issuecomment-3982038380)指出，原春夏配置已正确，替换后的调休规则会导致清明节仍有课程；教学安排应以《本科生院 研究生院关于2026年上半年部分节假日教学安排的温馨提醒》为准，不能直接套用国家放假安排或校历。本次合并仅保留这些提交的历史，不将被否决的配置应用到默认或多学期导出中。
