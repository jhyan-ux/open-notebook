# 本 fork 说明

`jhyan-ux/open-notebook` 是 [lfnovo/open-notebook](https://github.com/lfnovo/open-notebook) 的 fork。NAS 使用 Docker target `runtime` 的镜像，SurrealDB 单独一个容器。

自有改动尽量放在新增文件里。不要改 `frontend/src/lib/locales/`。上游已有的界面继续用已有翻译键。本 fork 新增的界面文案放在 `frontend/src/lib/fork-strings.ts`（简体中文和英文；其他语言用英文）。

## 改了哪些文件

- `frontend/src/app/(dashboard)/transformations/components/TransformationEditorDialog.tsx`：矮窗口里转换编辑弹窗的取消/保存按钮不再被裁掉。字段和 prompt 在弹窗里一起滚动，底栏固定。
- `.github/workflows/build-fork.yml`（新增）：构建并推送本 fork 的 `runtime` 镜像。
- `.github/workflows/build-and-release.yml`、`.github/workflows/build-dev.yml`：每个 job 加上 `github.repository == 'lfnovo/open-notebook'`。文件保留，fork 上不会推 Docker Hub 或上游 GHCR。
- `CHANGELOG.md`：记录上面的弹窗修复，以及语音页（含批量删除）、同步页、知识图谱页和读取已存向量的接口。
- `FORK.md`（新增）：本说明。
- `api/main.py`：注册语音代理路由（一行 `include_router`），再注册同步代理路由（一行 `include_router`），再注册图谱代理路由（一行 `include_router`），再注册读取已存向量的路由（一行 `include_router`）。
- `frontend/src/components/layout/AppSidebar.tsx`：侧边栏「收集」里增加「语音」（Mic 图标）；「处理」里增加「同步」（RefreshCw 图标）和「知识图谱」（Network 图标）。
- `frontend/package.json`、`frontend/package-lock.json`：显式声明已在 lock 里的 `d3-force@3.0.1`、`d3-zoom@3.0.1`、`d3-selection@3.0.1` 及对应 `@types`。
- `api/routers/brain_voice.py`（新增）：把 `/api/brain/voice/*` 白名单转发到 voice-receiver 的 `/internal/*`。`POST /api/brain/voice/items/delete` 先检查 `ids` 是 1 到 200 个字符串，再转发到 `/internal/items/delete`。
- `frontend/src/app/(dashboard)/voice/page.tsx`（新增）、`frontend/src/components/voice/*`（新增）：语音页。
- `frontend/src/lib/fork-strings.ts`（新增）：语音页、同步页、知识图谱和侧边栏文案。
- `frontend/src/lib/api/brain-voice.ts`、`frontend/src/lib/hooks/use-brain-voice.ts`、`frontend/src/lib/types/brain-voice.ts`（新增）：请求和类型。
- `tests/fake_voice_receiver.py`、`tests/test_brain_voice_proxy.py`（新增）：只在测试里用的假 voice-receiver，不进运行时。
- `api/routers/brain_sync.py`（新增）：只转发 `GET /api/brain/sync/state` → `/sync/state` 和 `POST /api/brain/sync/run` → `/sync/run`。
- `frontend/src/app/(dashboard)/sync/page.tsx`（新增）、`frontend/src/components/sync/*`（新增）：同步页。
- `frontend/src/lib/api/brain-sync.ts`、`frontend/src/lib/hooks/use-brain-sync.ts`、`frontend/src/lib/types/brain-sync.ts`（新增）：请求和类型。
- `tests/fake_brain_sync.py`、`tests/test_brain_sync_proxy.py`（新增）：只在测试里用的假 brain-sync，不进运行时。
- `api/routers/brain_graph.py`（新增）：只转发 `GET /api/brain/graph` → `/graph`（查询参数仅 `min_score`、`kinds`、`notebook`）和 `POST /api/brain/graph/edges/{a}/{b}/status` → `/edges/{a}/{b}/status`。节点 id 只能是 `note:` 或 `source:` 加一段字母数字。`status` 只能是 `suggested`、`accepted`、`rejected`。
- `frontend/src/app/(dashboard)/graph/page.tsx`（新增）、`frontend/src/components/graph/*`（新增）：知识图谱页。
- `frontend/src/lib/api/brain-graph.ts`、`frontend/src/lib/hooks/use-brain-graph.ts`、`frontend/src/lib/types/brain-graph.ts`、`frontend/src/lib/graph/*`（新增）：请求、筛选和画布。
- `tests/fake_brain_graph.py`、`tests/test_brain_graph_proxy.py`（新增）：只在测试里用的假图谱接口，不进运行时。
- `api/routers/brain_embeddings.py`（新增）：`GET /api/brain/embeddings`，直接读库里已经算好的笔记和来源向量。不是代理，不用 `BRAIN_TOKEN`。说明见下面「读取已存向量」。
- `tests/test_brain_embeddings.py`（新增）：密码、向量、缺失、笔记本名称和正文不泄露。

## 同步上游

1. 没有 upstream 时先加：`git remote add upstream https://github.com/lfnovo/open-notebook.git`
2. `git fetch upstream --tags`
3. 从本仓库 `main` 开同步分支，例如 `sync/v1.17.0`
4. 合并要跟上的上游 tag：`git merge v1.17.0`
5. 冲突时留下本 fork 的 `build-fork.yml`、`FORK.md`，两个上游发布工作流上的仓库判断，`api/main.py` 里的 `brain_voice`、`brain_sync`、`brain_graph` 和 `brain_embeddings` 注册，`frontend/package.json` 里的 d3 声明，以及 `AppSidebar.tsx` 里的「语音」「同步」和「知识图谱」入口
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
| `BRAIN_GRAPH_URL` | brain-sync 内网管理地址，例如 `http://brain-sync:8790`。没设置时 `/api/brain/sync/*` 返回 503 |
| `BRAIN_TOKEN` | 转发给 brain-sync 的 `Authorization: Bearer`。与 brain-sync 容器里的同名变量用同一个值。不会返回给浏览器，也不会写进日志 |

两个都没配齐时，同步页显示「同步服务还没配置」，而不是登录失败。连不上 8790、或 5 秒内没有响应时，显示「同步服务连不上」，同样不是 401。brain-sync 返回 401 时也改成 503，避免浏览器把笔记本登出。已经有一轮在跑时，下游的 409 原样返回，页面提示稍后刷新。

请求 brain-sync 时同样不走 `HTTP_PROXY` / `HTTPS_PROXY` / `ALL_PROXY`，也不跟随重定向。同步路由不在密码豁免名单里。只转发上面两条；`/sync/publish`、`/sync/import` 和其他路径不会经这个代理出去。

知识图谱用同一组 `BRAIN_GRAPH_URL` 和 `BRAIN_TOKEN`，不另设地址，也不把 token 交给浏览器。`GET /api/brain/graph` 对应 brain-sync 的 `GET /graph`，`POST /api/brain/graph/edges/{a}/{b}/status` 对应 `POST /edges/{a}/{b}/status`。其它路径不会被转发。连不上、超时（5 秒）或下游重定向时返回 `502 {"detail":"brain-sync unavailable"}`，页面显示「图谱服务连不上」，不是登录失败。没配齐环境变量时返回 503，页面显示还没配置。确认和忽略只写关联状态，不改笔记。

## 读取已存向量

`GET /api/brain/embeddings` 给 brain-sync 读库里已经算好的向量，不再重算。这不是代理：API 直接查 SurrealDB。没有新的环境变量，也不使用 `BRAIN_TOKEN`。鉴权仍是笔记本密码，`Authorization: Bearer $OPEN_NOTEBOOK_PASSWORD`，和其它 `/api` 路由一样。没设密码时不校验。

查询参数 `notebooks` 可选，逗号分隔的笔记本**名称**。不传，或只有空白，表示全部笔记本。名称去掉首尾空格后与库里的名称精确比较，区分大小写。对不上任何笔记本的名称放进 `missing_notebooks`，请求仍然成功。重复的名称只保留一次。空笔记本不算缺失。

一篇笔记或来源同时属于多个被选中的笔记本时，**每个笔记本一条**。`id`、`content_hash` 和 `vector` 相同，`notebook_id` 和 `notebook_name` 不同。排序是笔记本名称、`kind`（`note` 在 `source` 前）、标题、`id`。

```json
{
  "model": "nomic-embed-text",
  "dim": 2,
  "items": [
    {
      "id": "note:abc",
      "kind": "note",
      "title": "会议记录",
      "notebook_id": "notebook:research",
      "notebook_name": "Research",
      "updated": "2026-12-08T04:00:00",
      "content_hash": "正文的 sha256 十六进制",
      "chunk_count": 1,
      "vector": [0.01, -0.02]
    }
  ],
  "missing_notebooks": []
}
```

- `model` 是默认嵌入模型的名称。没配置时为 `null`。`dim` 是返回向量的长度；长度不一致时取出现最多的那个；全部为 `null` 时是 `0`。示例里的向量被截短了，实际长度就是 `dim`。
- 笔记的 `vector` 是 `note.embedding`。有向量时 `chunk_count` 为 1，否则 `vector` 为 `null`、`chunk_count` 为 0。
- 来源的 `vector` 是该来源全部 `source_embedding.embedding` 的逐元素算术平均。例如两块 `[1, 3]` 和 `[3, 7]` 得到 `[2, 5]`。这不是生成嵌入时用的归一化平均。`chunk_count` 是参与平均的块数。没有块向量时 `vector` 为 `null`，`chunk_count` 为 0。
- `content_hash` 是笔记正文的 SHA-256（UTF-8，十六进制）。来源在 `full_text` 去掉空白后仍非空时哈希正文，否则哈希标题。正文、分块文本和文件路径都不返回。
- 只包含用 `artifact` 连到笔记本的笔记，和用 `reference` 连到笔记本的来源。不在任何笔记本里的文档不返回。没有向量的文档仍然返回。

查询是按批的：一次读笔记本，一次读这些笔记本的 `artifact`，一次读 `reference`，再一次读这些来源的 `source_embedding`（只取 `source` 和 `embedding`）。更细的英文说明在 [api-reference.md](docs/7-DEVELOPMENT/api-reference.md#stored-embeddings)。
