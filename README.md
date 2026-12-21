# GitBook 知识库模板

适用于产品知识库的 GitBook 3.2.3 模板。新站保留八个栏目入口，包括产品百科、方案比较、定价与配额、选型问答、生态集成、解决方案、术语表和产品动态。文章在对应语言的 `SUMMARY.md` 中收录后才能发布。示例文章仅存放在 `tests/fixtures/zh-hans/`，不参与默认构建。

## 内容规则

- 各语言的 `SUMMARY.md` 决定普通文章的收录范围、导航标题、层级和顺序。语言首页 `README.md` 由 GitBook 自动载入，指向其小节的入口单独保留。未收录的文章即使标记 `visibility: public`，也不会生成网页或作为源码打包。
- 首页和栏目页按目录顺序展示直接子项。一级栏目入口（`README.md`、`index.md` 或带子项的 Markdown 页面）进入顶部导航。栏目要有实际入口页，构建不会从文件夹推断栏目。同一篇文章可以有多个入口。每个入口保留自己的标题、锚点和位置，页面以第一个公开入口确定当前栏目。卡片摘要优先使用 `description`，其次取正文首段。每页最多六项，分页仅在构建副本中生成。
- 目录和文章路径按文件清单精确匹配。大小写不符时按缺失文章处理，记录提示并跳过。写入端负责修正目录、正文和本体引用。新稿建议用简短的字母、数字和连字符命名。中文和空格支持 URL 编码。链接原文和解码一次后的路径若同时对应不同文件，构建会列出冲突并停止。文件名含 `#` 或括号等 GitBook 无法可靠处理的字符时，核对原网址与引用后再改名。
- 新增文章时，把链接插入目标栏目下。移动目录项可调整展示位置，保留原文件路径和网址。下线时移除该语言中指向文章的全部目录项，同时清理本体、正文和自定义导航中的相关引用。
- `LANGS.md` 决定语言按钮的名称，`seenical.json` 定义公开路径。切换语言时，优先打开同路径的译文，缺译文时按第一个公开入口在 `SUMMARY.md` 中的层级，从最近的父栏目逐级回退到目标语言首页。切换分页时从所属栏目开始查找。静态 HTML 和自动生成的分页不作为译文。
- GitHub 按钮优先取 `book.json` 中的 `pluginsConfig.edit-link.base`，也可以通过 `KB_GITHUB_URL` 指定。GitHub Actions 中默认使用当前仓库。分享支持系统分享或复制页面链接。

## 语言和品牌

各语言的 `book.json` 可以通过 `pluginsConfig.kb.labels` 覆盖界面文案。可用键为 `home`、`explore`、`articles`、`previous`、`next`、`language`、`share`、`copied`、`copy_link`、`appearance`、`system`、`light` 和 `dark`。根配置中的同名字段适用于所有语言，各语言的覆盖优先。未覆盖的字段使用对应语言内置文案，无内置文案的语言使用英文。GitBook 插件的修订时间标签可用 `pluginsConfig.tbfed-pagefooter.modify_label` 配置。

在 `book.json` 中设置 `title`、`pluginsConfig.logo` 和 `pluginsConfig.favicon`。Logo 和图标可放在根目录 `assets/`，各语言可以用同路径的资源覆盖。未配置 Logo 时，页首显示站点标题。通过 `styles.website` 指定自定义样式，可覆盖模板的颜色变量等样式。

## 本体与发布范围

`seenical.json` 中的 `kb_template_version: 1` 标识八目录模板，仓库布局版本和语言补丁版本保持原值。简体中文站点用 `zh-hans/` 作为源码目录，默认发布到网站根路径。例如，将文章保存为 `zh-hans/qa/plan.md`，在 `zh-hans/SUMMARY.md` 的「选型问答」下添加链接。

```markdown
* [首页](README.md)
* [选型问答](qa/README.md)
  * [套餐概述](qa/plan.md)
```

文章内容示例

```markdown
---
entity_id: plan-overview
type: Product
subject: 示例产品
relations: []
updated_at: "2026-12-16T08:00:00+08:00"
visibility: public
description: 介绍套餐和适用范围。
---

# 套餐概述
```

- 本地 Codex 维护文章、`_ontology/` 和自定义 `llms.txt`，发布前核对公开范围、修复引用并检查发布包。模板将公开文章的标题、摘要、语言、网址及可用的实体标识、主题和更新时间写入页面 JSON-LD。构建不会推断实体关系，也不会改写仓库内的本体文件。
- 已收录的历史文章无需补写 YAML。语言目录中的 Markdown 可用 `visibility: private`、`draft: true` 或 `status: draft` 排除。构建会在临时副本中移除这些文章，并从 `SUMMARY.md` 过滤对应目录项和缺失的本地文章链接。公开子项按原顺序上移，日志显示过滤数量，仓库原文件不变。语言首页和目录文件必须存在且公开，不能被忽略规则排除。
- 忽略栏目首页时，公开子文章仍可通过目录访问。自动分页遇到被忽略的文件名会另选名称。如果规则也排除了备用分页，按构建提示调整忽略规则后重新构建。
- `_ontology/` 只存可直接公开的数据。Codex 或其他创作端负责按语言核实名称、别名、摘要、关系和来源。公开文章与草稿可以共用 ID，提交前必须去掉仅来自草稿的事实和引用。直接提交 GitHub 同样适用。
- 索引和图谱使用有效 JSON，字段名不能重复。构建检查明确的非公开标记、指向已排除文章的仓库相对路径 `source` 和站内页面地址 `url`。本体引用按明确的排除路径检查，不猜测路径大小写或别名。构建不根据实体 ID 推断可见性，也不会改写本体。没有路径和标记的内容会原样上线。
- 升级自动收录旧模板前，对比原站和预览包的公开网址，按语言补入需要保留的文章。不要把所有 Markdown 批量加入目录。
- 纯数字和日期形式的摘要建议加引号。
- `_ontology/index.json` 统一使用包含 `entities` 数组的 JSON 对象。空索引写作 `{"entities":[]}`。没有本体的站点无需创建此文件。使用稳定的字符串 ID 并保留前导零。Codex 在发布前核对索引和图谱，按语言将 LOOP 所需的公开事实与原文 Blob SHA 一起写入索引。
- 构建过滤只影响网站产物。提交前检查文件和历史，避免提交私有原文、附件或凭据。自定义 `llms.txt`、本体文件和 MCP 清单会原样发布。
- 建议将写作 Skill 安装在站点仓库外。项目内的 `.codex/`、`.agents/skills/`、`.claude/skills/`、`skills/` 下的 Seenical 写作包和官方技能、各级 `skills-manifest.json`、`.env` 和 `.env.*` 默认不纳入 Git 或网站包。
- 模板会排除 Console 默认命名的写作、官方和全量 Skill ZIP 包（含 ` (1)` 等括号编号的副本），以及 `admin.token.*.txt` 和 `seenical-api.token.*.txt`。请将下载文件保存在仓库外。改名或自定义安装路径时需同步更新 `.gitignore` 和 `.bookignore`。已被 Git 跟踪的文件仍需单独检查。

## 机器入口

`book.json` 中的 `pluginsConfig.canonical-link.baseURL` 设置为站点公开地址，子路径部署时包含部署前缀（例如 `https://kb.example.org/docs`）。未设置时，本体站内链接检查与站点地图使用已启用插件的 `sitemap_hostname`。配置公开地址后，构建生成带 `lastmod` 的 `/sitemap.xml`。栏目页和分页会检查对应语言的目录、栏目原文及当页卡片引用的文章。时间取这些文件最近一次 Git 提交的时间，查不到提交时取最新的文件修改时间。

`/llms.txt` 按各语言目录顺序列出首页和一级条目，也可以在仓库根目录提供自己的 `llms.txt`，写入完整的文档导航和 MCP 调用说明。把实际的 MCP 清单和本体文件放在下列路径，构建会原样发布到站点根目录。

| 路径 | 内容 |
| --- | --- |
| `/.well-known/mcp.json` | MCP 服务发现清单 |
| `/_ontology/schema.yaml` | 实体类型、关系和约束 |
| `/_ontology/index.json` | 轻量目录索引 |
| `/_ontology/graph.jsonld` | 实体关系图谱 |

## 本地构建

使用 Node.js 10.24.1、GitBook CLI 2.3.2 和 Python 3.9 以上版本。

```sh
gitbook install
make build
make serve
```

构建结果位于 `.build/_book/`。预览地址为 `http://127.0.0.1:4000/`。`make package` 在构建前移除旧的 `book.tar.gz`，成功后才生成新包。需保留历史包时请提前另存到站点仓库外。

两篇不同文章的输出路径如果相同，或仅在大小写或 Unicode 规范化形式上有差别，构建会报错并列出两个源文件。已收录文章的 URL 保留原拼写。

如果本地文件系统会合并公开路径，`make package` 会在发布包中保留原始路径。本地目录预览需要能区分这些路径的文件系统。

GitHub Actions 在默认分支收到提交时构建网站、创建 Release 并通知 Seenical Connector 部署，无需逐仓配置。官方模板仓库只构建，面向默认分支的 PR 只生成预览包。独立复制的仓库也会发起部署请求，只有已绑定的站点才能完成托管部署。

## 回归测试

安装上述依赖后，在模板仓库根目录运行以下命令。第一条会在临时站点打包，检查八个栏目、语言链接、公开内容和本体文件。

```sh
GITBOOK="$(command -v gitbook)" python3 -m unittest discover -s tests
python3 -m unittest discover -s tests/language_build
```
