# 北信科数智学工 API 与 Skill 封装草案

来源为 [bistu-sdk 固定版本 API 文档](https://github.com/ProjektMing/bistu-sdk/blob/65536dfe14333bf0b31ea0d42e9848fb9394560d/docs/api.md#L253-L492)。已用校园账号验证登录及受保护的校区接口。

## 登录与响应

以 `https://szxg.bistu.edu.cn/oauth/callback` 为 `service` 登录学校 SSO。登录成功后用 SSO 返回的 TGC 请求 `/login`，取得数智学工回调 URL 中的 CAS `ticket`。按数智学工前端的 `/api/sec_js` 规则加密该票据，以表单提交 `POST /api/cas/callback`，取得 `data.access_token`，再随 `Authorization` 请求头调用 `/api/*`。

实测票据兑换及受保护的校区查询均返回 `code=0`。登录后分页查服务目录，未找到名称含「第二课堂」或「二课」的条目。前端注册的学生工作台为 `/bc-platform/student/workbench`，首页卡片的实际跳转仍待核实。

业务响应通常含 `code`、`message`、`data`、`error`，`code=0` 表示成功。分页接口的 `data` 含 `list` 和 `count`。登录跳转、HTTP 错误、业务错误和成功的空结果应分别呈现，避免把登录页当作“查无记录”。

## 接口清单

以下接口均使用 GET，路径相对于 `https://szxg.bistu.edu.cn`。

| 能力 | 路径 | 参数与输出 |
| --- | --- | --- |
| 校区字典 | `/api/code/codeCommon` | `codeType=xq`，返回校区名称和编码 |
| 学工日历 | `/api/schedule/schedule/calendar` | `startDate`、`endDate`（`YYYY-MM-DD`），可传 `scheduleType=ALL`。返回标题和起止时间等 |
| 个人成绩 | `/api/magic-api/xs-datacenter/gekcjlist` | 返回当前用户成绩，可按 `xn`、`xq` 在本地筛选 |
| 未读摘要 | `/api/common/message/unread/summary` | `sfyd=0`，返回摘要列表 |
| 待办统计 | `/api/common/message/todo/statistics` | 待处理数、临期数、总数和按时完成率 |
| 消息列表 | `/api/common/message/page` | `page`、`limit`，可传 `sfyd=0` 或 `msgType` |
| 资讯 | `/api/informationCenter/front/page` | `page`、`limit`，文档示例 `contentType=新闻资讯` |
| 社区活动 | `/api/studentCommunity/activity/statistics` | `page`、`limit`，返回活动名、地点、报名时间、活动时间和状态 |
| 驻楼辅导员 | `/api/studentCommunity/residentCounselor/page` | `page`、`limit`，含楼栋、楼层和人员信息 |
| 功能型党支部 | `/api/studentCommunity/functionalPartyBranch/page` | `page`、`limit`，含支部、校区、楼栋和负责人信息 |
| 社区动态 | `/api/studentCommunity/content/page` | 文档示例传 `page`、`limit`、`status=PUBLISHED`、`sort=createTime`、`order=desc` |
| 功能房间余量 | `/api/functionRoom/reservation/stats/category` | `campus` 用校区名称，返回房间名和可预约、已预约数量 |
| 服务目录 | `/api/service-center/front/page` | `page`、`limit`，返回服务名称、入口和类别等 |
| 服务跳转 | `/api/service-center/front/sso-link` | `url` 用编码后的站内路径，返回带一次性票据的跳转地址 |

## 封装建议

独立命名为 `bistu-szxg-skill`。`SKILL.md` 放触发语、入参和输出约定。`scripts/szxg.py` 放一个共享登录会话及少量查询子命令，标准输出返回 JSON。凭据沿用现有教务 Skill 的 `BISTU_USERNAME` 和 `BISTU_PASSWORD` 约定。

| 首版命令 | 用户说法 | 返回重点 |
| --- | --- | --- |
| `inbox` | “学工有什么未读消息或快到期的待办？” | 未读摘要及待办统计。具体事项从消息列表取，按接口实际返回展示 |
| `calendar START END` | “查一下这周的学工日历” | 按北京时间确定查询范围，列出标题和起止时间 |
| `activities --page 1` | “最近有啥社区活动？” | 活动、地点、报名截止和状态 |
| `rooms CAMPUS` | “沙河社区功能房间还有余量吗？” | 房间名和可预约数量 |
| `services --page 1` | “数智学工里的综测入口在哪？” | 服务名称与目录入口。综测成绩查询需要补充业务接口证据 |

优先联调 `inbox`，一轮同时验证 SSO 回调、学工 Cookie、列表和统计响应，再接其他命令。课表、成绩和教务已有重合，用户明确说“数智学工”时走本 Skill。服务 SSO 跳转留待有实际消费票据的场景再封装，票据仅用于当前会话。文档覆盖功能房间余量和活动列表，预约提交与活动报名需要额外接口依据。

## 移动学工第二课堂 `/dmkj` 实测

使用上文取得的数智学工访问令牌调用 `/api/service-center/front/sso-link`。把移动学工页面路径作为 `url` 参数嵌入 `https://ydxg.bistu.edu.cn/portalOpen.jsp`，同时提供 `tabName`。服务返回的 JSP 地址带有 `ticket` 和 `roleName`。在同一个移动学工会话中先 GET 这个地址建立 `JSESSIONID`，再按该页的请求方式，将 `ticket`、`roleName` 作为表单字段 POST 到 `/fromPortal/open.htm`。返回 `success=true` 后，用同一个会话 GET `/yiban/api/getUserInfo.htm` 验证个人角色。移动学工请求使用自身 Cookie。

以下查询均为表单 POST，路径相对于 `https://ydxg.bistu.edu.cn`。分页查询传 `pageIndex=0` 和 `pageSize`，返回 `total` 及 `data`。成绩汇总中的 `xh` 使用当前登录学生本人的学号。

| 前端路由（`#/dmkj/` 下） | API | 附加表单字段 |
| --- | --- | --- |
| `baomingViews?type=hdbm` | `/syt/stDmkjHdcylb/queryPage.htm` | `sfkbm=是`、`approveStatus=通过`、`type=hdbm` |
| `WodehuodongViews?type=hdlb` | `/syt/stDmkjHdcylb/signupList.htm` | `type=hdlb`，个人角色 |
| `lishihuodongcanyu?type=cyjl` | `/syt/stDmkjHdcylb/queryPage.htm` | `sfkbm=否`、`type=cyjl` |
| `listRecored?type=cjgl` | `/syt/stDmkjXfrd/groupList.htm` | `xh`，汇总值见 `XFSL` |
| `xfrd?type=xfrd` | `/syt/stDmkjXfrd/myApplyList.htm` | `type=xfrd` |
| `hdtjlist` | `/syt/stDmkjHdHxfjl/queryXfSummaryByCategory.htm` | 无分页，返回含 `category`、`xfTotal`、`fz` 的数组 |

六项均以学生个人角色获得预期 JSON。报名页默认查询可能含不同活动状态，若要查正在报名的活动，前端支持按 `status` 筛选。历史参与接口本次默认条件返回空列表。

### 按学年、板块统计

成绩记录接口 `/syt/stDmkjXfrd/groupList.htm` 支持 `xh` 与 `xnxq`（例如 `2025-2026-1`）。实测加入学期条件后，`data` 按板块返回 `XMMC` 和 `XFSL`。从前端学期字典 `code/codexnxq/list.htm` 获取目标学年的学期编码，逐学期分页读取，按 `XMMC` 用十进制定点数累加 `XFSL`。某板块在该学期成功返回的结果中缺席时计零，查询失败单独报错。只请求当前账号对应学号。

已核对三个有记录的学期。按学期合并后，五个板块分别与分类累计接口一致，总额也与成绩记录接口的个人总额一致。学分认定列表只覆盖一部分积分来源，直接累加会少计。分类累计接口在传入 `xnxq` 时仍返回累计值，可用于核对全量结果。

### 学分认定申请

移动学工的 `/dmkj/xfrdApply` 页面使用以下表单 POST 接口。前置查询已登录实测。

| 用途 | 路径 | 参数 |
| --- | --- | --- |
| 项目板块 | `/syt/stDmkjHdcylb/activityCategory.htm` | 无，取板块 `id` 和 `name` |
| 类别 | `/syt/stDektHdfl/queryVo.htm` | `parentId` 为板块 ID |
| 活动级别 | `/syt/stDmkjCode/queryList.htm` | `type=hdjb` |
| 积分标准 | `/syt/stDmkjHdflXflx/queryList.htm` | `hdfl=类别名称-板块名称`，`hdjb` 用级别名称，返回标准 `xfmc` 和参考范围 `sl` |
| 获奖情况 | `/syt/stDmkjXfrd/getHjqk.htm` | 无 |
| 学期 | `/code/codexnxq/list.htm` | 无 |
| 默认学期 | `/syt/stDmkjHd/getParamValue.htm` | `param=第二课堂活动学期`，本次响应为纯文本 `2026-2027-1` |
| 组织单位 | `/syt/sgxt/common/querydwb.htm` | 无 |

前端正式提交调用 `POST /syt/stDmkjXfrd/creditApply.htm`，用 `success` 判断业务结果。表单包含 `xmmc`、`xmlb`、`xmlbId`、`hdjb`、`hdmc`（积分标准名称）、`ckfz`（参考范围）、`name`（活动名称）、`hjqk`、`xfsl`、`xq`、`hdsj`、`zzdw`、`remark` 等。新附件由前端序列化到 `fileString`。正式提交及附件尚未经真实申请联调。提交成功可用 `/syt/stDmkjXfrd/myApplyList.htm` 回查本人申请记录。

### 与团发〔2024〕10 号对照

- 文件第 2、6 页规定毕业累计至少 80 积分，并满足四个必修板块的最低值 20、10、5、10。系统分类汇总的 `fz` 与四项最低值一致，技能培训认证显示 0。系统申请目录另继承劳动活动入口，对应文件第 7 页的劳动学时记录。
- 抽核条目方面，系统校级档的思想类讲座 2–5 分、志愿公益讲座 1–3 分、创新创业讲座 1–3 分，以及志愿北京注册 2 分、预就业实习 5 分、无偿献血 5 分、通过等级考试 5 分，均与文件第 1、14、15、17、18、22、29 项的对应分值一致。
- 文件第 1、15、22 项讲座共用每学年 15 分上限。系统积分标准接口返回单项分值范围，尚未验证服务器是否执行年度限额、材料及竞赛规则。申报和年度规则核算需要同时参考文件和已入账明细。
- 实测申请目录有 6 个一级项及 20 个下属类别，与文件的 30 条积分类型没有逐项对应。图书借阅、校园青春跑出现在文件但未出现在本次申请下拉目录，图书借阅出现在已入账记录。思想类讲座的校级标准还返回了名为“测试”的 0 分选项。

### 系统综测成绩与二课表现分

移动学工的 `#/zhcp_scoreList?mark=score_zhcp` 对应 `POST /syt/zhcp/xscj/querylist.htm`。前端发送 `mark=score_zhcp`、`zhcpcjlx=zhcpcj`、从 0 开始的 `pageIndex` 和 `pageSize`，使用个人登录会话。已用学生账号实测，命令 `evaluation` 返回学年、综测成绩、等级和排名等字段。

用户提供的《2025 学生手册》截图（印刷页 106，表三）与[学校发布的综测办法附件](https://student.bistu.edu.cn/gzzd/zzyr_8052/22416cc122a84d00af0330eb64c500bb.html)的换算表一致。全日制本科大一至大四的指导积分依次为 25、20、20、15，指导积分以内的倍率依次为 3、4、4、5，超出部分统一乘 2。表一的学年最低积分分别为德育 4、体美 2、劳育 2。三项均达标时表现分上限为 100；德育、体美、劳育分别未达标时对应上限 60、76、84。

计算正式表现分前要确定适用学年、入学年级和讲座子类。综测附件使用第 1、10、18 类并写明各类每学年上限分别为 15 分；团发〔2024〕10 号对第 1、15、22 项写的是每学年合计 15 分。两份文件的条款分别记录，不能用板块汇总推断讲座限额已生效。尚未与系统正式综测结果联调。
