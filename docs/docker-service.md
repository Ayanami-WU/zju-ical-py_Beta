# Docker 多用户订阅服务

本服务将现有课表/考试导出能力包装为 Web 管理页和独立刷新 worker。原来的 `zjuical.py` 和单用户 `webical.py` 继续保留；Docker 服务不执行 `git pull`，更新时重新构建镜像。

## 认证方式

**本服务不接收浙大统一身份认证密码，也不使用 `iPlanetDirectoryPro` 全局 SSO Cookie。** 用户只在浙大官方网页输入密码，完成登录后，把教务系统专用的会话凭据交给本服务。

交互参考了 [NeverRun-fe](https://github.com/5dbwat4/NeverRun-fe/blob/5805beead59994af3249e0a050f56454a228aafd/src/pages/first-time.vue) 的 Token 入口，未复制其代码。它使用的体育系统 JWT 无法查询本项目的教务接口。

| 学生类型 | 接收的凭据 | 如何获取 |
| --- | --- | --- |
| 本科生 | `zdbk.zju.edu.cn` 的 `JSESSIONID`（路径 `/jwglxt`）、另一条 `JSESSIONID`（路径 `/`）及 `JSESSIONTOKEN`；若存在负载均衡 `route` 也可填写 | 在开发者工具的“应用/存储 → Cookie → zdbk.zju.edu.cn”中按路径分别复制。2026-11-17 真实查询确认当前会话需要两条不同路径的会话及教务 JWT，并使用 AJAX 请求头；不需要全局 `JWTUser` 或 `JSESSIONPREJSDM` |
| 研究生 | `yjsy.zju.edu.cn` 的 `X-Access-Token` | 在官方系统登录后，从开发者工具的网络请求头中复制值 |

不要粘贴完整 Cookie、请求头、密码、全局 SSO Cookie 或体育系统 JWT。普通网页受浏览器同源策略限制，无法自动读取学校 Cookie。可以手动复制会话，也可以使用下方本机助手生成并导入会话文件；密码既不经过本服务前端表单，也不发给本服务后端。

### 本机账号密码登录

手机用户可优先使用下一节的本机课表采集路径，无需运行 Python。

网页“用本机账号密码获取会话”入口提供可审阅源码的登录助手压缩包。下载、解压后，在该目录打开终端运行：

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m server.local_login
```

仓库开发环境可先安装 `requirements-login.txt`，然后执行最后一条命令。研究生添加 `--kind grs`。Windows 使用 `.venv\Scripts\python.exe` 替代 `.venv/bin/python`。

在交互终端输入学号与不回显的密码；不支持通过参数、环境变量或管道传入密码。助手只连接学校固定 HTTPS 域名，校验证书并约束每次请求和重定向，登录子进程最多运行 75 秒且不自动重试。进程结束后不保留认证 Cookie jar；只将白名单内的教务专用会话写入本机 `teaching-session.local.json`，文件权限为 `0600`，拒绝覆盖已有文件。现有文件请移走，或使用 `--output` 指定新文件名。

网页选择“导入本机会话文件”后，只在本机解析并填写表单；检查学号和订阅设置，同意保存并提交后才上传教务会话。文件不含密码、全局 `iPlanetDirectoryPro` 或 `JWTUser`，但仍可用于访问教务系统，导入后可自行删除。服务器下载包仅包含明确选择的公开源码、配置及许可证，不包含部署密钥、数据库或本机文件。

学校若要求验证码、二次认证或改变登录流程，助手会停止；请使用官方页面登录后手动提供会话。本机进程会短暂处理密码，无法保证抵御已被控制的电脑，也不宣称 Python 字符串可被可靠清零。此路径不提供无人值守的密码重新登录，教务会话过期后需要重新运行助手或更新会话。

### 手机本机采集（本科教务）

用户反馈证实当前 iOS Cookie-Editor 提示无法读取 HttpOnly Cookie，不能取得会话授权所需的 JSESSIONID。此前“支持 iOS Safari 导出所需会话”的指引不成立；这里改用学校页面的同源请求采集，不尝试读取 Cookie。

1. iPhone/iPad 在 Safari 安装 [Userscripts](https://apps.apple.com/app/id1463298887)；Android 在 Firefox 安装 [Violentmonkey](https://addons.mozilla.org/firefox/addon/violentmonkey/)，启用并授予本科教务域名的脚本运行权限。
2. 在订阅网页选择“手机本机采集”，打开“安装本机课表采集脚本”链接。iOS 用户在该 `.user.js` 页面打开 Safari 扩展菜单中的 Userscripts，确认安装；也可按管理器的官方说明将脚本保存到其脚本目录。
3. 通过浙大官方页面登录并进入本科教务页，打开右下角“ZJU Calendar 本机采集”。选择学期及“课程与考试”或“仅课程”，点击采集。脚本只调用学校当前同源的课程与考试查询接口，浏览器会正常携带 HttpOnly Cookie；脚本不读取 Cookie、密码或浏览器存储，也不自动向订阅服务器发送数据。
4. 采集完整后点击复制；回到订阅网页粘贴课表 JSON，点击核对，确认学号、学期和记录数量。确认加密保存并替换快照后上传。若剪贴板 API 失败，脚本会选中文本，由用户长按复制。
5. 保存管理密钥并在日历 App 中订阅。下次先进入原订阅，再上传新快照；不用重复创建订阅或修改日历 URL。

**此模式没有云端学校登录会话，不会自动访问学校。** 用户在手机重新采集上传后，日历 App 才能在下一次刷新时取得变化。只支持当前配置内的完整本科课程/考试快照，不支持待办或研究生采集。考试采集失败会中止，不会偷偷生成缺少考试的“成功”快照；可明确选择“仅课程”重新采集。

采集内容只含学号、学期、课程与考试所需字段，拒绝 Cookie、密码、全局身份或其他未知字段。服务器在有时限的离线子进程中复用校历、调休和 UID 规则生成日历；只加密保存生成的日历和订阅设置，不保存原始采集 JSON。上传失败或学期不完整时保留旧缓存；更新采用版本检查防止旧任务覆盖新快照。转换已有教务会话订阅为快照时保留原订阅链接并使在途旧采集结果失效。

快照 API 请求体最多 512 KiB，其他 API 仍为 16 KiB；转换最多 30 秒，失败响应不包含学校原始内容。此功能使用 PostgreSQL 持久化；手动快照不会被后台 worker 排队。脚本和管理器的真实手机兼容性、当前学校接口仍需用户实机联调；离线模拟测试不能替代这项验证。

### 整包 Cookie JSON 导入（电脑 / Android Firefox）

复用 [Cookie-Editor](https://cookie-editor.com/) 的 JSON 导出格式，供能读取必要 Cookie 的电脑浏览器及 [Android Firefox](https://addons.mozilla.org/firefox/addon/cookie-editor/) 使用。当前 iOS Safari 版本不能通过这条路径取得所需 HttpOnly JSESSIONID；安装或启用扩展不等于能读取该会话。这是独立的开源扩展，无需我们分发或修改其代码。

1. 在手机安装上述官方扩展，仅允许其访问 `zdbk.zju.edu.cn`。
2. 在同一浏览器通过学校官方页面登录，进入本科教务页面。
3. 在该页面打开 Cookie-Editor，选择导出 **JSON** 并复制。
4. 回到订阅网页的“手机登录：一次导入会话”，粘贴并点击“读取并填写会话”。
5. 填写学号，检查学期、导出范围和保存同意后创建订阅。

整包只在浏览器本机解析。筛选器仅保留 `zdbk.zju.edu.cn` 下按路径匹配的两条 `JSESSIONID`、`JSESSIONTOKEN` 和 `route`，不返回或上传原始 JSON、`JWTUser`、`iPlanetDirectoryPro`、其他域名或未知 Cookie。筛选器忽略过期和带分区信息的 Cookie；有效会话值冲突或缺少必要路径时会报错，不会根据数组顺序猜测。解析完成立即清空原始输入框；创建前不会自动提交。Android Chrome 不支持该扩展路径，请使用上述受支持的 Firefox；研究生的 `X-Access-Token` 仍需手动获取或通过本机助手生成。

扩展具有读取所授权网站会话的能力，只授予教务网站所需权限。JSON 仍属于敏感会话，请勿发到聊天或分享给他人，导入后可清理剪贴板。当前验证覆盖解析器、公开下载包和桌面浏览器界面，手机实机和真实账号认证需用户联调。

专用会话仍具有对应教务系统中的账户权限，不是学校签发的“只读课表授权”。服务只调用项目已有的课程和考试查询接口，并通过 TLS 验证连接。学校可能限制会话时效、来源 IP 或调整 Cookie 机制；跨设备复用是否可用及有效期仍需用本人账号验证。服务不能延长学校会话有效期，会话过期后需在管理页重新提供。

目前支持课程和本科生考试；研究生考试接口仍未适配。学在浙大待办需要独立会话，服务版暂不提供，原 CLI 的 `--include-todos` 保留。

## 运行与配置契约

正常服务启动使用 PostgreSQL。未配置数据库时直接失败，不自动创建 SQLite 数据库。SQLite 仅保留给旧数据读取与离线回归测试。Web 与 worker 使用相同数据库及同一份原加密主密钥；应用容器不需要持久文件卷。ICS、课程缓存、凭据、订阅读取密钥、管理会话和频率限制都在 PostgreSQL 中。

环境相关的域名、数据库地址、证书、参数及部署清单由独立部署仓库和 Axiops 配置资源管理，不放进服务镜像。服务只理解以下环境变量和文件，不需要理解 Axiops 资源模型。

| 输入 | 作用 |
|---|---|
| `PUBLIC_URL` | 无路径的 HTTPS 公共入口；迁移时保留原值 |
| `ZJUICAL_KEY_FILE` | 原 Fernet 主密钥文件路径，必须与旧数据对应 |
| `DATABASE_URL_FILE` | PostgreSQL libpq 连接串文件路径；也可用 `DATABASE_URL`，两者互斥 |
| `PGHOST` / `PGPORT` / `PGDATABASE` / `PGUSER` / `PGPASSFILE` | 不提供连接串时可用标准 libpq 参数；至少提供 PGHOST 和 PGDATABASE |
| `PGSSLMODE` | 默认并要求 `verify-full`，同时校验 CA 和主机名 |
| `PGSSLROOTCERT` | 数据库服务端 CA 文件路径 |
| `PGSSLCERT` / `PGSSLKEY` | 数据库客户端证书及私钥文件路径，必须成对提供 |
| `ZJUICAL_MTLS_ENABLED` | 原生 mTLS 开关，启用时必须完整提供下列四项 |
| `ZJUICAL_TLS_CERT_FILE` / `ZJUICAL_TLS_KEY_FILE` | Web 服务端 PEM 证书链与私钥文件路径 |
| `ZJUICAL_TLS_CA_FILE` | 用于验证 Peer 客户端证书的 CA 文件路径 |
| `ZJUICAL_PEER_URI` | 唯一允许访问的 Peer URI SAN，与平台注入值完全匹配 |
| `ZJUICAL_BIND_HOST` / `PORT` | 默认监听 0.0.0.0:5273 |
| `SYNC_INTERVAL` / `SYNC_TIMEOUT` | 同步间隔默认 3600 秒、子任务超时默认 180 秒 |
| `TRUSTED_PROXY_HOPS` | 默认为 0，只有明确核实代理处理约定后才增加 |

证书、私钥及连接串采用环境变量所指的文件路径，不将其内容复制进环境变量或镜像。PostgreSQL 的客户端私钥需满足 libpq 权限要求：进程所有的 0600 文件，或 root 所有且进程组可读的 0640 文件。部署平台应为注入文件配置正确权限；程序不修改平台注入文件。无密码的证书身份连接也支持。

Web 使用 Gunicorn gthread，TLS 最低 1.2，要求客户端证书链有效且 URI SAN 与注入的 Peer URI 精确相同。同一 CA 下其他工作负载的证书仍被拒绝。Peer 身份从真实 TLS socket 获取，不接受 HTTP 头伪造；缺少文件或配置不完整时不降级为 HTTP。健康检查也经 Peer 的 mTLS 路径访问，不额外暴露明文探针端口。证书轮换与配置变化通过平台的 reconcile/restart 管理。

读取链接只能访问日历，管理接口仍要求管理会话、Origin 与 CSRF。mTLS 不替代用户管理授权。默认关闭 URI 访问日志，解析器/TLS 错误日志也不输出完整请求或异常正文。

平台若只能以 root:root / 0400 注入私钥，可显式使用 `python -m server.bootstrap web`（worker 对应 `worker`）及 `ZJUICAL_BOOTSTRAP_SECRETS=true`。仅启动交接阶段使用 root，读取白名单内的私密文件后，在 `/dev/shm` 的独立内存目录保存 UID 10001 / 0600 副本，清空附加组、降权到 10001:10001、设置 no_new_privs，然后 exec 服务。原注入文件不变；不把副本写入持久卷。该路径只支持 Linux，拒绝符号链接、非常规或过大文件以及非 tmpfs 运行目录；需 CHOWN、SETUID、SETGID 启动能力。默认镜像仍直接以非 root 用户启动，不隐式启用交接。

全新安装须使用独立空库及新主密钥，不执行迁移工具；重新创建订阅，旧链接与管理密钥不继承。旧实例与数据保留至新实例验收完成。

## 本机开发

`compose.yaml` 和 `.env.example` 仅用于本机开发，不打入运行镜像。首次安装：

```sh
python3 tools/init_service.py --new-install
docker compose up -d --build
```

本机示例采用独立 PostgreSQL 容器及数据卷，Web 仅发布到回环地址。开发配置显式设置 `PGSSLMODE=disable` 和 `ZJUICAL_ALLOW_INSECURE_DATABASE=true`；这个例外不用于平台部署。已有安装不得通过重新生成主密钥来迁移数据。

## SQLite → PostgreSQL 迁移

先在隔离环境用数据副本和原主密钥演练。迁移程序读取 SQLite 快照，不修改源文件，不根据学号重新创建订阅或密钥。所有业务表、加密密文、会话及频率限制保留；仅清除过期执行租约，防止已停止的旧进程锁住新队列。

1. 由部署方准备目标数据库、应用身份、CA 和客户端证书，注入上述配置。目标库必须无业务数据，目标服务暂不接受流量。
2. 使用完整备份和原主密钥验证预检查：

```sh
python -m server.migrate --sqlite /input/subscriptions.sqlite3
```

3. 在约定维护窗口停止旧 Web/worker 及目标工作负载的写入，取得最终一致快照，再执行：

```sh
python -m server.migrate --sqlite /input/subscriptions.sqlite3 --apply --writers-stopped
```

`--writers-stopped` 是操作者对单写者条件的确认，不会自动停止任何服务。工具校验源库完整性与主密钥，拒绝覆盖非空目标库，以一个 PostgreSQL 事务导入，逐表比较条数与内容摘要；不一致则回滚。数据库连接详情和私密数据不会写入迁移结果。

4. 保持原 PUBLIC_URL、主密钥及入口，启动新 Web/worker，经 Peer 检查健康、原链接、管理密钥、原课程与附加 ICS，再切换入口。保留旧数据库和备份至验收完成。

新 PostgreSQL 服务开始写入后，不能把旧 SQLite 当作最新数据直接恢复。回退需停止新写入，按部署仓库中经过演练的备份/恢复方案处理。源库、主密钥和数据库备份分别保管，不在聊天或流水线日志中打印。

## 可观测性

默认不启动遥测。配置 `OTEL_EXPORTER_OTLP_ENDPOINT` 或 `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` 后启用可选追踪。支持标准 `OTEL_SERVICE_NAME`、`OTEL_RESOURCE_ATTRIBUTES`、`OTEL_EXPORTER_OTLP_PROTOCOL`（`grpc` 或 `http/protobuf`）、对应的 TRACES 覆盖项及 OTLP 的 CA/客户端证书/私钥/headers 环境变量。`OTEL_SDK_DISABLED=true` 可禁用。

只输出 HTTP 方法、路由模板、状态码和固定的后台任务名，不启用自动 HTTP/SQL 插桩，不发送完整 URL、查询串、Cookie、密码、学号、学校响应或异常正文。Exporter 在 worker 进程中初始化，避免 Gunicorn fork 继承网络线程。当前实现是追踪，不主动导出 metrics 或业务日志。

## 验证

`.github/workflows/publish-container.yml` 使用 GitHub Actions 构建并测试镜像，再通过短期 `GITHUB_TOKEN` 发布到 `ghcr.io/<owner>/zjuical`。只发布提交标签，部署使用真实 `@sha256:` digest；同时生成 GitHub 来源证明与 `published-image.json`/`.env` 作业制品。部署配置、Axiops 管理凭据、学校会话和真实课表不进入该流水线。首次发布的 GHCR 包默认私有；若采用匿名拉取，包所有者需在包设置中公开已审阅的纯源码镜像。部署侧验证来源与证明后再采用 digest，不把 GitHub 作业冒充为 GitLab 制品。

```sh
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -q
node --test tests/session-import.test.mjs tests/capture.test.mjs
```

默认离线回归使用明确传入 Settings 的临时 SQLite 夹具，不能替代 PostgreSQL 集成验证。真实数据库测试要求专用、可重置的 `zjuical_qa` 数据库以及 `ZJUICAL_TEST_DATABASE_URL`、`ZJUICAL_TEST_ALLOW_RESET=yes`；TLS 数据库测试还需 `ZJUICAL_TEST_DATABASE_TLS_DIR` 指向一次性证书夹具。mTLS 测试会监听临时回环端口。不得指向真实业务数据库或使用生产证书。

## 自定义 ICS 来源

已有订阅的管理页新增“自定义日历”。可以上传 `.ics` 文件，或填写公网 HTTPS ICS 链接；事件合并到原来的 `/calendar/<token>.ics`，无需重新订阅。

- 文件上传后立即合并。更新同一文件时点“替换文件”，不要新建来源；相同文件或相同链接重复添加不会新增副本。
- 链接保存后由 worker 排队获取，之后按 `SYNC_INTERVAL` 定时更新；也可以单独刷新或替换链接。更换链接期间以及拉取失败时保留上次成功内容；暂时失败会退避重试。
- 删除来源只移除该来源的内容。教务同步和本机快照替换不会覆盖附加来源。各来源使用独立事件标识空间，保留重复规则、例外记录、全天事件及自带时区；同一来源的 UID 保持不变才能识别为同一事件。
- 每个订阅最多 10 个来源；单个 UTF-8 iCalendar 2.0 文件最多 512 KiB、2000 个日历组件，支持 VEVENT、VTODO、VJOURNAL 和 VTIMEZONE。事件需提供 UID；VEVENT 需有开始时间（重复事件的取消例外除外）。不根据标题或时间自动删除不同来源之间的相似事件。
- 名称、链接和 ICS 缓存使用现有主密钥加密存储。管理状态仅显示链接域名，不返回可能包含读取密钥的完整链接。修改接口沿用管理会话、Origin、CSRF 和频率限制。
- 拉取仅允许公网 HTTPS 443，检查每次 DNS 解析的全部地址，并固定连接到已校验地址，同时保持原域名的 TLS/SNI 验证。禁止内网、回环、链路本地、共享地址及 IPv6 过渡地址，不使用环境代理或学校会话。最多跟随 3 次跳转，限制下载与 gzip 解压大小，单次隔离任务最多 40 秒。

`calendar_sources` 与其他业务表存于 PostgreSQL，Web 和 worker 均须使用同一数据库与原主密钥。数据迁移按上方流程保留原订阅链接；既有来源替换也不改变链接。

接口均要求已有订阅的管理会话：

- `POST /api/sources`：`{kind:"upload", name, content}` 或 `{kind:"url", name, url}`；提供原来源 `id` 时替换该来源。
- `POST /api/sources/<id>/refresh`：排队刷新链接来源，每个来源每分钟最多一次。
- `POST /api/sources/<id>/delete`：移除来源。
- `GET /api/session`：返回来源状态；原订阅 GET/HEAD 仍只读取缓存，不触发外部请求，继续支持 ETag/304。
