# 本 fork 说明

`jhyan-ux/open-notebook` 是 [lfnovo/open-notebook](https://github.com/lfnovo/open-notebook) 的 fork。NAS 使用 Docker target `runtime` 的镜像，SurrealDB 单独一个容器。

自有改动尽量放在新增文件里。不要改 `frontend/src/lib/locales/`。上游已有的界面继续用已有翻译键。本 fork 新增的界面文案放在 `frontend/src/lib/fork-strings.ts`（简体中文和英文；其他语言用英文）。

## 改了哪些文件

- `frontend/src/app/(dashboard)/transformations/components/TransformationEditorDialog.tsx`：矮窗口里转换编辑弹窗的取消/保存按钮不再被裁掉。字段和 prompt 在弹窗里一起滚动，底栏固定。
- `.github/workflows/build-fork.yml`（新增）：构建并推送本 fork 的 `runtime` 镜像。
- `.github/workflows/build-and-release.yml`、`.github/workflows/build-dev.yml`：每个 job 加上 `github.repository == 'lfnovo/open-notebook'`。文件保留，fork 上不会推 Docker Hub 或上游 GHCR。
- `CHANGELOG.md`：记录上面的弹窗修复，以及语音页（含批量删除）、同步页、知识图谱页、读取已存向量的接口，和笔记向量不再包含文首 YAML。
- `FORK.md`（新增）：本说明。
- `api/main.py`：注册语音代理路由（一行 `include_router`），再注册同步代理路由（一行 `include_router`），再注册图谱代理路由（一行 `include_router`），再注册读取已存向量的路由（一行 `include_router`）。
- `frontend/src/components/layout/AppSidebar.tsx`：侧边栏「收集」里增加「语音」（Mic 图标）；「处理」里增加「同步」（RefreshCw 图标）和「知识图谱」（Network 图标）。
- `frontend/package.json`、`frontend/package-lock.json`：显式声明已在 lock 里的 `d3-force@3.0.1`、`d3-zoom@3.0.1`、`d3-selection@3.0.1` 及对应 `@types`。
- `api/routers/brain_voice.py`（新增）：把 `/api/brain/voice/*` 白名单转发到 voice-receiver 的 `/internal/*`。`POST /api/brain/voice/items/delete` 先检查 `ids` 是 1 到 200 个字符串，再转发到 `/internal/items/delete`。
- `frontend/src/app/(dashboard)/voice/page.tsx`（新增）、`frontend/src/components/voice/*`（新增）：语音页。
- `frontend/src/lib/fork-strings.ts`（新增）：语音页、同步页、知识图谱和侧边栏文案。
- `frontend/src/lib/api/brain-voice.ts`、`frontend/src/lib/hooks/use-brain-voice.ts`、`frontend/src/lib/types/brain-voice.ts`（新增）：请求和类型。
- `tests/fake_voice_receiver.py`、`tests/test_brain_voice_proxy.py`（新增）：只在测试里用的假 voice-receiver，不进运行时。
- `api/routers/brain_sync.py`（新增）：转发 `GET /api/brain/sync/state` → `/sync/state`、`POST /api/brain/sync/run` → `/sync/run`，以及 `POST /api/brain/sync/publish` → `/sync/publish`（正文只留 `{"note_id": "..."}`）。`GET /api/brain/sync/notebooks` 只返回本页用的两个笔记本名，不请求 brain-sync。
- `frontend/src/app/(dashboard)/sync/page.tsx`（新增）、`frontend/src/components/sync/*`（新增）：同步页。
- `frontend/src/lib/notebook-sync.ts`、`frontend/src/lib/hooks/use-notebook-sync.ts`、`frontend/src/components/sync/NoteSyncBadge.tsx`、`frontend/src/components/sync/NotebookSyncSummary.tsx`（新增）：被跟踪的笔记本里，笔记卡片上的同步状态。`NotesColumn.tsx`、`NotebookHeader.tsx` 和 `notebooks/[id]/page.tsx` 只负责把笔记本名字传进去、把徽章和一行可点的汇总放出来。`page.tsx` 用 `NotebookSyncFilterProvider` 记住当前选中的状态，换笔记本时清空。
- `frontend/src/lib/api/brain-sync.ts`、`frontend/src/lib/hooks/use-brain-sync.ts`、`frontend/src/lib/types/brain-sync.ts`（新增）：请求和类型。
- `tests/fake_brain_sync.py`、`tests/test_brain_sync_proxy.py`（新增）：只在测试里用的假 brain-sync，不进运行时。
- `api/routers/brain_graph.py`（新增）：只转发 `GET /api/brain/graph` → `/graph`（查询参数仅 `min_score`、`kinds`、`notebook`）和 `POST /api/brain/graph/edges/{a}/{b}/status` → `/edges/{a}/{b}/status`。节点 id 只能是 `note:` 或 `source:` 加一段字母数字。`status` 只能是 `suggested`、`accepted`、`rejected`。
- `frontend/src/app/(dashboard)/graph/page.tsx`（新增）、`frontend/src/components/graph/*`（新增）：知识图谱页。
- `frontend/src/lib/api/brain-graph.ts`、`frontend/src/lib/hooks/use-brain-graph.ts`、`frontend/src/lib/types/brain-graph.ts`、`frontend/src/lib/graph/*`（新增）：请求、筛选和画布。
- `tests/fake_brain_graph.py`、`tests/test_brain_graph_proxy.py`（新增）：只在测试里用的假图谱接口，不进运行时。
- `api/routers/brain_embeddings.py`（新增）：`GET /api/brain/embeddings` 按块返回已存向量，`GET /api/brain/chunks/{chunk_id}` 按需取一块原文。不是代理，不用 `BRAIN_TOKEN`。说明见下面「读取已存向量」。笔记的 `char_start` / `char_end` 指向去掉文首 YAML 之后的正文，块接口只返回这段正文。
- `tests/test_brain_embeddings.py`（新增）：密码、向量、缺失、笔记本名称、正文不泄露，以及笔记偏移落在正文上。
- `open_notebook/utils/front_matter.py`（新增）：识别文首 YAML front matter。没有结束行就当普通正文。
- `commands/embedding_commands.py`：`embed_note` 只嵌入正文，不改库里的笔记。正文为空就把 `note.embedding` 写成空。`embed_source` 仅在 `full_text` 以同一块开头时去掉它，不改 `full_text`。
- `tests/test_front_matter.py`、`tests/test_embed_front_matter.py`（新增）：剥离、嵌入收到的是正文、来源、以及只重算笔记的重建。
- `open_notebook/articles.py`、`prompts/article/system.jinja`、`api/routers/articles.py`、`commands/article_commands.py`（新增）：从来源和来源聊天写网站文章，放进后台任务，存成这条来源的洞察。系统提示是上海当天日期（只作上下文），加上默认 transformation 说明和 Article Draft 的 prompt。模型写出的原文直接保存，代码不补 front matter，也不校验 tag，也不改 `date:`。`api/main.py` 多注册一行这个路由。`commands/__init__.py` 注册 `generate_article`，worker 才会执行。
- `frontend/src/app/(dashboard)/sources/[id]/page.tsx`、`frontend/src/components/sources/ChatPanel.tsx`、`frontend/src/lib/hooks/use-article-generation.ts`、`frontend/src/lib/article-job.ts`：来源聊天里有「生成文章」按钮，旁边可选思考档位（低 / 中 / 高 / 极高，默认中，记在 localStorage）。点击后按钮变为「生成中…」并显示已用时间，每隔几秒查询任务状态。等满 15 分钟或换一条来源时按钮会松开；离开页面不会取消任务。文案在 `fork-strings.ts`，不改 `locales/`。
- `open_notebook/domain/notebook.py`：洞察存成笔记时，如果正文开头的 YAML 里有 `title`，笔记标题用它。正文原样保留，包括 front matter。

## 同步上游

1. 没有 upstream 时先加：`git remote add upstream https://github.com/lfnovo/open-notebook.git`
2. `git fetch upstream --tags`
3. 从本仓库 `main` 开同步分支，例如 `sync/v1.17.0`
4. 合并要跟上的上游 tag：`git merge v1.17.0`
5. 冲突时留下本 fork 的 `build-fork.yml`、`FORK.md`，两个上游发布工作流上的仓库判断，`api/main.py` 里的 `brain_voice`、`brain_sync`、`brain_graph`、`brain_embeddings` 和 `articles` 注册，`frontend/package.json` 里的 d3 声明，`AppSidebar.tsx` 里的「语音」「同步」和「知识图谱」入口，来源聊天的「生成文章」按钮，笔记本页 `NotesColumn.tsx` 上的同步徽章、`NotebookHeader.tsx` 里的一行汇总、`notebooks/[id]/page.tsx` 传入的笔记本名，以及 `open_notebook/utils/front_matter.py`、`commands/embedding_commands.py` 里去掉文首 YAML 的改动、`api/routers/brain_embeddings.py` 里笔记偏移指向正文的改动、`open_notebook/articles.py` 和 `commands/article_commands.py`
6. 跑测试。仓库根目录：`uv run ruff check .`、`uv run ruff format --check .`、`uv run python -m mypy .`、`uv run pytest tests/`。`frontend/` 里：`npm run lint`、`npm run test`、`npm run build`
7. 向本仓库 `main` 开 PR。不要直接推 `main`

合并前看 `open_notebook/database/migrations` 和 `open_notebook/database/async_migrate.py`。NAS 上的库如果还是旧 schema，带新迁移的镜像会在 API 启动时自动执行迁移。

## 镜像和标签

- 镜像：`ghcr.io/jhyan-ux/open-notebook`
- Dockerfile target：`runtime`（与上游 `v1-latest` 的 regular 镜像相同，镜像里没有 SurrealDB）
- 平台：只要 `linux/amd64`
- 触发：推送到 `main`、推送匹配 `v*-yan.*` 的 tag，或手动 `workflow_dispatch`
- 标签：每次推送都打 `sha-<7 位 SHA>`。触发 ref 是 tag 时，再打一个与 git tag 同名的标签，例如 `v1.16.0-yan.1`
- 认证只用 `GITHUB_TOKEN`。权限是 `contents: read`（checkout）、`packages: write`（推 GHCR）、`actions: write`（`type=gha` 缓存）。工作流里不写密钥

NAS 在打好 tag 之后可以这样拉：

```bash
docker pull ghcr.io/jhyan-ux/open-notebook:v1.16.0-yan.1
```

## 环境变量

语音页用。都加在 `open_notebook` 容器上，不写进镜像，不进 git。

| 变量 | 说明 |
|---|---|
| `BRAIN_VOICE_URL` | voice-receiver 内网管理地址，例如 `http://voice-receiver:8788`。没设置时 `/api/brain/voice/*` 返回 503 |
| `VOICE_ADMIN_TOKEN` | 转发给 voice-receiver 的 `Authorization: Bearer`。与 voice-receiver 容器里的同名变量用同一个值。不会返回给浏览器，也不会写进日志 |

两个都没配齐时，语音页显示「还没配置」，而不是登录失败。连不上 8788 时显示「服务连不上」，同样不是 401。

语音页可以勾选当前已加载的这一页录音并删除。删除请求转到 voice-receiver 的 `POST /internal/items/delete`：去掉这条录音的记录，以及 NAS 上的音频和转写文件，不删除已经在笔记本里的来源。正在转写的条目会跳过，不能勾选。一次最多 200 个 id。

Next.js 现有的 `/api/:path*` rewrite 已经覆盖 `/api/brain/voice/*` 和 `/api/brain/sync/*`，没有再加一条规则。

请求 voice-receiver 时不走容器里的 `HTTP_PROXY` / `HTTPS_PROXY` / `ALL_PROXY`（httpx `trust_env=False`）。`OPEN_NOTEBOOK_PASSWORD` 仍由上游的密码中间件校验，语音路由不在豁免名单里。

同步页用。同样加在 `open_notebook` 容器上，不写进镜像，不进 git。

| 变量 | 说明 |
|---|---|
| `BRAIN_GRAPH_URL` | brain-sync 内网管理地址，例如 `http://brain-sync:8790`。没设置时 `/api/brain/sync/state`、`/run`、`/publish` 返回 503。`/notebooks` 仍返回笔记本名 |
| `BRAIN_TOKEN` | 转发给 brain-sync 的 `Authorization: Bearer`。与 brain-sync 容器里的同名变量用同一个值。不会返回给浏览器，也不会写进日志 |
| `SYNC_ARTICLE_NOTEBOOK` | 同步页上文章笔记本的名字，默认 `网站文章`。只改页面说明，不传给 brain-sync |
| `SYNC_VIEWPOINT_NOTEBOOK` | 同步页上观点笔记本的名字，默认 `cf-export-viewpoints`。只改页面说明，不传给 brain-sync |

两个都没配齐时，同步页显示「同步服务还没配置」，而不是登录失败。连不上 8790，或读取状态在 5 秒内没有响应时，显示「同步服务连不上」，同样不是 401。手动同步会等上游写完再返回，读取超时是 120 秒；连接失败仍是同一个 503。brain-sync 返回 401 时也改成 503，避免浏览器把笔记本登出。已经有一轮在跑时，下游的 409 原样返回，页面提示稍后刷新。无论同步请求成功还是失败，页面都会重新拉取状态。浏览器自己等超时时，提示同步可能仍在进行。

请求 brain-sync 时同样不走 `HTTP_PROXY` / `HTTPS_PROXY` / `ALL_PROXY`，也不跟随重定向。同步路由不在密码豁免名单里。转发 `/sync/state`、`/sync/run` 和 `/sync/publish`。`/sync/import` 和其他路径不会经这个代理出去。

`/sync/state` 里每条笔记可以带 `kind`：`article` 或 `viewpoint`。没有 `kind`，或者值不是 `viewpoint`，页面都当成文章。brain-sync 还没加这个字段时，列表和以前一样，全部显示为文章。观点和文章用同一套状态：已同步、待同步、格式错误、未公开。未公开就是 `hidden`，表示 `publish` 不是 true。每条笔记有「同步这篇」，请求 `POST /sync/publish`，正文是 `{"note_id":"..."}`。成功会提示已同步；失败会带上 brain-sync 返回的原因（观点笔记 `publish` 不是 true 时就是这种失败）。无论成功还是失败，页面都会重新拉取状态。发布和「立即同步」一样，最多等 120 秒。`note_id` 必须是 `note:` 加一段字母数字，否则这里直接 400，不会发给 brain-sync。

打开这两个笔记本时，笔记卡片在类型徽章旁边用同步页同一枚徽章显示状态：已同步、待同步、格式错误、未公开。冲突仍用同步页的颜色，写成「冲突」。格式错误若带了 `reason`，悬停徽章可以看到；没有 `reason` 时只有徽章。其它状态的原因仍只在同步页上。标题下有一行计数，只统计这个笔记本里、同步状态也列出来的笔记，次数是 0 的不写，例如「已同步 6 · 待同步 1 · 未公开 10」。每一项是按钮，点一次只留下该状态的笔记，该项高亮；再点一次，或点另一项，就换过去或回到全部。一次只选一个状态。没有同步状态的笔记在筛选时不显示，不筛选时照常显示。这个选择只记在当次打开的笔记本里，换一个笔记本就清掉。同步状态里没有的笔记不显示徽章，也不计入这一行。名字去掉首尾空格后与 `/api/brain/sync/notebooks` 返回的文章名或观点名精确比较（区分大小写）。对不上的笔记本不显示徽章，也不请求 `/api/brain/sync/state`；仍会请求一次 `/notebooks`，这个接口不访问 brain-sync。默认名字在真实名字返回之前不会拿去发状态请求。brain-sync 没配置、连不上或读取失败时，笔记本页面保持原样：没有徽章，没有错误提示。状态和同步页共用同一份缓存。

知识图谱用同一组 `BRAIN_GRAPH_URL` 和 `BRAIN_TOKEN`，不另设地址，也不把 token 交给浏览器。`GET /api/brain/graph` 对应 brain-sync 的 `GET /graph`，`POST /api/brain/graph/edges/{a}/{b}/status` 对应 `POST /edges/{a}/{b}/status`。其它路径不会被转发。连不上、超时（5 秒）或下游重定向时返回 `502 {"detail":"brain-sync unavailable"}`，页面显示「图谱服务连不上」，不是登录失败。没配齐环境变量时返回 503，页面显示还没配置。确认和忽略只写关联状态，不改笔记。

## 读取已存向量

`GET /api/brain/embeddings` 给 brain-sync 按块读库里已经算好的向量，不再重算，也不把一个来源的块平均成一条。这不是代理：API 直接查 SurrealDB。没有新的环境变量，也不使用 `BRAIN_TOKEN`。鉴权仍是笔记本密码，`Authorization: Bearer $OPEN_NOTEBOOK_PASSWORD`，和其它 `/api` 路由一样。没设密码时不校验。`GET /api/brain/chunks/{chunk_id}` 用同一套密码，按块取原文。

查询参数 `notebooks` 可选，逗号分隔的笔记本**名称**。不传，或只有空白，表示全部笔记本。名称去掉首尾空格后与库里的名称精确比较，区分大小写。对不上任何笔记本的名称放进 `missing_notebooks`，请求仍然成功。重复的名称只保留一次。空笔记本不算缺失。`missing_notebooks` 针对整次请求，不随分页变化。

一篇笔记或来源同时属于多个被选中的笔记本时，**每个笔记本一条**。`id`、哈希和 `chunks` 相同，`notebook_id` 和 `notebook_name` 不同。排序是笔记本名称、`kind`（`note` 在 `source` 前）、标题、`id`。

`limit` 是这一页返回多少条（默认 50，最大 200）。同一篇出现在两个笔记本里算两条。`offset` 是从 0 开始的下标。`cursor` 用上一页的 `next_cursor`。`cursor` 和 `offset` 不要同时传。最后一页的 `next_cursor` 是 `null`。`since` 只保留 `updated` 不早于该 ISO-8601 时间的文档（没写时区就按 UTC）。没有 `updated` 的文档在传了 `since` 时会被丢掉。`dim` 是这一页向量的长度；这一页没有向量时是 `0`。

```json
{
  "model": "nomic-embed-text",
  "dim": 1024,
  "items": [
    {
      "id": "source:abc",
      "kind": "source",
      "title": "论文",
      "notebook_id": "notebook:research",
      "notebook_name": "Research",
      "updated": "2026-12-08T04:00:00+00:00",
      "content_hash": "正文的 sha256 十六进制",
      "chunks": [
        {
          "chunk_id": "source_embedding:c1",
          "order": 0,
          "char_start": 0,
          "char_end": 1200,
          "vector": [0.01, -0.02]
        }
      ]
    }
  ],
  "missing_notebooks": [],
  "next_cursor": null
}
```

上面的 `vector` 被截短了。实际长度就是 `dim`。

- 笔记有 `note.embedding` 时只有一块。`chunk_id` 就是笔记 id（`note:abc`），`order` 为 0。`char_start` 是去掉文首 YAML front matter 之后，正文在笔记 `content` 里的起点（没有这块时是 0）。`char_end` 是这段正文的结尾。`content[char_start:char_end]` 就是正文。没有向量时 `chunks` 为 `[]`。`content_hash` 仍是整篇 `content`（含 front matter）的 SHA-256。
- 来源块的 `chunk_id` 是 `source_embedding` 记录 id，`order` 是库里的 `order`，`vector` 是存进去的那条，不做平均。没有块向量时 `chunks` 为 `[]`。
- `source_embedding` 不存字符偏移。`char_start` / `char_end` 是把块原文按顺序在来源 `full_text` 里精确查找得到的（从前一块结尾接着找）。找不到时两个都是 `null`。
- `content_hash` 是笔记整篇 `content` 的 SHA-256（含文首 YAML；UTF-8，十六进制）。来源在 `full_text` 去掉空白后仍非空时哈希全文，否则哈希标题。这个列表接口不返回笔记正文、来源正文或分块文本。
- 只包含用 `artifact` 连到笔记本的笔记，和用 `reference` 连到笔记本的来源。

`GET /api/brain/chunks/{chunk_id}` 返回 `{chunk_id, parent_id, order, char_start, char_end, text}`。笔记的 `parent_id` 是笔记 id，`text` 只是正文，不含文首 YAML。来源块的 `parent_id` 是来源 id，`text` 是库里的那一块。找不到是 404。偏移和列表接口一致。

## 重新计算已有笔记的向量

笔记保存时会异步跑 `embed_note`。向量现在只含正文。文首如果是 YAML front matter（去掉 BOM 和开头空白后，第一行是 `---`，后面另有一行 `---` 或 `...`），`publish`、`date`、`summary` 这些字段不进入向量。笔记原文不改。去掉之后正文是空的，就把 `note.embedding` 写成空，不用 front matter 去算。没有结束行时整篇照旧嵌入。

仓库里没有单独的「把笔记存成来源」路径。来源的 `full_text` 若以同一块开头，`embed_source` 分块前同样去掉，库里的 `full_text` 不改。普通上传不以 `---` 开头，分出来的块和以前一样。

已经在库里的笔记还是旧向量（正文和 front matter 算在一起）。升级后要重算一次。用现成的 `POST /api/embeddings/rebuild`，只包含笔记。这个接口本来就走笔记本密码，没有新口令。镜像里 API 听 `5055`，worker 和 API 在同一个容器里（supervisord）。worker 没在跑的话，任务会一直停在队列里。

先找到映射了 `5055` 的容器（compose 服务名是 `open_notebook`，实际名字以 `docker ps` 为准）：

```bash
docker ps --format '{{.Names}}\t{{.Ports}}' | grep 5055
```

在那个容器里提交。把 `CONTAINER` 换成上面的名字。没设 `OPEN_NOTEBOOK_PASSWORD` 时，去掉 `-H "Authorization: ..."` 那一行。

```bash
CONTAINER=open_notebook
docker exec \
  -e PAYLOAD='{"mode":"all","include_sources":false,"include_notes":true,"include_insights":false}' \
  "$CONTAINER" \
  sh -c 'curl -sS -X POST http://127.0.0.1:5055/api/embeddings/rebuild -H "Authorization: Bearer ${OPEN_NOTEBOOK_PASSWORD}" -H "Content-Type: application/json" -d "$PAYLOAD"'
```

返回里的 `command_id` 只表示每条笔记的 `embed_note` 已经放进队列。下面这条看的是提交进度，不是向量已经算完。状态变成 completed 之后，还要等同一个容器里的 worker 跑完这些任务。worker 日志里有 `Successfully embedded note`。只剩 front matter 的笔记会清掉向量，不会报失败。

```bash
docker exec "$CONTAINER" \
  sh -c 'curl -sS http://127.0.0.1:5055/api/embeddings/rebuild/COMMAND_ID/status -H "Authorization: Bearer ${OPEN_NOTEBOOK_PASSWORD}"'
```

这次不要打开 `include_sources`，除非你也想重算全部来源。带 front matter 的来源要等下一次 `embed_source`（或一次包含来源的重建）才会去掉文首。

块向量只为当前这一页的文档加载。更细的英文说明在 [api-reference.md](docs/7-DEVELOPMENT/api-reference.md#stored-embeddings)。

## 从来源聊天生成文章

来源页右侧聊天下面有「生成文章」。它读取这条来源的全文和当前聊天，按一个「转换」的 prompt 写网站文章，存成这条来源的洞察（和跑一次转换一样出现在洞察列表里）。聊天本身没有工具调用：来源聊天图只调一次模型，经 Esperanto 接到的模型也不都支持 `bind_tools`，所以这里是按钮加 `POST /api/sources/{source_id}/article`，聊天照常可用。在输入框里打的字会当作这一次的额外要求，不会发成一条聊天消息；框是空的就只用来源和已有对话。

写完后在左侧洞察里打开它，用已有的「保存为笔记」，选一个笔记本。笔记正文是整篇文章，含文首 YAML。笔记标题是 YAML 里的 `title`。同步服务从笔记正文解析 front matter。

文章格式由 Article Draft 的 prompt 决定，代码不改模型输出。系统提示另有一行当天日期，只作上下文：`今天日期（Asia/Shanghai）：YYYY-MM-DD 星期X`。时区是上海。模型要写 `date:` 就用这一行，程序不会替它填。

写作要求来自已有的转换。默认找名字是 `Article Draft` 的那一条（生产环境 id 是 `transformation:f0nxapvr4lfmx3sjkkt4`，标题是「文章草稿」）。要换一条，在 `open_notebook` 容器上设环境变量后再重启 API：

| 变量 | 说明 |
|---|---|
| `ARTICLE_TRANSFORMATION` | 转换的 **name** 或 **id**。没设时是 `Article Draft`。也可以写标题，例如 `文章草稿` |
| `ARTICLE_LLM_STREAM` | 没设或空时流式读模型输出。`0` / `false` / `no` / `off` 改回一次取回整段 |
| `ARTICLE_REASONING_EFFORT` | 思考档位，没设时是 `medium`。留空则不传这个参数。页面上选的档位会覆盖它。只接受 `low`、`medium`、`high`、`xhigh` |
| `ARTICLE_LLM_TIMEOUT_SECONDS` | 这一次模型调用最多等多久，没设或非法时是 `600`。超时后任务失败，不会再试一次 |

按钮旁的下拉默认是「中」。选更高的档位更慢。模型若不接受 `reasoning_effort`，这一次会去掉该参数再试一次。同一条任务如果已经存过洞察，重试不会再存一份。

转换的 prompt 就是写作规则。不知道的事实按那条 prompt 里的要求写 TBD，不要在代码里另写一套。改 prompt 之后不用改代码，但 prompt 模板有缓存，改完要重启 API。洞察的向量仍走原来的 `embed_insight`，worker 要在跑；文章正文（含 front matter）原样入库，不会在保存前剥掉 front matter。笔记向量仍然按 PR #7 的规则，嵌入时不包含文首 YAML。
