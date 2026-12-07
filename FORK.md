# 本 fork 说明

`jhyan-ux/open-notebook` 是 [lfnovo/open-notebook](https://github.com/lfnovo/open-notebook) 的 fork。NAS 使用 Docker target `runtime` 的镜像，SurrealDB 单独一个容器。

自有改动尽量放在新增文件里。不要改 `frontend/src/lib/locales/` 里的语言文件，界面文案继续用上游已有的翻译键。

## 改了哪些文件

- `frontend/src/app/(dashboard)/transformations/components/TransformationEditorDialog.tsx`：矮窗口里转换编辑弹窗的取消/保存按钮不再被裁掉。字段和 prompt 在弹窗里一起滚动，底栏固定。
- `.github/workflows/build-fork.yml`（新增）：构建并推送本 fork 的 `runtime` 镜像。
- `.github/workflows/build-and-release.yml`、`.github/workflows/build-dev.yml`：每个 job 加上 `github.repository == 'lfnovo/open-notebook'`。文件保留，fork 上不会推 Docker Hub 或上游 GHCR。
- `CHANGELOG.md`：记录上面的弹窗修复。
- `FORK.md`（新增）：本说明。

## 同步上游

1. 没有 upstream 时先加：`git remote add upstream https://github.com/lfnovo/open-notebook.git`
2. `git fetch upstream --tags`
3. 从本仓库 `main` 开同步分支，例如 `sync/v1.17.0`
4. 合并要跟上的上游 tag：`git merge v1.17.0`
5. 冲突时留下本 fork 的 `build-fork.yml`、`FORK.md`，以及两个上游发布工作流上的仓库判断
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
